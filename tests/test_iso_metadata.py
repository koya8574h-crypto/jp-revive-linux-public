"""公式ISOの起動行と整合性リストを更新する際の回帰試験。"""

import hashlib
from pathlib import Path
from runpy import run_path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest


SCRIPT = Path(__file__).resolve().parents[1] / "scripts/iso-metadata.py"
METADATA = run_path(str(SCRIPT))


class IsoMetadataTest(unittest.TestCase):
    def test_localizes_casper_entries_and_keeps_boot_options(self):
        with TemporaryDirectory() as folder:
            source = Path(folder) / "input"
            output = Path(folder) / "output"
            for root in (source, output):
                (root / "boot/grub").mkdir(parents=True)
            relative = Path("boot/grub/grub.cfg")
            (source / relative).write_text(
                'menuentry "Try or Install Lubuntu" {\n'
                '    linux /casper/vmlinuz nomodeset --- quiet splash\n'
                '    initrd /casper/initrd\n}\n'
                'menuentry "UEFI Firmware Settings" {\n    fwsetup\n}\n',
                encoding="utf-8",
            )
            METADATA["update_grub"](source, output)
            result = (output / relative).read_text(encoding="utf-8")
            self.assertIn('menuentry "Try or Install JP Revive"', result)
            self.assertIn(
                "nomodeset locale=ja_JP.UTF-8 keyboard-configuration/modelcode=jp106"
                " keyboard-configuration/layoutcode=jp --- quiet splash",
                result,
            )
            self.assertIn("initrd /casper/initrd", result)
            self.assertIn("UEFI Firmware Settings", result)

    def test_recalculates_only_changed_iso_paths(self):
        with TemporaryDirectory() as folder:
            source = Path(folder) / "input"
            output = Path(folder) / "output"
            source.mkdir()
            output.mkdir()
            checksums = source / "md5sum.txt"
            same = "a" * 32
            checksums.write_text(f'{"b" * 32}  ./changed\n{same} *same\n', encoding="utf-8")
            (output / "changed").write_bytes(b"new")
            METADATA["update_checksums"](source, output)
            digest = hashlib.md5(b"new").hexdigest()
            self.assertEqual(
                (output / "md5sum.txt").read_text(encoding="utf-8"),
                f"{digest}  ./changed\n{same} *same\n",
            )

    def test_lists_new_staged_files_in_both_checksum_manifests(self):
        with TemporaryDirectory() as folder:
            source = Path(folder) / "input"
            output = Path(folder) / "output"
            source.mkdir()
            (output / "branding").mkdir(parents=True)
            (source / "unlisted").write_bytes(b"upstream")
            (output / "unlisted").write_bytes(b"staged replacement")
            added = b"JP Revive\n"
            (output / "branding/about.txt").write_bytes(added)
            baseline = {
                "md5sum.txt": f'{"a" * 32}  ./unchanged\n',
                "sha256sum.txt": f'{"b" * 64}  ./unchanged\n',
            }
            for name, content in baseline.items():
                (source / name).write_text(content, encoding="utf-8")

            METADATA["update_checksums"](source, output)

            for name, algorithm in (("md5sum.txt", "md5"), ("sha256sum.txt", "sha256")):
                with self.subTest(manifest=name):
                    digest = hashlib.new(algorithm, added).hexdigest()
                    self.assertEqual(
                        (output / name).read_bytes(),
                        (baseline[name] + f"{digest}  ./branding/about.txt\n").encode("utf-8"),
                    )

    def test_cli_omits_explicitly_removed_files_from_checksum_manifests(self):
        with TemporaryDirectory() as folder:
            source = Path(folder) / "input"
            output = Path(folder) / "output"
            for root in (source, output):
                (root / "boot/grub").mkdir(parents=True)
            (source / "boot/grub/grub.cfg").write_text(
                'menuentry "Try or Install Lubuntu" {\n'
                '    linux /casper/vmlinuz --- quiet splash\n}\n',
                encoding="utf-8",
            )
            old_logo = source / "old logo.svg"
            old_logo.write_bytes(b"old logo")
            (source / "unchanged").write_bytes(b"retained")
            baseline = {
                "md5sum.txt": f'{"a" * 32}  ./unchanged\n',
                "sha256sum.txt": "",
            }
            for name, content in baseline.items():
                (source / name).write_text(
                    f'{"c" * (32 if name == "md5sum.txt" else 64)}  ./old logo.svg\n'
                    + content,
                    encoding="utf-8",
                )

            result = subprocess.run(
                [sys.executable, str(SCRIPT), str(source), str(output), "--remove", "./old logo.svg"],
                capture_output=True,
                text=True,
            )

            self.assertEqual(result.returncode, 0, result.stderr)
            for name, content in baseline.items():
                with self.subTest(manifest=name):
                    self.assertEqual((output / name).read_text(encoding="utf-8"), content)
                    self.assertIn("./old logo.svg", (source / name).read_text(encoding="utf-8"))
            self.assertEqual(old_logo.read_bytes(), b"old logo")

    def test_rejects_staging_and_removing_the_same_path(self):
        with TemporaryDirectory() as folder:
            source = Path(folder) / "input"
            output = Path(folder) / "output"
            source.mkdir()
            output.mkdir()
            (source / "md5sum.txt").write_text(f'{"a" * 32}  ./logo.svg\n', encoding="utf-8")
            (output / "logo.svg").write_bytes(b"staged logo")

            with self.assertRaises(ValueError):
                METADATA["update_checksums"](source, output, removed_paths=["logo.svg"])

            self.assertFalse((output / "md5sum.txt").exists())

    def test_cli_updates_disk_info_checksum_and_both_grub_menus(self):
        with TemporaryDirectory() as folder:
            source = Path(folder) / "input"
            output = Path(folder) / "output"
            for root in (source, output):
                (root / "boot/grub").mkdir(parents=True)
                (root / ".disk").mkdir()
            menu = (
                'menuentry "Try or Install Lubuntu" {\n'
                '    linux /casper/vmlinuz {loop}--- quiet splash\n'
                '    initrd /casper/initrd\n}\n'
                'menuentry "Lubuntu (safe graphics)" {\n'
                '    linux /casper/vmlinuz {loop}nomodeset --- quiet splash\n'
                '    initrd /casper/initrd\n}\n'
            )
            loop_option = "iso-scan/filename=${iso_path} "
            original_files = {
                ".disk/info": b"Lubuntu 26.04.1 LTS amd64\n",
                "boot/grub/grub.cfg": menu.replace("{loop}", "").encode("utf-8"),
                "boot/grub/loopback.cfg": menu.replace("{loop}", loop_option).encode("utf-8"),
            }
            for path, data in original_files.items():
                (source / path).write_bytes(data)
            (source / "md5sum.txt").write_text(
                "".join(f"{hashlib.md5(data).hexdigest()}  ./{path}\n"
                        for path, data in original_files.items()),
                encoding="utf-8",
            )
            new_info = b"JP Revive development fixture (amd64)\n"
            (output / ".disk/info").write_bytes(new_info)

            result = subprocess.run(
                [sys.executable, str(SCRIPT), str(source), str(output)],
                capture_output=True,
                text=True,
            )

            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual((output / ".disk/info").read_bytes(), new_info)
            jp_options = (
                "locale=ja_JP.UTF-8 keyboard-configuration/modelcode=jp106 "
                "keyboard-configuration/layoutcode=jp"
            )
            for name, boot_option in (("grub.cfg", ""), ("loopback.cfg", loop_option)):
                with self.subTest(menu=name):
                    result_menu = (output / "boot/grub" / name).read_text(encoding="utf-8")
                    self.assertIn('menuentry "Try or Install JP Revive"', result_menu)
                    self.assertIn('menuentry "JP Revive (safe graphics)"', result_menu)
                    self.assertIn(f"{boot_option}{jp_options} --- quiet splash", result_menu)
                    self.assertIn(f"{boot_option}nomodeset {jp_options} --- quiet splash", result_menu)
                    self.assertEqual(result_menu.count("initrd /casper/initrd"), 2)
            manifest = (output / "md5sum.txt").read_text(encoding="utf-8")
            self.assertEqual(
                manifest.splitlines(),
                [f"{hashlib.md5((output / path).read_bytes()).hexdigest()}  ./{path}"
                 for path in original_files],
            )
            for path, data in original_files.items():
                self.assertEqual((source / path).read_bytes(), data)
