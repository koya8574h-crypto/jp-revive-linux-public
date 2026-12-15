"""Exercise the staged layers and the OEM archive consumed by the real installer."""
import hashlib
import json
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
import tarfile
import unittest

import test_prototype_branding as fixtures

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts/iso-branding.py"
BRAND = Path("etc/calamares/branding/jp-revive")


class BrandIntegrationTest(unittest.TestCase):
    def setUp(self):
        base = fixtures.PrototypeBrandingTest()
        base.setUp()
        self.addCleanup(base.doCleanups)
        self.stage = base.source / "rootfs"
        self.src = base.source
        self.qm = self.src / "catalog.qm"
        self.qm.write_bytes(b"already compiled test catalog")

    def apply(self, layer):
        args = [sys.executable, "-B", str(SCRIPT), layer, str(self.stage), str(self.qm)]
        proc = subprocess.run(args, capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0, proc.stderr)

    def test_only_oem_apt_install_gets_a_bounded_process_group(self):
        conf = self.stage / "etc/calamares/modules/shellprocess_addcalamares.conf"
        before = conf.read_text()
        with tarfile.open(self.stage / "etc/calamares/oemconfig.tar.gz", "w:gz") as tar:
            tar.add(self.src / "oem", arcname="lubuntu/oemconfig")
        self.apply("minimal.standard.live")
        expected = before.replace('    - "apt install', '    - command: "exec timeout -k 15s 300s apt install')
        expected = expected.replace(' calamares"\n', ' calamares"\n      timeout: 360\n')
        self.assertEqual(conf.read_text(), expected)

    def test_oem_apt_change_rejects_unexpected_upstream_command(self):
        conf = self.stage / "etc/calamares/modules/shellprocess_addcalamares.conf"
        with tarfile.open(self.stage / "etc/calamares/oemconfig.tar.gz", "w:gz") as tar:
            tar.add(self.src / "oem", arcname="lubuntu/oemconfig")
        conf.write_text(conf.read_text().replace("apt install", "other install"))
        result = subprocess.run([sys.executable, "-B", str(SCRIPT), "minimal.standard.live",
                                 str(self.stage), str(self.qm)], capture_output=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn(b"calamares", result.stderr)
        self.assertIn(b"ignore", result.stderr)

    def test_sddm_theme_starts_at_minimal_and_reaches_live(self):
        live = self.stage/"usr/share/xsessions/lubuntu-live-environment.desktop"
        original = live.read_bytes()
        live.unlink()
        self.apply("minimal")
        self.apply("minimal.standard")
        self.assertTrue((self.stage/"usr/share/sddm/themes/jp-revive/mark.png").exists())
        theme = (self.stage/"usr/share/sddm/themes/jp-revive/Main.qml").read_text(encoding="utf-8")
        self.assertNotRegex(theme, r"(?m)^\s*focus:\s*!*username\.text")
        self.assertIn("Component.onCompleted:", theme)
        self.assertIn("JP Revive デスクトップ", (live.parent/"Lubuntu.desktop").read_text(encoding="utf-8"))
        self.assertFalse((self.stage/BRAND).exists())
        self.assertIn("DisplayCommand=", (self.stage/"etc/sddm.conf.d/90-jp-revive-keyboard.conf").read_text())
        live.write_bytes(original)

    def test_installer_arms_snap_seed_wait_only_for_regular_non_oem_targets(self):
        archive = self.stage / "etc/calamares/oemconfig.tar.gz"
        directory = self.stage / "etc/calamares"
        context = directory / "modules/pkgselect_snap_context.conf"
        upstream = context.read_text().rstrip() + "\n"
        with tarfile.open(archive, "w:gz") as tar:
            tar.add(self.src / "oem", arcname="lubuntu/oemconfig")
        self.apply("minimal.standard.live")
        result = context.read_text()
        self.assertTrue(result.startswith(upstream))
        addition = result[len(upstream):].strip()
        self.assertTrue(addition, "The regular installer did not configure the first Firefox seed")
        rules = json.loads("{" + addition + "}")
        self.assertEqual(set(rules), {"installation_data.unpack_regular"})
        actions = rules["installation_data.unpack_regular"]
        self.assertEqual(set(actions), {"true"})
        command = shlex.split(actions["true"])
        self.assertEqual(command[0], "sh")
        self.assertEqual(command[2:], ["${ROOT}"])
        installer = self.stage / command[1].lstrip("/")
        self.assertTrue(installer.is_file())
        self.assertTrue((directory / "jp-revive-first-seed.service").is_file())
        self.assertFalse((self.stage / "etc/systemd/system/sddm.service.wants/jp-revive-first-seed.service").exists())
        with tarfile.open(archive) as tar:
            self.assertFalse(any("jp-revive-first-seed" in name for name in tar.getnames()))
        if sys.platform.startswith("linux"):
            self.assertIsNotNone(shutil.which("systemctl"))
            for mode in ("regular", "oem"):
                target = self.src / mode / "target"
                (target / "usr/lib/systemd/system").mkdir(parents=True)
                (target / "etc").mkdir()
                if mode == "oem":
                    (directory / "OEM_MODE_ACTIVATED").touch()
                subprocess.run(["sh", str(installer), str(target)], check=True)
                wants = target / "etc/systemd/system/sddm.service.wants/jp-revive-first-seed.service"
                self.assertEqual(wants.is_symlink(), mode == "regular")

    def test_installer_leaves_full_width_for_map_and_keyboard(self):
        # An 800px screen cannot fit the 780px map beside the steps widget.
        archive = self.stage / "etc/calamares/oemconfig.tar.gz"
        with tarfile.open(archive, "w:gz") as tar:
            tar.add(self.src / "oem", arcname="lubuntu/oemconfig")
        self.apply("minimal.standard.live")
        with tarfile.open(archive) as tar:
            tar.extractall(self.src / "check", filter="data")
        for root in (self.stage, self.src / "check/lubuntu/oemconfig"):
            brand = root / BRAND
            with self.subTest(root=root):
                desc = (brand / "branding.desc").read_text(encoding="utf-8")
                self.assertIn("sidebar: qml,top", desc.splitlines())
                panel = brand / "calamares-sidebar.qml"
                source = ROOT / "config/branding-prototype/calamares" / panel.name
                self.assertEqual(panel.read_bytes(), source.read_bytes())
                self.assertIn("ViewManager.currentStepIndex", panel.read_text(encoding="utf-8"))
                # A top bar alone still clips 7px off the right of the map.
                qss = (brand / "stylesheet.qss").read_text(encoding="utf-8")
                self.assertRegex(qss, r"#viewManagerStack\s*\{[^}]*margin:\s*0px -8px;")
                self.assertRegex(qss, r"#LE_TestKeyboard\s*\{[^}]*min-width:\s*400px;")
                self.assertRegex(qss, r"#groupSelector\s*\{[^}]*min-width:\s*160px;")

    def test_live_and_oem_have_independent_descriptors_and_one_slideshow(self):
        archive = self.stage/"etc/calamares/oemconfig.tar.gz"
        # Upstream pkgselect catalogs still translate existing options in other locales.
        for root in (self.stage, self.src/"oem"):
            lang = root/"etc/calamares/branding/lubuntu/lang"
            lang.mkdir(exist_ok=True)
            (lang/"calamares-lubuntu_pt_BR.qm").write_bytes(b"upstream Portuguese")
            (lang/"calamares-lubuntu_ja.qm").write_bytes(b"upstream Japanese")
        with tarfile.open(archive,"w:gz") as tar:
            tar.add(self.src/"oem", arcname="lubuntu/oemconfig")
        self.apply("minimal.standard.live")
        with tarfile.open(archive) as tar:
            tar.extractall(self.src/"check", filter="data")
        oem = self.src/"check/lubuntu/oemconfig"
        for base,welcome in ((self.stage,"welcome.png"),(oem,"welcome-oem.png")):
            brand = base/BRAND
            desc = (brand/"branding.desc").read_text()
            self.assertIn('productWelcome: "'+welcome+'"',desc)
            self.assertIn('shortVersion: resolute',desc)
            self.assertEqual((brand/"lang/calamares-jp-revive_ja.qm").read_bytes(),self.qm.read_bytes())
            self.assertEqual((brand/"lang/calamares-jp-revive_pt_BR.qm").read_bytes(), b"upstream Portuguese")
            self.assertEqual((brand/"show.qml").read_bytes(),(ROOT/"config/iso/calamares/show.qml").read_bytes())
            self.assertIn("JP Revive", (brand/"LocalizedSlide.qml").read_text(encoding="utf-8"))
            # The Qt main window is called mainApp. Its startup minimum would
            # otherwise remain 1024 px wide after changing the screen size.
            qss = (brand/"stylesheet.qss").read_text()
            self.assertRegex(qss, r"#mainApp\s*\{[^}]*min-width:\s*800px")
            self.assertRegex(qss, r"#mainApp\s*\{[^}]*min-height:\s*520px")
            self.assertNotIn("lubuntu", (brand/"show.qml").read_text().lower())
        self.assertEqual((oem/"etc/sddm.conf").read_bytes(),(self.src/"oem/etc/sddm.conf").read_bytes())
        self.assertEqual((oem/"etc/calamares/settings.conf").read_text(),
                         fixtures.FINISH.replace("branding: lubuntu","branding: jp-revive")
                         .replace("[ local ]", "[ local, /etc/calamares/jp-revive-modules ]")
                         .replace("  - localecfg", "  - jprevivelocale\n  - localecfg"))

    def test_live_and_oem_offer_tokyo_and_keep_oem_package_removal(self):
        archive = self.stage/"etc/calamares/oemconfig.tar.gz"
        with tarfile.open(archive, "w:gz") as tar:
            tar.add(self.src/"oem", arcname="lubuntu/oemconfig")
        self.apply("minimal.standard.live")
        with tarfile.open(archive) as tar:
            tar.extractall(self.src/"check", filter="data")
        oem = self.src/"check/lubuntu/oemconfig"
        for target in (self.stage, oem):
            conf = target/"etc/calamares/modules"
            locale = (conf/"locale.conf").read_text()
            self.assertIn('region: "Asia"', locale)
            self.assertIn('zone: "Tokyo"', locale)
            self.assertIn('localeGenPath: "/etc/locale.gen"', locale)
            self.assertNotIn("geoip:", locale)
            self.assertIn("useLocale1: true", (conf/"keyboard.conf").read_text())
            self.assertIn("  - keyboard\n  - jprevivelocale\n  - localecfg",
                          (conf.parent/"settings.conf").read_text())
            self.assertIn("modules-search: [ local, /etc/calamares/jp-revive-modules ]",
                          (conf.parent/"settings.conf").read_text())
            # The upstream OEM finish job removes /etc/calamares. Distribution
            # modules must disappear with it after the final user's setup.
            job = conf.parent/"jp-revive-modules/jprevivelocale"
            self.assertTrue((job/"module.desc").is_file() and (job/"main.py").is_file())
        regular = (self.stage/"etc/calamares/modules/packages.conf").read_text()
        self.assertIn("language-pack-$LOCALE", regular)
        self.assertNotIn("libreoffice-help", regular)
        self.assertEqual((oem/"etc/calamares/modules/packages.conf").read_bytes(),
                         (self.src/"oem/etc/calamares/modules/packages.conf").read_bytes())

    def test_only_pending_oem_handoff_waits_for_graphics(self):
        archive = self.stage / "etc/calamares/oemconfig.tar.gz"
        with tarfile.open(archive, "w:gz") as tar:
            tar.add(self.src / "oem", arcname="lubuntu/oemconfig")
        self.apply("minimal.standard.live")
        dropin = "etc/systemd/system/sddm.service.d/75-jp-revive-oem-graphics.conf"
        template = "etc/calamares/75-jp-revive-oem-graphics.conf"
        self.assertFalse((self.stage / dropin).exists())
        with tarfile.open(archive) as tar:
            def content(name):
                return tar.extractfile("lubuntu/oemconfig/" + name).read().decode()
            self.assertNotIn("lubuntu/oemconfig/" + dropin, tar.getnames())
            wait = content(template)
            self.assertIn("After=systemd-udev-trigger.service", wait)
            service = [line for line in wait.split("[Service]", 1)[1].splitlines()
                       if line and not line.startswith("#")]
            self.assertEqual(service, [
                "TimeoutStartSec=195s",
                "ExecStartPre=-/usr/bin/udevadm settle --timeout=150",
            ])
            prepare = content("usr/bin/calamares-finish-oem")
            gate = "etc/calamares/jp-revive-oem.py"
            generator = "etc/systemd/system-generators/jp-revive-oem-graphics"
            self.assertNotIn("sudo tee /etc/sddm.conf", prepare)
            self.assertLess(prepare.index("if kdialog"), prepare.index(f"python3 -I -B /{gate} || exit 1"))
            self.assertNotIn("sudo install", prepare)
            for path in (gate, generator):
                self.assertFalse((self.stage / path).exists())
                self.assertEqual(content(path), (ROOT/"config/iso/calamares"/Path(path).name).read_text())
            self.assertEqual(tar.getmember("lubuntu/oemconfig/" + generator).mode, 0o755)
            finish = content("usr/libexec/calamares-oemfinish.sh")
            self.assertIn(f"rm -f /{generator}", finish)
            self.assertIn("rm -rf /etc/calamares", finish)

    def test_grub_final_labels_precede_both_hashes(self):
        src = self.src/"media"
        out = self.src/"iso-output"
        (out/"boot/grub").mkdir(parents=True)
        for cfg in (src/"boot/grub").glob("*.cfg"):
            cfg.write_text(cfg.read_text().replace("JP Revive Linux","Lubuntu")
                           .replace(" locale=ja_JP.UTF-8","").replace(" keyboard-configuration/layoutcode=jp",""))
        subprocess.run([sys.executable,"-B",str(ROOT/"scripts/iso-metadata.py"),str(src),str(out)],check=True)
        for cfg in (out/"boot/grub").glob("*.cfg"):
            data=cfg.read_bytes()
            self.assertIn(b'Try or Install JP Revive"',data)
            self.assertIn(b'JP Revive OEM install',data)
            self.assertIn(b'menu_color_highlight=black/cyan',data)
            for algo in ("md5","sha256"):
                self.assertIn(hashlib.new(algo,data).hexdigest(),(out/(algo+"sum.txt")).read_text())

    def test_build_uses_layer_hook_and_branded_catalog(self):
        script = (ROOT/"scripts/build-iso.sh").read_text(encoding="utf-8")
        self.assertIn('iso-branding.py" "$layer" "$root"',script)
        self.assertNotIn('calamares-lubuntu_ja.qm',script)
