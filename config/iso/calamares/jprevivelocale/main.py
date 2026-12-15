"""Apply distribution defaults after the upstream keyboard job, before users."""
from pathlib import Path
import re


def prefer_japanese(path, layout_pattern, variant_pattern, variants):
    if not path.exists():
        return
    original = path.read_text(encoding="utf-8")
    updated, count = re.subn(layout_pattern, r'\g<1>"jp,us"', original, flags=re.MULTILINE)
    if count == 1:
        updated = re.sub(variant_pattern, lambda m: m[1] + '"' + variants + '"', updated, flags=re.MULTILINE)
        path.write_text(updated, encoding="utf-8")


def configure_keyboard(root, selected, variant, extra, extra_variant):
    if not selected:
        return
    if selected == "jp" and extra == "us":
        # Calamares supplies US for ASCII input and writes it first. Keep its
        # group switch and associate each XKB variant with its actual layout.
        variants = ",".join((variant, extra_variant)) if variant or extra_variant else ""
        prefer_japanese(root/"etc/default/keyboard", r'^(XKBLAYOUT=)(?:"us,jp"|us,jp)$',
                        r'^(XKBVARIANT=)(?:"[^"]*"|[\w,()-]*)$', variants)
        prefer_japanese(root/"etc/X11/xorg.conf.d/00-keyboard.conf",
                        r'^(\s*Option\s+"XkbLayout"\s+)"us,jp"$',
                        r'^(\s*Option\s+"XkbVariant"\s+)"[^"]*"$', variants)
    profile = root/"etc/skel/.config/fcitx5/profile"
    if profile.is_file():
        # This is the distribution's new-user template. Existing user profiles
        # belong to their owners, including the OEM technician.
        data = profile.read_text(encoding="utf-8")
        primary = selected.split(",")[0]
        primary_variant = variant.split(",")[0]
        layout = primary + ("-" + primary_variant if primary_variant else "")
        if "Name=mozc" in data and "Default Layout=" in data:
            data = re.sub(r"(?m)^Default Layout=.*$", lambda _: "Default Layout=" + layout, data, count=1)
            data = re.sub(r"(?m)^Name=keyboard-[^\n]+$", lambda _: "Name=keyboard-" + layout, data, count=1)
            profile.write_text(data, encoding="utf-8")


def extra_operations(locale, optional):
    if not optional or (locale or "en").replace("-", "_").split("_")[0] == "ja":
        return []
    return [{"try_install": optional}]


def run():
    import libcalamares

    gs = libcalamares.globalstorage
    target = gs.value("rootMountPoint")
    if not target or not Path(target).is_absolute():
        return ("Missing installation root", "Calamares did not supply an absolute rootMountPoint.")
    configure_keyboard(Path(target), gs.value("keyboardLayout"), gs.value("keyboardVariant") or "",
                       gs.value("keyboardAdditionalLayout"), gs.value("keyboardAdditionalVariant") or "")
    additions = extra_operations(gs.value("locale"), libcalamares.job.configuration.get("optional", []))
    if additions:
        gs.insert("packageOperations", (gs.value("packageOperations") or []) + additions)
    return None
