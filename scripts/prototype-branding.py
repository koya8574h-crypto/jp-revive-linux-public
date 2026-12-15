"""Stage the Phase 2 branding prototype from small media, rootfs and OEM fixture trees."""

import argparse
from importlib import import_module
from pathlib import Path
import re
import shutil
from tempfile import TemporaryDirectory


update_checksums = import_module("iso-metadata").update_checksums
brand_grub = import_module("iso-metadata").brand_grub
ASSETS = Path(__file__).resolve().parents[1] / "config/branding-prototype"
BRANDING = Path("etc/calamares/branding")
SESSION_NAMES = {
    "Lubuntu.desktop": ("JP Revive desktop", "JP Revive デスクトップ"),
    "lubuntu-live-environment.desktop": ("JP Revive live session", "JP Revive ライブ環境"),
    "lubuntu-oem-environment.desktop": ("JP Revive OEM session", "JP Revive OEM セッション"),
}


def replace_one(text, pattern, replacement):
    updated, count = re.subn(pattern, replacement, text, flags=re.MULTILINE)
    if count != 1:
        raise ValueError(f"入力の既存設定を一意に確認できません: {pattern}")
    return updated


def read_text(path):
    return path.read_bytes().decode("utf-8")


def write_text(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode("utf-8"))


def stage_grub(source, output):
    for name in ("grub.cfg", "loopback.cfg"):
        relative = Path("boot/grub") / name
        text = read_text(source / relative)
        write_text(output / relative, brand_grub(text))


def stage_session(source, output, filename):
    relative = Path("usr/share/xsessions") / filename
    text = read_text(source / relative)
    default, japanese = SESSION_NAMES[filename]
    newline = "\r\n" if "\r\n" in text else "\n"
    text = re.sub(r"^Name\[[^\]\r\n]+\]=[^\r\n]*\r?\n?", "", text, flags=re.MULTILINE)
    names = newline.join((f"Name={default}", f"Name[ja]={japanese}", f"Name[ja_JP]={japanese}"))
    text = replace_one(text, r"^Name=[^\r\n]*", names)
    write_text(output / relative, text)


def stage_sddm(source, output):
    for filename in ("Lubuntu.desktop", "lubuntu-live-environment.desktop"):
        stage_session(source, output, filename)
    stage_theme(output)


def stage_theme(output):
    relative = "etc/sddm.conf.d/zz-jp-revive-branding.conf"
    write_text(output / relative, read_text(ASSETS / "sddm/branding.conf"))
    theme = output / "usr/share/sddm/themes/jp-revive"
    shutil.copytree(ASSETS / "sddm/theme", theme)
    shutil.copyfile(ASSETS / "mark.png", theme / "mark.png")


def stage_calamares(source, output, *, oem_finish, catalog=None):
    settings = Path("etc/calamares/settings.conf")
    text = replace_one(read_text(source / settings), r"^(branding:[ \t]+)lubuntu(?=[ \t]*(?:#|\r?$))", r"\g<1>jp-revive")
    write_text(output / settings, text)
    welcome = Path("etc/calamares/modules/welcome.conf")
    text = replace_one(
        read_text(source / welcome),
        r"^(showDonateUrl:[ \t]+)https://lubuntu\.me/donate/(?=[ \t]*(?:#|\r?$))",
        r"\g<1>false",
    )
    write_text(output / welcome, text)

    old_brand = read_text(source / BRANDING / "lubuntu/branding.desc")
    boot_entry = re.findall(r"^[ \t]+bootloaderEntryName:[ \t]*([^\r\n]+)", old_brand, flags=re.MULTILINE)
    if len(boot_entry) != 1:
        raise ValueError("Calamaresの既存bootloaderEntryNameを一意に確認できません")
    new_brand = output / BRANDING / "jp-revive"
    shutil.copytree(ASSETS / "calamares", new_brand,
                    ignore=shutil.ignore_patterns("show.qml") if catalog else None)
    if catalog:
        slides = ASSETS.parent / "iso/calamares"
        for name in ("show.qml", "LocalizedSlide.qml"):
            shutil.copyfile(slides / name, new_brand / name)
        (new_brand / "lang").mkdir()
        for upstream in (source / BRANDING / "lubuntu/lang").glob("calamares-lubuntu_*.qm"):
            locale = upstream.name.removeprefix("calamares-lubuntu_")
            if locale.split(".")[0].split("_")[0] != "ja":
                shutil.copyfile(upstream, new_brand / "lang" / ("calamares-jp-revive_" + locale))
        shutil.copyfile(catalog, new_brand / "lang/calamares-jp-revive_ja.qm")
    shutil.copyfile(ASSETS / "mark.png", new_brand / "mark.png")
    desc = new_brand / "branding.desc"
    text = read_text(desc).replace('"__upstream_boot_entry__"', boot_entry[0])
    if oem_finish:
        text = text.replace('productWelcome: "welcome.png"', 'productWelcome: "welcome-oem.png"')
    write_text(desc, text)


def stage_oem_launcher(source, output):
    relative = Path("usr/bin/calamares-launch-oem")
    old = "/etc/calamares/branding/lubuntu"
    new = "/etc/calamares/branding/jp-revive"
    args = f"{old}/welcome-oem.png {old}/welcome.png"
    text = replace_one(read_text(source / relative), re.escape(args),
                       f"{new}/welcome-oem.png {new}/welcome.png")
    write_text(output / relative, text)
    shutil.copymode(source / relative, output / relative)


def stage(source, output):
    source = source.resolve(strict=True)
    output = output.resolve()
    if output.exists() or output.is_relative_to(source):
        raise ValueError("出力には入力ツリー外の未作成ディレクトリを指定してください")
    with TemporaryDirectory(prefix=".jp-revive-branding-", dir=output.parent) as temporary:
        overlay = Path(temporary) / "overlay"
        stage_grub(source / "media", overlay / "media")
        stage_sddm(source / "rootfs", overlay / "rootfs")
        stage_calamares(source / "rootfs", overlay / "rootfs", oem_finish=False)
        stage_oem_launcher(source / "rootfs", overlay / "rootfs")
        stage_calamares(source / "oem", overlay / "oem", oem_finish=True)
        stage_session(source / "oem", overlay / "oem", "lubuntu-oem-environment.desktop")
        for layer in ("media", "rootfs", "oem"):
            update_checksums(source / layer, overlay / layer)
        overlay.rename(output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="media/, rootfs/, oem/ を持つ模擬入力")
    parser.add_argument("output", type=Path, help="差分を出力する未作成ディレクトリ")
    args = parser.parse_args()
    try:
        stage(args.source, args.output)
    except (OSError, ValueError) as error:
        parser.exit(1, f"{error}\n")
