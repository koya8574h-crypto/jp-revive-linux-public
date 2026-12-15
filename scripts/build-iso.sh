#!/usr/bin/env bash
# 署名検証済みの公式Lubuntu ISOから、3層のCalamares用イメージを再構成する。
set -Eeuo pipefail
export LC_ALL=C

if (( $# != 5 )); then
    echo "使い方: sudo unshare --mount --propagation private bash $0 ISO SHA256SUMS KEYRING SNAPSHOT 新規出力先" >&2
    exit 2
fi

repo=$(cd -- "$(dirname -- "$0")/.." && pwd -P)
iso=$(realpath -e -- "$1")
sums=$(realpath -e -- "$2")
keyring=$(realpath -e -- "$3")
snapshot=$4
output=$(realpath -m -- "$5")
fingerprint=843938DF228D22F7B3742BC0D94AA3F0EFE21092
layers=(minimal minimal.standard minimal.standard.live)
disable_picom=${JP_REVIVE_DISABLE_PICOM:-0}
profile_options=()
case "$disable_picom" in
    0) ;;
    1) profile_options+=(--disable-picom) ;;
    *) echo 'JP_REVIVE_DISABLE_PICOM には 0 または 1 を指定してください。' >&2; exit 2 ;;
esac

if (( EUID != 0 )) || [[ $(dpkg --print-architecture) != amd64 ]] ||
   [[ $(readlink /proc/1/ns/mnt) == "$(readlink /proc/self/ns/mnt)" ]]; then
    echo 'amd64 Linuxのビルド専用ゲストで、rootの専用マウント名前空間から実行してください。' >&2
    exit 2
fi
if [[ ! -f $iso || ! $snapshot =~ ^[0-9]{8}T[0-9]{6}Z$ || -e $5 || -L $5 ]]; then
    echo '通常ファイルのISO、UTCスナップショットID、新規出力先を指定してください。' >&2
    exit 2
fi
for command in gpgv xorriso unsquashfs mksquashfs python3; do
    command -v "$command" >/dev/null
done
[[ -x /usr/lib/qt6/bin/lrelease ]] || { echo 'Install qt6-l10n-tools on the build host.' >&2; exit 2; }
read -r release codename expected_name expected_sha < <(
    python3 -c 'import sys; sys.path.insert(0,sys.argv[1]); from prepare import load_config; b,_=load_config(); print(b["release"],b["codename"],b["iso"],b["sha256"])' "$repo/scripts"
)
if [[ $(basename -- "$iso") != "$expected_name" ]]; then
    echo "ISOの名前が設定と一致しません: $expected_name" >&2
    exit 2
fi

mkdir -- "$output"
scratch="$output/work"
apt_archives=${JP_REVIVE_APT_ARCHIVES:-"$scratch/apt-archives"}
mkdir -- "$scratch" "$scratch/iso" "$scratch/tree" "$scratch/apt-lists"
mkdir -p -- "$apt_archives"
apt_archives=$(realpath -e -- "$apt_archives")
iso_tree="$scratch/iso"
tree="$scratch/tree"
mounts=()
cleanup() {
    local index
    for ((index=${#mounts[@]}-1; index>=0; index--)); do
        umount -- "${mounts[index]}" || :
    done
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

mount_record() {
    local target=${!#}
    mount "$@"
    mounts+=("$target")
}

gpgv --keyring "$keyring" --status-fd 1 "$sums.gpg" "$sums" >"$output/base-signature.txt"
awk -v key="$fingerprint" '$2 == "VALIDSIG" && $3 == key { found=1 } END { exit !found }' "$output/base-signature.txt"
signed_sha=$(awk -v name="$expected_name" '$2 == name || $2 == "*" name { print $1 }' "$sums")
[[ $signed_sha == "$expected_sha" ]]
printf '%s  %s\n' "$expected_sha" "$iso" | sha256sum --check | tee "$output/base-sha256.txt"
{
    printf 'base=%s\nsnapshot=%s\nbuild_utc=%s\ndisable_picom=%s\n' \
        "$expected_name" "$snapshot" "$(date -u +%FT%TZ)" "$disable_picom"
    dpkg-query -W xorriso squashfs-tools apt gpgv
    uname -srvmo
} >"$output/build-info.txt"

python3 "$repo/scripts/prepare.py" stage "${profile_options[@]}" "$scratch/profile"
mapfile -t packages <"$scratch/profile/packages.list"
read -r -a apt_install <"$scratch/profile/apt-install.txt"
recommends=${apt_install[3]}
[[ $recommends == APT::Install-Recommends=true || $recommends == APT::Install-Recommends=false ]]
if mount -t iso9660 -o loop,ro,nosuid,nodev "$iso" "$iso_tree"; then
    mounts+=("$iso_tree")
else
    # ISO9660をマウントできないWSL2などでも、検証済みISOから同じ入力を得る。
    xorriso -abort_on FAILURE -osirrox on -indev "$iso" -extract / "$iso_tree"
fi
mkdir -- "$tree/casper" "$tree/.disk" "$tree/boot" "$tree/boot/grub"

configure_root() {
    local root=$1 layer=$2 old_count=${#mounts[@]} target package log
    local -a missing=()
    log="$output/$layer.apt.log"

    # APTの生成物・サービス起動・ビルド機のDNSは成果物へ持ち込まない。
    mkdir -p -- "$root/var/lib/apt/lists" "$root/var/cache/apt/archives"
    mount_record --bind "$scratch/apt-lists" "$root/var/lib/apt/lists"
    mount_record --bind "$apt_archives" "$root/var/cache/apt/archives"
    mount_record -t proc proc "$root/proc"
    for target in null zero random urandom; do
        [[ -e $root/dev/$target ]] || touch "$root/dev/$target"
        mount_record --bind "/dev/$target" "$root/dev/$target"
    done
    for target in etc/resolv.conf usr/sbin/policy-rc.d; do
        [[ ! -e $root/$target && ! -L $root/$target ]] ||
            mv -T -- "$root/$target" "$scratch/${target##*/}.original"
    done
    cat /etc/resolv.conf >"$root/etc/resolv.conf"
    printf '#!/bin/sh\nexit 101\n' >"$root/usr/sbin/policy-rc.d"
    chmod 0755 "$root/usr/sbin/policy-rc.d"

    for package in "${packages[@]}"; do
        if [[ $(chroot "$root" dpkg-query -W -f='${db:Status-Status}' "$package" 2>/dev/null || :) != installed ]]; then
            missing+=("$package")
        fi
    done
    if (( ${#missing[@]} )); then
        cat >"$root/tmp/jp-revive-snapshot.sources" <<EOF
Types: deb
URIs: https://snapshot.ubuntu.com/ubuntu/$snapshot/
Suites: $codename $codename-updates $codename-security $codename-backports
Components: main restricted universe multiverse
Architectures: amd64
Targets: Packages
Signed-By: /usr/share/keyrings/ubuntu-archive-keyring.gpg
Check-Valid-Until: no
EOF
        local -a apt=(chroot "$root" env DEBIAN_FRONTEND=noninteractive apt-get
            -o Dir::Etc::SourceList=/tmp/jp-revive-snapshot.sources -o Dir::Etc::SourceParts=-
            -o Acquire::Retries=3 -o APT::Update::Error-Mode=any -o Acquire::Languages=none
            -o Dir::Cache::pkgcache= -o Dir::Cache::srcpkgcache=)
        "${apt[@]}" update 2>&1 | tee "$log"
        grep -q 'snapshot.ubuntu.com/' "$log"
        "${apt[@]}" --no-remove -o "$recommends" -y install "${missing[@]}" 2>&1 | tee -a "$log"
        rm -- "$root/tmp/jp-revive-snapshot.sources"
    fi
    cp -a -- "$scratch/profile/rootfs/." "$root/"
    chroot "$root" python3 - "$layer" <"$repo/scripts/iso-office-ja.py" 2>&1 | tee -a "$log"
    install -Dm755 "$repo/config/iso/sddm-xsetup" "$root/usr/local/libexec/jp-revive-sddm-xsetup"
    install -Dm644 "$repo/config/iso/sddm-keyboard.conf" "$root/etc/sddm.conf.d/90-jp-revive-keyboard.conf"
    if [[ $layer == minimal.standard ]]; then
        local -a firefox_snaps=("$root"/var/lib/snapd/seed/snaps/firefox_*.snap)
        [[ ${#firefox_snaps[@]} == 1 && -f ${firefox_snaps[0]} ]]
        local firefox_launcher="$root/usr/local/share/applications/firefox_firefox.desktop"
        mkdir -p -- "${firefox_launcher%/*}"
        unsquashfs -cat "${firefox_snaps[0]}" meta/gui/firefox.desktop |
            python3 "$repo/scripts/iso-launchers.py" firefox "$firefox_launcher"
    elif [[ $layer == minimal.standard.live ]]; then
        chroot "$root" dpkg-query -L libreoffice-l10n-ja >"$scratch/office-ja.files"
        # 公式ISOのライブ層に含まれるzramの自動起動パッケージだけを外す。
        chroot "$root" dpkg --purge zram-config 2>&1 | tee "$output/$layer.zram-purge.log"
        [[ ! -e $root/usr/lib/systemd/system/zram-config.service &&
           ! -L $root/etc/systemd/system/multi-user.target.wants/zram-config.service ]]
        install -Dm755 "$repo/config/iso/live-session" "$root/usr/local/libexec/jp-revive-live-session"
        python3 "$repo/scripts/iso-launchers.py" live "$root/usr/share/xsessions/lubuntu-live-environment.desktop"
    fi
    python3 -B "$repo/scripts/iso-branding.py" "$layer" "$root" "$scratch/calamares-jp-revive_ja.qm"
    chroot "$root" locale-gen ja_JP.UTF-8
    chroot "$root" locale -a | grep -Fx 'ja_JP.utf8'
    for package in "${packages[@]}"; do
        [[ $(chroot "$root" dpkg-query -W -f='${db:Status-Status}' "$package") == installed ]]
    done
    chroot "$root" dpkg --audit | tee "$output/$layer.dpkg-audit.txt"
    [[ ! -s $output/$layer.dpkg-audit.txt ]]
    {
        chroot "$root" dpkg-query -W -f='${db:Status-Abbrev}|${binary:Package}\t${Version}\n' |
            awk -F'|' '$1 ~ /^ii / { print $2 }'
        awk '/^snap:/' "$iso_tree/casper/$layer.manifest.full"
    } | sort >"$tree/casper/$layer.manifest.full"
    if grep -Eq '^(zram-config|systemd-zram-generator)[[:space:]]' "$tree/casper/$layer.manifest.full"; then
        echo "標準構成にzramの自動設定パッケージが残っています: $layer" >&2
        exit 1
    fi

    for target in etc/resolv.conf usr/sbin/policy-rc.d; do
        rm -- "$root/$target"
        if [[ -e $scratch/${target##*/}.original || -L $scratch/${target##*/}.original ]]; then
            mv -T -- "$scratch/${target##*/}.original" "$root/$target"
        fi
    done
    while (( ${#mounts[@]} > old_count )); do
        umount -- "${mounts[-1]}"
        unset 'mounts[-1]'
    done
    for target in null zero random urandom; do
        [[ ! -f $root/dev/$target ]] || rm -- "$root/dev/$target"
    done
}

lower=
prior=/dev/null
/usr/lib/qt6/bin/lrelease "$repo/config/iso/calamares/ja.ts" -qm "$scratch/calamares-jp-revive_ja.qm"
for layer in "${layers[@]}"; do
    printf '\n=== %s ===\n' "$layer"
    stage="$scratch/$layer"
    upper="$stage/upper"
    mkdir -- "$stage" "$stage/merged" "$stage/overlay-work" "$stage/image"
    unsquashfs -no-progress -d "$upper" "$iso_tree/casper/$layer.squashfs"
    root=$upper
    if [[ -n $lower ]]; then
        root="$stage/merged"
        overlay_options="lowerdir=$lower,upperdir=$upper,workdir=$stage/overlay-work"
        overlay_options+=",index=off,metacopy=off,redirect_dir=off"
        mount_record -t overlay overlay -o "$overlay_options" "$root"
    fi
    configure_root "$root" "$layer"
    if [[ $root != "$upper" ]]; then
        umount -- "$root"
        unset 'mounts[-1]'
    fi
    if [[ $layer == minimal.standard.live ]]; then
        python3 "$repo/scripts/iso-office-ja.py" inherit "$upper" "$scratch/minimal.standard/image" "$scratch/office-ja.files"
    fi
    du -sb -- "$upper" | cut -f1 >"$tree/casper/$layer.size"
    level=1
    [[ $layer != minimal ]] || level=6
    squashfs="$tree/casper/$layer.squashfs"
    mksquashfs "$upper" "$squashfs" -noappend -no-progress -comp zstd -Xcompression-level "$level" -b 1M
    rm -rf --one-file-system -- "$upper"
    full="$tree/casper/$layer.manifest.full"
    diff -u --label "${prior##*/}" --label "${full##*/}" "$prior" "$full" >"${full%.full}" || [[ $? == 1 ]]
    prior=$full
    if [[ $layer != minimal.standard.live ]]; then
        if mount -t squashfs -o loop,ro,nosuid,nodev "$squashfs" "$stage/image"; then
            mounts+=("$stage/image")
        else
            # WSL2の標準カーネルなど、zstd SquashFSをマウントできない環境向け。
            unsquashfs -no-progress -d "$stage/image" "$squashfs"
        fi
        lower="$stage/image${lower:+:$lower}"
    fi
done

printf 'JP Revive Linux development build (Lubuntu %s, amd64)\n' "$release" >"$tree/.disk/info"
python3 "$repo/scripts/iso-metadata.py" "$iso_tree" "$tree"

image_name="jp-revive-linux-lubuntu-$release-amd64.iso"
image="$scratch/$image_name"
xorriso -abort_on FAILURE -indev "$iso" -report_el_torito plain -report_system_area plain \
    >"$output/base-boot-layout.txt" 2>&1
mapping=()
while IFS= read -r -d '' file; do
    mapping+=(-map "$file" "${file#"$tree"}")
done < <(find "$tree" -type f -print0 | sort -z)
xorriso -abort_on FAILURE -indev "$iso" -outdev "$image" -overwrite on \
    "${mapping[@]}" -boot_image any replay
xorriso -abort_on FAILURE -indev "$image" -report_el_torito plain -report_system_area plain \
    >"$output/output-boot-layout.txt" 2>&1
grep -Eq 'El Torito boot img :.*BIOS.*y' "$output/output-boot-layout.txt"
grep -Eq 'El Torito boot img :.*UEFI.*y' "$output/output-boot-layout.txt"
mv -T -- "$image" "$output/$image_name"
(cd -- "$output" && sha256sum "$image_name" >SHA256SUMS)
cp -- "$tree"/casper/*.manifest.full "$output/"
printf 'ISO: %s\n' "$output/$image_name"
