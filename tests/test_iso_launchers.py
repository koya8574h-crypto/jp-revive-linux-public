import importlib.util
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


SPEC = importlib.util.spec_from_file_location(
    "iso_launchers", Path(__file__).resolve().parents[1] / "scripts/iso-launchers.py"
)
launchers = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(launchers)


class IsoLaunchersTest(unittest.TestCase):
    def test_firefox_keeps_field_codes_and_private_window_action(self):
        source = (
            "[Desktop Entry]\nName=Firefox\nExec=firefox %u\n"
            "Icon=${SNAP}/icon.png\nActions=new-private-window;\n"
            "[Desktop Action new-private-window]\nExec=firefox --private-window %u\n"
        )
        result = launchers.firefox_launcher(source)
        self.assertIn("TryExec=/snap/bin/firefox\n", result)
        self.assertIn("Exec=env GTK_IM_MODULE=xim /snap/bin/firefox %u\n", result)
        self.assertIn("Exec=env GTK_IM_MODULE=xim /snap/bin/firefox --private-window %u\n", result)
        self.assertIn("Icon=/snap/firefox/current/icon.png\n", result)
        with self.assertRaises(ValueError):
            launchers.firefox_launcher(source + "Exec=other-command\n")

    def test_live_launcher_keeps_session_identity(self):
        with tempfile.TemporaryDirectory() as directory:
            desktop = Path(directory) / "lubuntu-live-environment.desktop"
            desktop.write_text(
                "[Desktop Entry]\nName=Lubuntu Live Environment\n"
                "Type=Application\nExec=/usr/libexec/start-lubuntu-live-env\n",
                encoding="utf-8",
            )
            launchers.localize_live_session(desktop)
            self.assertIn("Name=Lubuntu Live Environment\n", desktop.read_text(encoding="utf-8"))
            self.assertIn("Exec=/usr/local/libexec/jp-revive-live-session\n", desktop.read_text(encoding="utf-8"))

    def test_live_cli_keeps_provisional_display_and_desktop_id(self):
        with tempfile.TemporaryDirectory() as directory:
            desktop = Path(directory) / "lubuntu-live-environment.desktop"
            original = (
                "[Desktop Entry]\nName=JP Revive\nName[ja]=JP Revive ライブ環境\n"
                "Type=Application\nDesktopNames=Lubuntu\n"
                "Exec=/usr/libexec/start-lubuntu-live-env\n"
            )
            desktop.write_text(original, encoding="utf-8")
            result = subprocess.run(
                [sys.executable, SPEC.origin, "live", str(desktop)],
                capture_output=True,
                text=True,
            )

            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual([path.name for path in Path(directory).iterdir()],
                             ["lubuntu-live-environment.desktop"])
            self.assertEqual(
                desktop.read_text(encoding="utf-8"),
                original.replace("Exec=/usr/libexec/start-lubuntu-live-env\n",
                                 "Exec=/usr/local/libexec/jp-revive-live-session\n"),
            )
