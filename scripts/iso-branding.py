"""Install JP Revive presentation files into the merged root of one ISO layer."""
from copy import copy
from importlib import import_module
from pathlib import Path
import re
import shutil
import sys
import tarfile
from tempfile import TemporaryDirectory

brand = import_module("prototype-branding")
OEM_PREFIX = Path("lubuntu/oemconfig")
MODULES = Path("etc/calamares/modules")
LOCALE_JOB = Path("etc/calamares/jp-revive-modules/jprevivelocale")


def stage_oem_install(source, changes):
    # Only calamares-launch-oem schedules this job. On 2-vCPU TCG the
    # offline install can still be processing man-db after 120 seconds.
    module = MODULES / "shellprocess_addcalamares.conf"
    command = "apt install -y --no-upgrade -o Acquire::gpgv::Options::=--ignore-time-conflict calamares"
    # Replace the shell with a process-group timer. Give it time to signal
    # the children and return failure before the outer Calamares deadline.
    config = brand.replace_one(
        brand.read_text(source / module),
        '^    - "' + re.escape(command) + '"$',
        f'    - command: "exec timeout -k 15s 300s {command}"\n      timeout: 360',
    )
    brand.write_text(changes / module, config)


def stage_installer_policy(source, changes, *, end_user):
    """Configure the two installers separately. OEM end-user setup only removes Calamares."""
    settings = changes / "etc/calamares/settings.conf"
    text = brand.replace_one(brand.read_text(settings), r"^modules-search: \[ local \]$",
                             "modules-search: [ local, /etc/calamares/jp-revive-modules ]")
    text = brand.replace_one(text, r"^  - keyboard\n  - localecfg$",
                             "  - keyboard\n  - jprevivelocale\n  - localecfg")
    brand.write_text(settings, text)
    locale = brand.read_text(source / MODULES / "locale.conf")
    locale = brand.replace_one(locale, r'^region:.*$', 'region: "Asia"')
    locale = brand.replace_one(locale, r'^zone:.*$', 'zone: "Tokyo"')
    locale = re.sub(r"^geoip:[^\n]*\n(?:[ \t]+[^\n]*\n?)*", "", locale, flags=re.MULTILINE)
    brand.write_text(changes / MODULES / "locale.conf", locale)
    # On this X11 image locale1 exposes the complete XKB model. The upstream
    # setxkbmap -print parser stops at symbols, before the geometry/model.
    keyboard = source / MODULES / "keyboard.conf"
    config = brand.read_text(keyboard) if keyboard.is_file() else "---\n"
    if re.search(r"^useLocale1:", config, re.MULTILINE):
        config = brand.replace_one(config, r"^useLocale1:.*$", "useLocale1: true")
    else:
        config = config.rstrip() + "\nuseLocale1: true\n"
    brand.write_text(changes / MODULES / "keyboard.conf", config)

    optional = []
    if not end_user:
        # Calamares evaluates this same selection when unpacking the standard layer.
        snap_context = MODULES / "pkgselect_snap_context.conf"
        upstream = brand.read_text(source / snap_context)
        if not re.search(r"^dontChroot:\s*true\s*$", upstream, re.MULTILINE):
            raise ValueError("Snap selection commands must run in the live environment")
        rule = ('"installation_data.unpack_regular": '
                '{"true": "sh /etc/calamares/enable-first-seed ${ROOT}"}\n')
        if "installation_data.unpack_regular" in upstream:
            raise ValueError("Upstream already handles the standard selection in the Snap job")
        brand.write_text(changes / snap_context, upstream.rstrip() + "\n" + rule)
        for name in ("enable-first-seed", "jp-revive-first-seed.service"):
            shutil.copyfile(brand.ASSETS.parent / "iso/calamares" / name, changes / "etc/calamares" / name)
        packages = brand.read_text(source / MODULES / "packages.conf")
        for name in ("language-pack-gnome", "language-pack-kde", "hunspell", "libreoffice-help", "libreoffice-l10n"):
            item = name + "-$LOCALE"
            packages = brand.replace_one(packages, r"^      - " + re.escape(item) + r"\n", "")
            optional.append(item)
        brand.write_text(changes / MODULES / "packages.conf", packages)
    brand.write_text(changes / MODULES / "jprevivelocale.conf",
                     "optional:\n" + "".join("  - " + item + "\n" for item in optional)
                     if optional else "optional: []\n")
    shutil.copytree(brand.ASSETS.parent / "iso/calamares/jprevivelocale", changes / LOCALE_JOB,
                    ignore=shutil.ignore_patterns("__pycache__"))


def update_oem(archive, catalog, work):
    # Only read the regular files used as branding inputs. Preserve every
    # unrelated tar member, including permissions, owners and link targets.
    source, changes = work / "oem-input", work / "oem-changes"
    session = "lubuntu-oem-environment.desktop"
    prepare = Path("usr/bin/calamares-finish-oem")
    finish = Path("usr/libexec/calamares-oemfinish.sh")
    with tarfile.open(archive, "r:gz") as original:
        assets = Path("etc/calamares/branding/lubuntu")
        inputs = [Path("etc/calamares/settings.conf"), Path("etc/calamares/modules/welcome.conf"),
                  MODULES / "locale.conf", assets / "branding.desc", Path("usr/share/xsessions") / session,
                  prepare, finish]
        for entry in original.getmembers():
            path = Path(entry.name)
            if path == OEM_PREFIX / MODULES / "keyboard.conf":
                inputs.append(MODULES / "keyboard.conf")
            if path.parent == OEM_PREFIX / assets / "lang" and path.match("calamares-lubuntu_*.qm"):
                inputs.append(assets / "lang" / path.name)
        for name in inputs:
            member = original.getmember((OEM_PREFIX / name).as_posix())
            if not member.isfile():
                raise ValueError(f"Expected regular OEM file: {member.name}")
            dest = source / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(original.extractfile(member).read())
        brand.stage_calamares(source, changes, oem_finish=True, catalog=catalog)
        stage_installer_policy(source, changes, end_user=True)
        brand.stage_session(source, changes, session)
        # Only the OEM archive gets the gate. The generator derives the existing
        # graphics wait from the committed session, without a second state file.
        assets = brand.ASSETS.parent / "iso/calamares"
        gate = Path("etc/calamares/jp-revive-oem.py")
        generator = Path("etc/systemd/system-generators/jp-revive-oem-graphics")
        for path in (gate, generator, gate.parent / "75-jp-revive-oem-graphics.conf"):
            (changes / path).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(assets / path.name, changes / path)
        prepare_script = brand.replace_one(
            brand.read_text(source / prepare), r'^  echo "\$sddm_file" \| sudo tee /etc/sddm\.conf$',
            f'  /usr/bin/python3 -I -B /{gate.as_posix()} || exit 1')
        brand.write_text(changes / prepare, prepare_script)
        finish_script = brand.replace_one(brand.read_text(source / finish), r"^# Remove OEM files from the system\.$",
                                          f"# Remove OEM files from the system.\nrm -f /{generator.as_posix()} || exit 1")
        brand.write_text(changes / finish, finish_script)
        staged = {(OEM_PREFIX / p.relative_to(changes)).as_posix(): p for p in changes.rglob("*")}
        replacement = work / "oemconfig.tar.gz"
        with tarfile.open(replacement, "w:gz") as out:
            for member in original:
                path = staged.pop(member.name.rstrip("/"), None)
                if path and path.is_file():
                    info = copy(member)
                    info.size = path.stat().st_size
                    with path.open("rb") as data:
                        out.addfile(info, data)
                else:
                    out.addfile(member, original.extractfile(member) if member.isfile() else None)
            stamp = original.getmember(OEM_PREFIX.as_posix()).mtime
            for name, path in sorted(staged.items()):
                info = tarfile.TarInfo(name)
                info.mtime = stamp
                if path.is_dir():
                    info.type, info.mode = tarfile.DIRTYPE, 0o755
                    out.addfile(info)
                else:
                    info.mode = 0o755 if path == changes / generator else 0o644
                    info.size = path.stat().st_size
                    with path.open("rb") as data:
                        out.addfile(info, data)
    shutil.copyfile(replacement, archive)


def configure(layer, root, catalog):
    if layer not in ("minimal", "minimal.standard", "minimal.standard.live"):
        raise ValueError(f"Unknown layer {layer}")
    with TemporaryDirectory() as tmp:
        work = Path(tmp)
        changes = work / "changes"
        if layer == "minimal":
            brand.stage_theme(changes)
        desktop = root / "usr/share/xsessions/Lubuntu.desktop"
        if "Name[ja]=JP Revive デスクトップ" not in brand.read_text(desktop).splitlines():
            brand.stage_session(root, changes, desktop.name)
        if layer == "minimal.standard.live":
            brand.stage_session(root, changes, "lubuntu-live-environment.desktop")
            brand.stage_oem_launcher(root, changes)
            brand.stage_calamares(root, changes, oem_finish=False, catalog=catalog)
            stage_installer_policy(root, changes, end_user=False)
            stage_oem_install(root, changes)
            update_oem(root / "etc/calamares/oemconfig.tar.gz", catalog, work)
        for file in changes.rglob("*"):
            if file.is_file():
                target = root / file.relative_to(changes)
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(file, target)


if __name__ == "__main__":
    configure(sys.argv[1], Path(sys.argv[2]), Path(sys.argv[3]))
