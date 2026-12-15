"""Exercise the branding prototype against isolated RC1-shaped files."""

import configparser
import hashlib
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest


REPO = Path(__file__).resolve().parents[1]
SCRIPT = REPO / "scripts/prototype-branding.py"
NORMAL = 'menuentry "Try or Install JP Revive Linux" {'
SAFE = 'menuentry "JP Revive Linux (safe graphics)" {'
OEM = 'menuentry "OEM install (for manufacturers)" {'
GRUB = """set menu_color_highlight=black/light-gray
menuentry "Try or Install JP Revive Linux" {
    linux /casper/vmlinuz locale=ja_JP.UTF-8 keyboard-configuration/modelcode=jp106 keyboard-configuration/layoutcode=jp --- quiet splash
    initrd /casper/initrd
}
menuentry "JP Revive Linux (safe graphics)" {
    linux /casper/vmlinuz nomodeset locale=ja_JP.UTF-8 keyboard-configuration/layoutcode=jp --- quiet splash
    initrd /casper/initrd
}
menuentry "OEM install (for manufacturers)" {
    linux /casper/vmlinuz locale=ja_JP.UTF-8 --- quiet splash oem-config/enable=true
    initrd /casper/initrd
}
menuentry 'UEFI Firmware Settings' {
    fwsetup
}
"""
WELCOME = """showSupportUrl: true
showDonateUrl: https://lubuntu.me/donate/
requirements:
    requiredStorage: 8
    check: [storage, ram, root]
geoip:
    style: none
"""
INSTALL = """modules-search: [ local ]
sequence:
- show: [welcome, packagechooser, partition]
- exec:
  - partition
  - unpackfs
  - keyboard
  - localecfg
  - packages
  - bootloader
branding: lubuntu
"""
FINISH = """modules-search: [ local ]
sequence:
- show: [welcome, users]
- exec:
  - keyboard
  - localecfg
  - users
  - displaymanager
  - packages
  - shellprocess@oemfinish
branding: lubuntu
oem-setup: true
"""
SESSIONS = {
    "Lubuntu.desktop": ("Lubuntu", "startlxqt"),
    "lubuntu-live-environment.desktop": (
        "Lubuntu Live Environment", "/usr/local/libexec/jp-revive-live-session"
    ),
    "lubuntu-oem-environment.desktop": ("Lubuntu OEM Environment", "/usr/libexec/start-lubuntu-oem-env"),
}
THEME = "rootfs/usr/share/sddm/themes/jp-revive"
CAL_BRAND = "etc/calamares/branding/jp-revive"
OEM_LAUNCH = """#!/bin/bash
if kdialog --warningyesno "${msg}"; then
  sudo cp /etc/calamares/branding/lubuntu/welcome-oem.png /etc/calamares/branding/lubuntu/welcome.png;
  sudo sed -i "/- welcome$/a \\ \\ - oemid" /etc/calamares/settings.conf;
  sudo cp /etc/calamares/modules/users.conf.oem /etc/calamares/modules/users.conf;
  sudo BROWSER="${BROWSER}" calamares -D8;
fi
"""


def ini(paths):
    config = configparser.ConfigParser(interpolation=None)
    config.optionxform = str
    for path in paths:
        config.read_string(path.read_text(encoding="utf-8"))
    return config


class PrototypeBrandingTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.source = Path(tmp.name) / "input"
        self.output = Path(tmp.name) / "staged"
        self.put("media/boot/grub/grub.cfg", GRUB)
        self.put("media/boot/grub/loopback.cfg", GRUB.replace(
            "/casper/vmlinuz", "/casper/vmlinuz iso-scan/filename=${iso_path}"
        ))
        self.put("media/EFI/boot/bootx64.efi", "fixture EFI bytes")
        self.put("rootfs/etc/sddm.conf.d/lubuntu_settings.conf",
                 "[Theme]\nCurrent=lubuntu\n[X11]\nDisplayServer=x11\n")
        self.put("rootfs/etc/sddm.conf.d/90-jp-revive-keyboard.conf",
                 "[X11]\nDisplayCommand=/usr/local/libexec/jp-revive-sddm-xsetup\n")
        self.put("rootfs/etc/sddm.conf", "[Autologin]\nSession=lubuntu-live-environment\nUser=lubuntu\n")
        self.put("oem/etc/sddm.conf", "[Autologin]\nSession=Lubuntu\nUser=oem\n")
        self.put("oem/usr/bin/calamares-finish-oem",
                 'if kdialog --warningyesno "$msg"; then\n'
                 '  echo "$sddm_file" | sudo tee /etc/sddm.conf\nfi\n')
        self.put("oem/usr/libexec/calamares-oemfinish.sh",
                 '# Remove OEM files from the system.\nrm -rf /etc/calamares\n')
        for name, (label, command) in SESSIONS.items():
            layer = "oem" if name == "lubuntu-oem-environment.desktop" else "rootfs"
            self.put(f"{layer}/usr/share/xsessions/{name}",
                     f"[Desktop Entry]\nName={label}\nName[ja_JP]=旧表示\n"
                     f"Exec={command}\nTryExec={command}\nDesktopNames=LXQt\nType=Application\n")
        self.put("rootfs/etc/calamares/settings.conf", INSTALL)
        self.put("oem/etc/calamares/settings.conf", FINISH)
        for layer in ("rootfs", "oem"):
            self.put(f"{layer}/etc/calamares/modules/welcome.conf", WELCOME)
            self.put(f"{layer}/etc/calamares/modules/locale.conf",
                     'region: "America"\nzone: "New_York"\nlocaleGenPath: "/etc/locale.gen"\n'
                     'geoip:\n    style: "xml"\n    url: "https://geoip.ubuntu.com/lookup"\n')
            self.put(f"{layer}/etc/calamares/branding/lubuntu/branding.desc",
                     "strings:\n    bootloaderEntryName: Ubuntu\n")
        self.put("rootfs/etc/calamares/modules/unpackfs.conf", "unpack: [minimal, standard]\n")
        self.put("rootfs/etc/calamares/modules/shellprocess_addcalamares.conf",
                 'dontChroot: false\ntimeout: 120\nscript:\n'
                 '    - "apt-get update"\n'
                 '    - "apt install -y --no-upgrade -o Acquire::gpgv::Options::=--ignore-time-conflict calamares"\n'
                 '    - "rmdir /tmp/calamares-cdrom-sources"\n')
        self.put("rootfs/etc/calamares/modules/pkgselect_snap_context.conf",
                 'dontChroot: true\n"packages.kritaButton":\n    true: "install-optional-krita"\n')
        optional = ("language-pack", "language-pack-gnome", "language-pack-kde", "hunspell",
                    "libreoffice-help", "libreoffice-l10n")
        self.put("rootfs/etc/calamares/modules/packages.conf", "update_db: true\noperations:\n  - try_install:\n"
                 + "".join(f"      - {name}-$LOCALE\n" for name in optional))
        self.put("oem/etc/calamares/modules/packages.conf", "operations:\n  - remove:\n      - calamares\n")
        self.put("rootfs/etc/calamares/modules/partition.conf", "efiSystemPartition: /boot/efi\n")
        self.put("rootfs/etc/calamares/modules/bootloader.conf", "efiBootloaderId: ubuntu\n")
        self.put("rootfs/etc/calamares/oemconfig.tar.gz", "fixture archive bytes")
        self.put("rootfs/usr/bin/calamares-launch-oem", OEM_LAUNCH)
        for layer in ("media", "rootfs", "oem"):
            base = self.source / layer
            originals = sorted(p for p in base.rglob("*") if p.is_file())
            for algo in ("md5", "sha256"):
                self.put(f"{layer}/{algo}sum.txt", "".join(
                    f"{hashlib.new(algo, path.read_bytes()).hexdigest()}  ./{path.relative_to(base).as_posix()}\n"
                    for path in originals
                ))

    def put(self, path, text):
        file = self.source / path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(text, encoding="utf-8", newline="\n")

    def stage(self, output=None, *, success=True):
        result = subprocess.run(
            [sys.executable, "-B", str(SCRIPT), str(self.source), str(output or self.output)],
            capture_output=True, encoding="utf-8", errors="replace",
        )
        if success:
            self.assertEqual(result.returncode, 0, result.stderr)
        return result

    def read(self, path):
        return (self.output / path).read_text(encoding="utf-8")

    def test_grub_changes_titles_without_rewriting_kernel_or_firmware_paths(self):
        self.stage()
        for name in ("grub.cfg", "loopback.cfg"):
            with self.subTest(name=name):
                path = f"media/boot/grub/{name}"
                original = (self.source / path).read_text(encoding="utf-8")
                expected = original.replace(NORMAL, 'menuentry "Try or Install JP Revive" {')
                expected = expected.replace(SAFE, 'menuentry "JP Revive (safe graphics)" {')
                expected = expected.replace(OEM, 'menuentry "JP Revive OEM install (for manufacturers)" {')
                expected = expected.replace("black/light-gray", "black/cyan")
                self.assertEqual(self.read(path), expected)
        self.assertFalse((self.output / "media/EFI").exists())

    def test_sddm_updates_display_names_and_theme_without_touching_session_identity(self):
        self.stage()
        settings = [self.source / "rootfs/etc/sddm.conf.d/90-jp-revive-keyboard.conf",
                    self.source / "rootfs/etc/sddm.conf.d/lubuntu_settings.conf"]
        settings += sorted((self.output / "rootfs/etc/sddm.conf.d").glob("*.conf"))
        settings += [self.source / "rootfs/etc/sddm.conf"]
        config = ini(settings)
        self.assertEqual(dict(config["Autologin"]), {"Session": "lubuntu-live-environment", "User": "lubuntu"})
        self.assertEqual(config["X11"]["DisplayCommand"], "/usr/local/libexec/jp-revive-sddm-xsetup")
        self.assertEqual(config["Theme"]["Current"], "jp-revive")
        names = ("JP Revive デスクトップ", "JP Revive ライブ環境", "JP Revive OEM セッション")
        for (filename, (_, command)), name in zip(SESSIONS.items(), names, strict=True):
            layer = "oem" if filename == "lubuntu-oem-environment.desktop" else "rootfs"
            path = self.output / layer / "usr/share/xsessions" / filename
            session = ini([path])["Desktop Entry"]
            self.assertEqual(session["Name[ja]"], name)
            self.assertEqual(session["Name[ja_JP]"], name)
            self.assertEqual(session["Exec"], command)
            self.assertEqual(session["TryExec"], command)
            self.assertEqual(session["DesktopNames"], "LXQt")
        metadata = ini([self.output / THEME / "metadata.desktop"])["SddmGreeterTheme"]
        self.assertTrue((self.output / THEME / metadata["MainScript"]).is_file())
        background = ini([self.output / THEME / metadata["ConfigFile"]])["General"]["background"]
        self.assertTrue((self.output / THEME / background).is_file())
        self.assertFalse((self.output / "oem/etc/sddm.conf").exists())

    def test_calamares_only_updates_brand_and_welcome_links_for_install_and_oem(self):
        self.stage()
        for layer, original in (("rootfs", INSTALL), ("oem", FINISH)):
            with self.subTest(layer=layer):
                self.assertEqual(self.read(f"{layer}/etc/calamares/settings.conf"),
                                 original.replace("branding: lubuntu", "branding: jp-revive"))
                self.assertEqual(self.read(f"{layer}/etc/calamares/modules/welcome.conf"),
                                 WELCOME.replace("https://lubuntu.me/donate/", "false"))
                brand = self.read(f"{layer}/{CAL_BRAND}/branding.desc")
                self.assertRegex(brand, r"(?m)^componentName: jp-revive$")
                self.assertRegex(brand, r"(?m)^    productName: JP Revive$")
                self.assertRegex(brand, r"(?m)^    bootloaderEntryName: Ubuntu$")
                welcome = "welcome-oem.png" if layer == "oem" else "welcome.png"
                self.assertIn(f'productWelcome: "{welcome}"', brand)
                for key in ("productLogo", "productIcon", "productWelcome", "slideshow"):
                    match = re.search(rf'(?m)^ *{key}: "([^"]+)"$', brand)
                    self.assertIsNotNone(match, key)
                    self.assertTrue((self.output / layer / CAL_BRAND / match[1]).is_file())
        for name in ("unpackfs", "partition", "bootloader"):
            self.assertFalse((self.output / f"rootfs/etc/calamares/modules/{name}.conf").exists())
        self.assertFalse((self.output / "rootfs/etc/calamares/oemconfig.tar.gz").exists())

    def test_calamares_uses_ubuntu_2604_codename_in_both_brand_descriptors(self):
        self.stage()
        for layer in ("rootfs", "oem"):
            with self.subTest(layer=layer):
                brand = self.read(f"{layer}/{CAL_BRAND}/branding.desc")
                self.assertRegex(brand, r"(?m)^    shortVersion: resolute$")

    def test_calamares_hides_support_link_until_a_public_url_is_available(self):
        self.stage()
        for layer in ("rootfs", "oem"):
            with self.subTest(layer=layer):
                brand = self.read(f"{layer}/{CAL_BRAND}/branding.desc")
                self.assertRegex(brand, r'(?m)^    supportUrl: ""$')

    def test_oem_launcher_keeps_all_steps_and_targets_the_new_welcome_assets(self):
        self.stage()
        expected = OEM_LAUNCH.replace("/branding/lubuntu/welcome", "/branding/jp-revive/welcome")
        self.assertEqual(self.read("rootfs/usr/bin/calamares-launch-oem"), expected)
        self.assertTrue((self.output / "rootfs" / CAL_BRAND / "welcome-oem.png").is_file())

    def test_overlay_preserves_source_and_verifies_new_assets_in_both_manifests(self):
        before = {p: p.read_bytes() for p in self.source.rglob("*") if p.is_file()}
        self.stage()
        self.assertEqual({p: p.read_bytes() for p in self.source.rglob("*") if p.is_file()}, before)
        for layer in ("media", "rootfs", "oem"):
            out = self.output / layer
            expected = {p.relative_to(self.source / layer).as_posix() for p in before
                        if p.is_relative_to(self.source / layer) and p.name not in ("md5sum.txt", "sha256sum.txt")}
            expected.update(p.relative_to(out).as_posix() for p in out.rglob("*")
                            if p.is_file() and p.name not in ("md5sum.txt", "sha256sum.txt"))
            for algo in ("md5", "sha256"):
                manifest = (out / f"{algo}sum.txt").read_bytes()
                self.assertNotIn(b"\r", manifest)
                seen = set()
                for line in manifest.decode("utf-8").splitlines():
                    digest, relative = line.split("  ./", 1)
                    staged = out / relative
                    path = staged if staged.is_file() else self.source / layer / relative
                    self.assertEqual(digest, hashlib.new(algo, path.read_bytes()).hexdigest(), relative)
                    self.assertNotIn(relative, seen)
                    seen.add(relative)
                self.assertEqual(seen, expected)

    def test_existing_output_and_paths_inside_input_are_rejected(self):
        for path in (self.source, self.source / "nested"):
            with self.subTest(path=path):
                result = self.stage(path, success=False)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("入力ツリー外の未作成ディレクトリ", result.stderr)
        self.assertFalse((self.source / "nested").exists())


if __name__ == "__main__":
    unittest.main()
