import importlib.util
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / "config/iso/calamares"


def office_module():
    spec = importlib.util.spec_from_file_location("office", ROOT / "scripts/iso-office-ja.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class StandardJapaneseTests(unittest.TestCase):
    def test_minimal_never_invokes_apt(self):
        office = office_module()
        with patch.object(office, "installed", return_value=None), patch.object(office, "install") as install:
            office.configure("minimal")
            install.assert_not_called()

    def test_standard_installs_once_and_live_inherits(self):
        office = office_module()
        packages = dict.fromkeys(("libreoffice-core", "libreoffice-common", "libreoffice-writer"), office.VERSION)
        with patch.object(office, "installed", side_effect=packages.get), patch.object(
            office, "install", side_effect=lambda: packages.update({office.PACKAGE: office.VERSION})
        ) as install:
            office.configure("minimal.standard")
            office.configure("minimal.standard.live")
            self.assertEqual(install.call_count, 1)

    def test_mismatch_stops_before_install(self):
        office = office_module()
        with patch.object(office, "installed", return_value="different"), patch.object(office, "install") as install:
            with self.assertRaises(ValueError):
                office.configure("minimal.standard")
            install.assert_not_called()

    def test_only_identical_owned_live_files_inherit(self):
        office = office_module()
        with tempfile.TemporaryDirectory() as tmp:
            lower, upper = Path(tmp)/"standard", Path(tmp)/"live"
            for directory in (lower, upper):
                directory.mkdir()
                (directory/"payload").write_bytes(b"identical")
                (directory/"untouched").write_bytes(b"other package")
                (directory/"changed").write_text(directory.name)
            office.inherit(upper, lower, ["/payload", "/changed"])
            self.assertFalse((upper/"payload").exists())
            self.assertEqual((upper/"changed").read_text(), "live")
            self.assertTrue((upper/"untouched").exists())

    def test_native_translation_contexts_and_slides(self):
        catalog = ET.parse(ASSETS/"ja.ts")
        messages = {(c.findtext("name"), m.findtext("source")): m.findtext("translation")
                    for c in catalog.findall("context") for m in c.findall("message")}
        for context, key in [("PackageSelectViewStep", "Customize"),
                             *(("pkgselect", s) for s in ("Normal Installation", "Minimal Installation",
                               "Full Installation", "Only the desktop environment"))]:
            self.assertRegex(messages[context, key], r"[ぁ-龯]")
        slides = [s for (context, s) in messages if context == "InstallSlideshow"]
        # At 800px Calamares narrows its sidebar to 100px. The page title has more room.
        self.assertEqual(messages["PackageSelectViewStep", "Customize"], "方式の選択")
        self.assertEqual(messages["pkgselect", "Installation Mode"], "インストール方式")
        self.assertEqual(len(slides), 6)
        for source in slides:
            self.assertIn(source, (ASSETS/"show.qml").read_text(encoding="utf-8"))

    def test_build_hooks_and_unpack_layer(self):
        build = (ROOT/"scripts/build-iso.sh").read_text(encoding="utf-8")
        self.assertIn('chroot "$root" python3 - "$layer"', build)
        self.assertIn("calamares-jp-revive_ja.qm", build)
        for listing in (ROOT/"config/packages").glob("*.list"):
            self.assertNotIn("libreoffice-l10n-ja", listing.read_text(encoding="utf-8").splitlines())

    def test_unexpected_pack_in_minimal_fails_the_build(self):
        office = office_module()
        with patch.object(office, "installed", return_value=office.VERSION):
            with self.assertRaisesRegex(ValueError, "minimal"):
                office.configure("minimal")
