"""Exercise the OEM handoff without an installed Snap system or a real reboot."""
import importlib.util
from pathlib import Path
import os
import subprocess
import tempfile
import unittest
from unittest.mock import patch

ASSETS = Path(__file__).resolve().parents[1] / "config/iso/calamares"
GATE = ASSETS / "jp-revive-oem.py"
GENERATOR = ASSETS / "jp-revive-oem-graphics"
WORKER = "[Autologin]\nSession=Lubuntu\nUser=oem\n"
WIZARD = WORKER.replace("Lubuntu", "lubuntu-oem-environment")
PAIRS = ("content firefox:gpu-2404 mesa-2404:gpu-2404 -\n"
         "content firefox:gnome-46-2404 gnome-46-2404:gnome-46-2404 -\n")
PROFILES = "snap.firefox.firefox (enforce)\nsnap-update-ns.firefox (enforce)\n"


class HandoffTest(unittest.TestCase):
    def setUp(self):
        self.assertTrue(GATE.is_file(), "Finish must gate the session change")
        spec = importlib.util.spec_from_file_location("handoff", GATE)
        self.gate = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.gate)
        if os.name != "posix":
            self.gate.lock = lambda _: None
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.conf = self.root / "etc/sddm.conf"
        self.conf.parent.mkdir()
        self.conf.write_text(WORKER)
        self.now = 0
        self.responses = iter([True])
        self.calls = []

    def attempt(self, answer=True):
        def probe():
            self.calls.append(self.now)
            self.now += 1
            return next(self.responses)

        def interrupted(seconds):
            self.now += seconds
            return False

        return self.gate.prepare(self.root, probe, interrupted, lambda: answer,
                                 clock=lambda: self.now)

    def test_ready_immediately_and_repeat_is_idempotent(self):
        self.assertTrue(self.attempt())
        self.assertEqual(self.conf.read_text(), WIZARD)
        self.assertTrue(self.attempt())
        self.assertEqual(self.calls, [0])

    def test_recover_after_failed_probes(self):
        self.responses = iter([False, False, True])
        self.assertTrue(self.attempt())
        self.assertEqual(len(self.calls), 3)
        self.assertEqual(self.conf.read_text(), WIZARD)

    def test_timeout_and_late_success_do_not_commit(self):
        for result in (False, True):
            with self.subTest(result=result), patch.object(self.gate, "LIMIT", 1):
                self.responses = iter([result])
                self.assertFalse(self.attempt())
                self.assertEqual(self.conf.read_text(), WORKER)

    def test_cancel_during_wait_or_at_ready_then_retry(self):
        self.assertFalse(self.gate.prepare(self.root, lambda: False, lambda _: True, self.fail))
        self.assertFalse(self.attempt(False))
        self.assertEqual(self.conf.read_text(), WORKER)
        self.responses = iter([True])
        self.assertTrue(self.attempt())

    def test_interrupted_replace_leaves_worker_and_no_staged_file(self):
        with patch.object(os, "replace", side_effect=OSError), self.assertRaises(OSError):
            self.attempt()
        self.assertEqual(self.conf.read_text(), WORKER)
        self.assertEqual(list(self.conf.parent.iterdir()), [self.conf])

    def test_changed_configuration_is_preserved(self):
        def changed():
            self.conf.write_text("custom")
            return True
        self.assertFalse(self.gate.prepare(self.root, changed, self.fail, lambda: True))
        self.assertEqual(self.conf.read_text(), "custom")

    @unittest.skipUnless(os.name == "posix", "Linux flock")
    def test_concurrent_prepare_cannot_probe_or_commit(self):
        def concurrent():
            self.assertFalse(self.gate.prepare(self.root, self.fail, self.fail, self.fail))
            return False
        self.assertFalse(self.gate.prepare(self.root, concurrent, lambda _: True, self.fail))
        self.assertEqual(self.conf.read_text(), WORKER)

    def test_probe_requires_seed_connections_and_enforcing_profiles(self):
        for rel in ("snap/snapd/current", "snap/bin", "sys/kernel/security/apparmor"):
            (self.root / rel).mkdir(parents=True)
        profiles = self.root / "sys/kernel/security/apparmor/profiles"
        profiles.write_text(PROFILES)
        firefox = self.root / "snap/bin/firefox"
        firefox.touch(mode=0o755)
        with patch.object(subprocess, "check_output") as run:
            for error in (subprocess.TimeoutExpired("snap", 10), subprocess.CalledProcessError(1, "snap")):
                run.side_effect = error
                self.assertFalse(self.gate.ready(self.root))
            run.side_effect = ["", PAIRS]
            self.assertTrue(self.gate.ready(self.root))
            self.assertEqual(run.call_args_list[-2].args[0][1:], ["wait", "system", "seed.loaded"])
            self.assertEqual(run.call_args.args[0][1:], ["connections", "firefox"])
            for bad in ("mesa-2404", "gnome-46-2404"):
                run.side_effect = ["", PAIRS.replace(bad, "-")]
                self.assertFalse(self.gate.ready(self.root))
            profiles.write_text(PROFILES.replace("enforce", "complain"))
            run.return_value = PAIRS
            run.side_effect = None
            self.assertFalse(self.gate.ready(self.root))
            profiles.write_text(PROFILES)
            firefox.unlink()
            self.assertFalse(self.gate.ready(self.root))
            firefox.touch(mode=0o755)
            (self.root / "snap/snapd/current").rmdir()
            self.assertFalse(self.gate.ready(self.root))

    @unittest.skipUnless(os.name == "posix", "Linux boot generator")
    def test_boot_generator_only_activates_for_pending_wizard(self):
        template = ASSETS / "75-jp-revive-oem-graphics.conf"
        script = GENERATOR.read_text().replace("/etc/", str(self.root) + "/etc/")
        (self.root / "etc/calamares").mkdir()
        (self.root / "etc/calamares" / template.name).write_bytes(template.read_bytes())
        for i, config in enumerate([WORKER, WIZARD, None]):
            target = self.root / str(i)
            if config is None:
                self.conf.unlink()
            else:
                self.conf.write_text(config)
            subprocess.run(["sh", "-c", script, "generator", str(target)], check=True)
            dropin = target / "sddm.service.d" / template.name
            self.assertEqual(dropin.exists(), i == 1)
            if i == 1:
                self.assertEqual(dropin.read_bytes(), template.read_bytes())
