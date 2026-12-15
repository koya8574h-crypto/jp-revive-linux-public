"""Linux 2 GiB performance tool: safe output, measurement and fair comparisons."""

from argparse import Namespace
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import benchmark_2gb as bench


PROFILE = {
    "memory_mib": 2048, "vcpus": 2, "firmware": "UEFI",
    "hypervisor": "VirtualBox 7.2.16", "host_acceleration": "NEM Hyper-V",
    "hpet": "on", "graphics": "VMSVGA 64MiB 3D off",
    "storage": "SATA VDI internal SSD", "resolution": "1280x960",
    "network": "offline", "swap": "512MiB swapfile",
    "browser": "Firefox Snap 154.0 rev8763",
}


def record(edition, scenario, trial, used=900, profile=None, oom=(0, 0), boot_id=None):
    profile = dict(PROFILE if profile is None else profile)
    return {
        "schema": 1, "edition": edition, "scenario": scenario, "trial": trial,
        "profile": profile, "iso_sha256": ("a" if edition == "official" else "b") * 64,
        "boot_id": boot_id or f"0000000{0 if edition == 'official' else 1}-0000-4000-8000-{trial:012d}",
        "kernel_cmdline": "quiet splash", "samples": [
            {
                "mem_used_est_mib": used + delta,
                "mem_available_mib": 1943 - used - delta,
                "swap_used_mib": 8 + delta,
                "schedule_lag_ms": 2 + delta,
                "process_start_ms": 10 + delta,
                "oom_kill_since_boot": oom[0] if idx < 2 else oom[1],
            }
            for idx, delta in enumerate((-1, 0, 1))
        ],
    }


class BenchmarkTest(unittest.TestCase):
    def test_profile_requires_2gb_2cpu_and_real_metadata(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "profile.json"
            p.write_text(json.dumps(PROFILE))
            self.assertEqual(bench.read_profile(p), PROFILE)
            bad = dict(PROFILE, hpet="other")
            p.write_text(json.dumps(bad))
            with self.assertRaises(ValueError):
                bench.read_profile(p)
            bad = dict(PROFILE, memory_mib=4096)
            p.write_text(json.dumps(bad))
            with self.assertRaises(ValueError):
                bench.read_profile(p)
            bad = dict(PROFILE, graphics="REPLACE ME")
            p.write_text(json.dumps(bad))
            with self.assertRaises(ValueError):
                bench.read_profile(p)

    def test_parse_meminfo_uses_memavailable_not_memfree(self):
        mem = bench.parse_meminfo(
            "MemTotal: 1990400 kB\nMemFree: 10000 kB\nMemAvailable: 1200000 kB\n"
            "SwapTotal: 524288 kB\nSwapFree: 500000 kB\n")
        self.assertAlmostEqual(mem["mem_used_est_mib"], 771.88, places=2)
        self.assertAlmostEqual(mem["swap_used_mib"], 23.72, places=2)
        with self.assertRaises(ValueError):
            bench.parse_meminfo("MemTotal: 1000 kB\nMemAvailable: 1500 kB\nSwapTotal: 0 kB\nSwapFree: 0 kB\n")

    def test_proc_psi_and_oom_are_optional(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d)
            (p / "meminfo").write_text("MemTotal: 1990400 kB\nMemAvailable: 1200000 kB\nSwapTotal: 524288 kB\nSwapFree: 500000 kB\n")
            data = bench.sample_proc(p)
            self.assertIsNone(data["memory_psi"])
            self.assertIsNone(data["oom_kill_since_boot"])
            (p / "pressure").mkdir()
            (p / "pressure" / "memory").write_text("some avg10=0.15 avg60=0.25 avg300=0.32 total=12345\nfull avg10=0.00 avg60=0.02 avg300=0.03 total=678\n")
            (p / "vmstat").write_text("nr_free_pages 100\noom_kill 2\n")
            data = bench.sample_proc(p)
            self.assertEqual(data["oom_kill_since_boot"], 2)
            self.assertEqual(data["memory_psi"]["psi_some_total_us"], 12345)
            self.assertAlmostEqual(data["memory_psi"]["psi_full_avg10"], 0.0)

    def test_capture_writes_non_overwriting_json(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d)
            profile = p / "profile.json"
            profile.write_text(json.dumps(PROFILE))
            args = Namespace(profile=profile, edition="revive", scenario="idle", trial=1,
                             image_sha256="b" * 64, output=p / "run.json",
                             warmup=0, samples=3, interval=0)
            fake = {"mem_total_mib": 1943, "mem_used_est_mib": 800, "mem_available_mib": 1143,
                    "swap_total_mib": 512, "swap_used_mib": 0, "memory_psi": None,
                    "oom_kill_since_boot": 0}
            with patch.object(bench, "sample_proc", return_value=fake), \
                 patch.object(bench, "process_start_latency", return_value=2.5):
                bench.capture(args)
                data = json.loads(args.output.read_text())
                self.assertEqual(data["schema"], 1)
                self.assertEqual(data["scenario"], "idle")
                self.assertEqual(len(data["samples"]), 3)
                self.assertEqual(data["samples"][0]["process_start_ms"], 2.5)
                with self.assertRaises(FileExistsError):
                    bench.capture(args)

    def test_summary_is_incomplete_without_independent_reboots(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d)
            p.joinpath("one.json").write_text(json.dumps(record("official", "idle", 1)))
            p.joinpath("two.json").write_text(json.dumps(record("revive", "idle", 1, used=800)))
            rows, reasons, profile = bench.analyze_files(p)
            report = bench.build_markdown(rows, reasons, profile)
            self.assertIn("比較判定：**未成立", report)
            self.assertIn("差分や改善率を表示しません", report)
            self.assertNotIn("-100.00 MiB", report)

    def test_summary_detects_repeated_boot_ids(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d)
            for edition in bench.EDITIONS:
                for scenario in bench.SCENARIOS:
                    for trial in range(1, 4):
                        r = record(edition, scenario, trial, boot_id=f"same-boot-{edition}")
                        p.joinpath(f"{edition}-{scenario}-{trial}.json").write_text(json.dumps(r))
            _, reasons, _ = bench.analyze_files(p)
            self.assertTrue(any("独立したゲスト起動" in reason for reason in reasons))

    def test_summary_detects_profile_mismatch_and_oom(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d)
            p.joinpath("1.json").write_text(json.dumps(record("official", "idle", 1)))
            changed = dict(PROFILE, hpet="off")
            p.joinpath("2.json").write_text(json.dumps(record("revive", "idle", 1, used=800, profile=changed, oom=(0, 2))))
            _, reasons, _ = bench.analyze_files(p)
            self.assertTrue(any("条件が異なります" in reason for reason in reasons))
            self.assertTrue(any("OOM kill増加" in reason for reason in reasons))

    def test_summary_with_3_boots_and_3_scenarios(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d)
            for edition in bench.EDITIONS:
                for scenario in bench.SCENARIOS:
                    for trial in range(1, 4):
                        used = (900 if edition == "official" else 800) + trial
                        row = record(edition, scenario, trial, used=used)
                        p.joinpath(f"{edition}-{scenario}-{trial}.json").write_text(json.dumps(row))
            rows, reasons, profile = bench.analyze_files(p)
            self.assertEqual(reasons, [])
            report = bench.build_markdown(rows, reasons, profile)
            self.assertIn("比較判定：**条件を満たした比較", report)
            self.assertEqual(report.count("-100.00 MiB"), 3)
            self.assertEqual(len(bench.build_csv(rows).splitlines()), 19)

    def test_report_refuses_overwrite(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d)
            dest = p / "existing.md"
            dest.write_text("do not change")
            with self.assertRaises(FileExistsError):
                bench.report(Namespace(input=p, output=dest, csv=p / "result.csv"))
            self.assertEqual(dest.read_text(), "do not change")

    def test_fixture_files_are_offline_and_never_overwritten(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "fixtures"
            bench.fixtures(Namespace(directory=path))
            self.assertEqual(len(list(path.glob("tab*.html"))), 3)
            self.assertIn("<meta charset='utf-8'>", (path / "tab1.html").read_text())
            with self.assertRaises(FileExistsError):
                bench.fixtures(Namespace(directory=path))

    def test_boolean_trial_is_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            row = record("official", "idle", 1)
            row["trial"] = True
            Path(d, "one.json").write_text(json.dumps(row))
            with self.assertRaises(ValueError):
                bench.analyze_files(d)

    def test_duplicate_trial_is_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d)
            row = json.dumps(record("official", "idle", 1))
            (p / "1.json").write_text(row)
            (p / "2.json").write_text(row)
            with self.assertRaises(ValueError):
                bench.analyze_files(p)


if __name__ == "__main__":
    unittest.main()
