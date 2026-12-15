import importlib.util
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


@unittest.skipUnless(sys.platform.startswith("linux"), "SDDM runs the X11 setup hook on Linux")
class GreeterLayoutTest(unittest.TestCase):
    def test_xsetup_honors_the_users_order_and_matching_variants(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            keyboard = base/"keyboard"
            args = base/"args"
            executable = base/"setxkbmap"
            executable.write_text('#!/bin/sh\nprintf "%s\\n" "$@" > "$P15_ARGS"\n')
            executable.chmod(0o755)
            script = (ROOT/"config/iso/sddm-xsetup").read_text()
            script = script.replace("/etc/default/keyboard", str(keyboard)).replace(
                "/usr/share/sddm/scripts/Xsetup", str(base/"absent"))
            env = dict(os.environ, PATH=tmp+":"+os.environ["PATH"], P15_ARGS=str(args))
            for order, variants in (("us,jp", "intl,kana"), ("jp,us", "kana,intl"), ("us", "intl")):
                with self.subTest(order=order):
                    keyboard.write_text(f'XKBMODEL=jp106\nXKBLAYOUT={order}\nXKBVARIANT={variants}\n'
                                        'XKBOPTIONS=grp:alt_shift_toggle\n')
                    subprocess.run(["sh"], input=script, text=True, env=env, check=True)
                    self.assertEqual(args.read_text().splitlines(),
                                     ["-model", "jp106", "-layout", order, "-option", "",
                                      "-variant", variants, "-option", "grp:alt_shift_toggle"])


class InstallerLocaleTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.keyboard = self.root/"etc/default/keyboard"
        self.keyboard.parent.mkdir(parents=True)
        self.keyboard.write_text('XKBMODEL="jp106"\nXKBLAYOUT="us,jp"\nXKBVARIANT="kana"\n'
                                 'XKBOPTIONS="grp:alt_shift_toggle"\n')
        self.xorg = self.root/"etc/X11/xorg.conf.d/00-keyboard.conf"
        self.xorg.parent.mkdir(parents=True)
        self.xorg.write_text('Section "InputClass"\n  Option "XkbLayout" "us,jp"\n'
                             '  Option "XkbVariant" "kana"\nEndSection\n')
        self.profile = self.root/"etc/skel/.config/fcitx5/profile"
        self.profile.parent.mkdir(parents=True)
        self.profile.write_bytes((ROOT/"config/overlay"/self.profile.relative_to(self.root)).read_bytes())
        spec = importlib.util.spec_from_file_location("localejob", ROOT/"config/iso/calamares/jprevivelocale/main.py")
        self.job = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.job)

    def test_japanese_selection_keeps_us_fallback_and_variant_positions(self):
        self.job.configure_keyboard(self.root, "jp", "kana", "us", "")
        self.assertIn('XKBLAYOUT="jp,us"', self.keyboard.read_text())
        self.assertIn('XKBVARIANT="kana,"', self.keyboard.read_text())
        self.assertIn('grp:alt_shift_toggle', self.keyboard.read_text())
        self.assertIn('"XkbLayout" "jp,us"', self.xorg.read_text())
        self.assertIn('"XkbVariant" "kana,"', self.xorg.read_text())

    def test_explicit_us_and_multiple_layouts_keep_the_saved_order(self):
        for selected in ("us", "us,jp"):
            before = [p.read_bytes() for p in (self.keyboard, self.xorg)]
            self.job.configure_keyboard(self.root, selected, "", "", "")
            self.assertEqual(before, [p.read_bytes() for p in (self.keyboard, self.xorg)])
        self.assertIn("Default Layout=us", self.profile.read_text())
        self.assertIn("Name=mozc", self.profile.read_text())

    def test_unquoted_debian_keyboard_file_and_independent_variant(self):
        self.keyboard.write_text("XKBMODEL=jp106\nXKBLAYOUT=us,jp\nXKBVARIANT=\n")
        self.job.configure_keyboard(self.root, "jp", "", "us", "intl")
        self.assertIn('XKBLAYOUT="jp,us"', self.keyboard.read_text())
        self.assertIn('XKBVARIANT=",intl"', self.keyboard.read_text())

    def test_explicit_multigroup_starts_fcitx_on_the_first_selected_group(self):
        self.job.configure_keyboard(self.root, "us,jp", "intl,", "", "")
        self.assertIn('XKBLAYOUT="us,jp"', self.keyboard.read_text())
        self.assertIn("Default Layout=us-intl", self.profile.read_text())
        self.assertIn("Name=keyboard-us-intl", self.profile.read_text())

    def test_package_policy_respects_locale_and_oem_role(self):
        optional = ["hunspell-$LOCALE", "libreoffice-l10n-$LOCALE"]
        self.assertEqual(self.job.extra_operations("ja", optional), [])
        self.assertEqual(self.job.extra_operations("de", optional), [{"try_install": optional}])
        self.assertEqual(self.job.extra_operations("de", []), [])
