"""実環境への導入を伴わない設定生成と実行条件の検証。"""

import configparser
from pathlib import Path
import platform
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import prepare


class PrepareTest(unittest.TestCase):
    def setUp(self):
        self.base, self.recommends = prepare.load_config()
        self.packages = prepare.load_packages()

    def test_stage_generates_japanese_defaults_and_package_plan(self):
        with tempfile.TemporaryDirectory() as folder:
            stage = Path(folder) / "stage"
            prepare.stage_profile(stage, self.packages, self.recommends)
            etc = stage / "rootfs" / "etc"
            self.assertEqual((etc / "locale.conf").read_text(), "LANG=ja_JP.UTF-8\n")
            keyboard = (etc / "default" / "keyboard").read_text()
            self.assertIn('XKBMODEL="jp106"\nXKBLAYOUT="jp"\n', keyboard)
            self.assertIn("run_im fcitx5\n", (etc / "skel" / ".xinputrc").read_text(encoding="utf-8"))
            profile = configparser.ConfigParser()
            profile.read(etc / "skel" / ".config" / "fcitx5" / "profile", encoding="utf-8")
            self.assertEqual(profile["Groups/0"]["DefaultIM"], "mozc")
            self.assertEqual(profile["Groups/0/Items/0"]["Name"], "keyboard-jp")
            self.assertEqual(profile["Groups/0/Items/1"]["Name"], "mozc")
            self.assertFalse((etc / "skel" / ".config" / "autostart" / "picom.desktop").exists())
            self.assertIn("fcitx5-mozc", self.packages)
            self.assertIn("unattended-upgrades", self.packages)
            self.assertEqual((stage / "packages.list").read_text().splitlines(), self.packages)
            self.assertEqual(
                (stage / "apt-install.txt").read_text().split(),
                ["apt-get", "--no-remove", "-o", "APT::Install-Recommends=false", "install", *self.packages],
            )

    def test_minimal_package_plan_provides_the_branded_greeter_controls(self):
        with tempfile.TemporaryDirectory() as folder:
            stage = Path(folder) / "stage"
            prepare.stage_profile(stage, self.packages, self.recommends)
            requested = (stage / "packages.list").read_text().splitlines()
            self.assertIn("qml6-module-qtquick-controls", requested)
            self.assertFalse(any(name.startswith("libreoffice") for name in requested))

    def test_stage_can_disable_picom_autostart_for_new_users(self):
        with tempfile.TemporaryDirectory() as folder:
            output = Path(folder) / "stage"
            result = subprocess.run(
                [sys.executable, prepare.__file__, "stage", "--disable-picom", str(output)],
                capture_output=True, text=True,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            override = output / "rootfs/etc/skel/.config/autostart/picom.desktop"
            entry = configparser.ConfigParser()
            entry.read(override, encoding="utf-8")
            self.assertTrue(entry["Desktop Entry"].getboolean("Hidden"))
            self.assertEqual(entry["Desktop Entry"]["Exec"], "picom")
            self.assertEqual((output / "packages.list").read_text().splitlines(), self.packages)

    def test_stage_refuses_to_overwrite_existing_output(self):
        with tempfile.TemporaryDirectory() as folder:
            output = Path(folder)
            existing = output / "packages.list"
            existing.write_text("keep\n")
            with self.assertRaises(FileExistsError):
                prepare.stage_profile(output, self.packages, self.recommends)
            self.assertEqual(existing.read_text(), "keep\n")
            self.assertFalse((output / "rootfs").exists())

    def test_package_lists_reject_option_syntax_and_duplicates(self):
        with tempfile.TemporaryDirectory() as folder:
            config = Path(folder)
            (config / "packages").mkdir()
            (config / "packages" / "standard.list").write_text("fcitx5\n")
            japanese = config / "packages" / "japanese.list"
            with patch.object(prepare, "CONFIG", config):
                for entry in ("--allow-unauthenticated", "fcitx5", "fcitx5-"):
                    japanese.write_text(entry + "\n")
                    with self.subTest(entry=entry), self.assertRaises(ValueError):
                        prepare.load_packages()

    def test_apt_plan_checks_guest_and_only_invokes_simulation(self):
        supported = {"ID": "ubuntu", "VERSION_CODENAME": "resolute"}
        with (
            patch.object(platform, "system", return_value="Linux") as system,
            patch.object(platform, "freedesktop_os_release", return_value=supported) as release,
            patch.object(subprocess, "check_output", return_value="amd64\n") as architecture,
            patch.object(subprocess, "run") as run,
        ):
            prepare.apt_plan(self.base, self.packages, self.recommends)
            run.assert_called_once_with(
                ["apt-get", "--simulate", "--no-remove", "-o", "APT::Install-Recommends=false",
                 "install", *self.packages],
                check=True,
            )
            run.reset_mock()
            architecture.return_value = "arm64\n"
            with self.assertRaises(ValueError):
                prepare.apt_plan(self.base, self.packages, self.recommends)
            run.assert_not_called()
            architecture.reset_mock()
            release.return_value = {"ID": "ubuntu", "VERSION_CODENAME": "noble"}
            with self.assertRaises(ValueError):
                prepare.apt_plan(self.base, self.packages, self.recommends)
            architecture.assert_not_called()
            release.reset_mock()
            system.return_value = "Windows"
            with self.assertRaises(ValueError):
                prepare.apt_plan(self.base, self.packages, self.recommends)
            release.assert_not_called()


if __name__ == "__main__":
    unittest.main()
