#!/usr/bin/env python3
"""JP Revive Linux: 2 GiB baseline/candidate benchmark using Linux /proc.

Read-only measurement of the guest. Only user-nominated output files are written.
No browser launch, system configuration change or package installation is performed.
"""

import argparse
import csv
from datetime import datetime, timezone
import io
import json
from pathlib import Path
import re
import statistics
import subprocess
import sys
import time
import uuid

SCENARIOS = ("idle", "firefox-1tab", "firefox-3tabs")
EDITIONS = ("official", "revive")
PROFILE_KEYS = (
    "memory_mib", "vcpus", "firmware", "hypervisor", "host_acceleration",
    "hpet", "graphics", "storage", "resolution", "network", "swap", "browser",
)
SCHEMA = 1


def utc_now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def read_profile(path):
    profile = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(profile, dict) or set(profile) != set(PROFILE_KEYS):
        raise ValueError("profileの必須キーが不足、または想定外のキーがあります: " + ", ".join(PROFILE_KEYS))
    if type(profile["memory_mib"]) is not int or profile["memory_mib"] != 2048:
        raise ValueError("この測定ではmemory_mib=2048が必須です")
    if type(profile["vcpus"]) is not int or profile["vcpus"] != 2:
        raise ValueError("この測定ではvcpus=2が必須です")
    if profile["firmware"] not in ("UEFI", "BIOS") or profile["hpet"] not in ("on", "off"):
        raise ValueError("firmwareはUEFI/BIOS、hpetはon/offで指定してください")
    for key in PROFILE_KEYS[2:]:
        if not isinstance(profile[key], str) or not profile[key].strip():
            raise ValueError(f"profile {key} が未設定です")
        if profile[key].lower().startswith(("todo", "replace", "set_me")):
            raise ValueError(f"profile {key} を実測環境の値に変更してください")
    return profile


def parse_meminfo(content):
    fields = {key: int(value) for key, value in re.findall(r"^([A-Za-z_()]+):\s+(\d+)\s+kB$", content, re.M)}
    for key in ("MemTotal", "MemAvailable", "SwapTotal", "SwapFree"):
        if key not in fields:
            raise ValueError(f"/proc/meminfo に {key} がありません")
    if not (0 <= fields["MemAvailable"] <= fields["MemTotal"]):
        raise ValueError("MemAvailableが範囲外です")
    if not (0 <= fields["SwapFree"] <= fields["SwapTotal"]):
        raise ValueError("SwapFreeが範囲外です")
    return {
        "mem_total_mib": round(fields["MemTotal"] / 1024, 2),
        "mem_available_mib": round(fields["MemAvailable"] / 1024, 2),
        "mem_used_est_mib": round((fields["MemTotal"] - fields["MemAvailable"]) / 1024, 2),
        "swap_total_mib": round(fields["SwapTotal"] / 1024, 2),
        "swap_used_mib": round((fields["SwapTotal"] - fields["SwapFree"]) / 1024, 2),
    }


def parse_memory_pressure(content):
    result = {}
    for line in content.splitlines():
        match = re.match(r"^(some|full)\s+avg10=([\d.]+)\s+avg60=([\d.]+)\s+avg300=([\d.]+)\s+total=(\d+)", line)
        if match:
            result[f"psi_{match[1]}_avg10"] = float(match[2])
            result[f"psi_{match[1]}_total_us"] = int(match[5])
    return result


def parse_oom_kill(content):
    match = re.search(r"^oom_kill\s+(\d+)$", content, re.M)
    return int(match[1]) if match else None


def read_optional(path):
    try:
        return path.read_text(encoding="utf-8")
    except (OSError, UnicodeError):
        return None


def sample_proc(proc=Path("/proc")):
    mem = parse_meminfo((proc / "meminfo").read_text(encoding="ascii"))
    psi = read_optional(proc / "pressure" / "memory")
    vmstat = read_optional(proc / "vmstat")
    mem.update({
        "memory_psi": parse_memory_pressure(psi) if psi is not None else None,
        "oom_kill_since_boot": parse_oom_kill(vmstat) if vmstat is not None else None,
    })
    return mem


def process_start_latency():
    """Scheduler/process launch proxy, NOT a desktop UI latency test."""
    start = time.perf_counter()
    try:
        result = subprocess.run(("/usr/bin/true",), timeout=5, stdout=subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL, check=False)
        return round((time.perf_counter() - start) * 1000, 2) if result.returncode == 0 else None
    except (OSError, subprocess.TimeoutExpired):
        return None


def capture(args):
    if not sys.platform.startswith("linux"):
        raise RuntimeError("計測はLinuxゲスト内でのみ実行してください")
    profile = read_profile(args.profile)
    if not re.fullmatch(r"[0-9a-fA-F]{64}", args.image_sha256):
        raise ValueError("ISOのSHA-256は64桁の16進数で指定してください")
    if args.scenario != "idle" and "firefox" not in profile["browser"].lower():
        raise ValueError("FirefoxシナリオにはFirefox版をprofile.browserに記録してください")
    if not (0 <= args.warmup <= 3600 and 1 <= args.samples <= 100 and 0 <= args.interval <= 300):
        raise ValueError("warmup/samples/intervalの指定が範囲外です")
    output = Path(args.output)
    if output.exists() or output.is_symlink():
        raise FileExistsError(f"既存ファイルを上書きしません: {output}")
    proc = Path("/proc")
    boot_id = (proc / "sys/kernel/random/boot_id").read_text(encoding="ascii").strip()
    if not boot_id or not uuid.UUID(boot_id):
        raise ValueError("Linuxゲストのboot_idを取得できません")
    cmdline = (proc / "cmdline").read_bytes().replace(b"\x00", b" ").decode("utf-8", "replace").strip()
    os_release = read_optional(Path("/etc/os-release"))
    if args.warmup:
        time.sleep(args.warmup)
    observed = []
    start = time.monotonic()
    for i in range(args.samples):
        deadline = start + i * args.interval
        time.sleep(max(0, deadline - time.monotonic()))
        woke = time.monotonic()
        measure = sample_proc(proc)
        if measure["mem_total_mib"] > profile["memory_mib"] * 1.1 or measure["mem_total_mib"] < profile["memory_mib"] * 0.8:
            raise ValueError("実際のゲストRAMとprofile.memory_mibが一致しません")
        observed.append({
            "at_utc": utc_now(),
            "elapsed_s": round(woke - start, 3),
            "schedule_lag_ms": round(max(0, woke - deadline) * 1000, 2),
            "process_start_ms": process_start_latency(),
            **measure,
        })
    document = {
        "schema": SCHEMA,
        "edition": args.edition,
        "scenario": args.scenario,
        "trial": args.trial,
        "iso_sha256": args.image_sha256.lower(),
        "profile": profile,
        "boot_id": boot_id,
        "kernel_cmdline": cmdline,
        "os_release": os_release,
        "warmup_seconds": args.warmup,
        "interval_seconds": args.interval,
        "samples": observed,
        "generated_utc": utc_now(),
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("x", encoding="utf-8") as out:
        json.dump(document, out, ensure_ascii=False, indent=2)
        out.write("\n")
    print(f"記録: {output} / {args.edition} {args.scenario} trial={args.trial}")


def median(values):
    return round(statistics.median(values), 2) if values else None


def summarize_one(record):
    points = record["samples"]
    start, end = points[0].get("oom_kill_since_boot"), points[-1].get("oom_kill_since_boot")
    return {
        "edition": record["edition"],
        "scenario": record["scenario"],
        "trial": record["trial"],
        "boot_id": record["boot_id"],
        "mem_used_mib": median([p["mem_used_est_mib"] for p in points]),
        "mem_available_mib": median([p["mem_available_mib"] for p in points]),
        "swap_used_mib": median([p["swap_used_mib"] for p in points]),
        "process_start_ms": median([p["process_start_ms"] for p in points if p["process_start_ms"] is not None]),
        "max_schedule_lag_ms": round(max(p["schedule_lag_ms"] for p in points), 2),
        "oom_kills_in_window": max(0, end - start) if start is not None and end is not None else None,
    }


def analyze_files(directory):
    paths = sorted(Path(directory).glob("*.json"))
    if not paths:
        raise ValueError("入力ディレクトリに測定JSONがありません")
    records, reasons, keys, originals = [], [], set(), {}
    profile_reference = None
    for path in paths:
        data = json.loads(path.read_text(encoding="utf-8"))
        if data.get("schema") != SCHEMA or data.get("edition") not in EDITIONS or data.get("scenario") not in SCENARIOS or type(data.get("trial")) is not int or data["trial"] not in (1, 2, 3):
            raise ValueError(f"不正な測定形式: {path}")
        if not isinstance(data.get("samples"), list) or not data["samples"]:
            raise ValueError(f"サンプルがありません: {path}")
        if "boot_id" not in data or "profile" not in data or "iso_sha256" not in data:
            raise ValueError(f"測定識別情報が不足: {path}")
        entry_key = (data["edition"], data["scenario"], data["trial"])
        if entry_key in keys:
            raise ValueError(f"同一版・条件・試行が重複: {entry_key}")
        keys.add(entry_key)
        try:
            s = summarize_one(data)
        except (KeyError, TypeError, IndexError, statistics.StatisticsError) as e:
            raise ValueError(f"測定フィールドが不正: {path}: {e}") from e
        records.append(s)
        if len(data["samples"]) < 3:
            reasons.append(f"{path.name}: 1試行3サンプル未満")
        if s["oom_kills_in_window"] is None:
            reasons.append(f"{path.name}: OOMカウンタを取得できません")
        elif s["oom_kills_in_window"] > 0:
            reasons.append(f"{path.name}: OOM kill増加 {s['oom_kills_in_window']} 件")
        if s["process_start_ms"] is None:
            reasons.append(f"{path.name}: プロセス起動時間が取得できません")
        profile = data["profile"]
        if profile_reference is None:
            profile_reference = profile
        elif profile != profile_reference:
            reasons.append(f"{path.name}: VM・ブラウザの測定条件が異なります")
        originals.setdefault(data["edition"], {"iso": set(), "boots": {}, "cmdlines": set()})
        originals[data["edition"]]["iso"].add(data["iso_sha256"])
        originals[data["edition"]]["boots"].setdefault(data["trial"], set()).add(data["boot_id"])
        originals[data["edition"]]["cmdlines"].add(data.get("kernel_cmdline", ""))
    for edition in EDITIONS:
        for scenario in SCENARIOS:
            missing = sorted(set((1, 2, 3)) - {r["trial"] for r in records if r["edition"] == edition and r["scenario"] == scenario})
            if missing:
                reasons.append(f"{edition}/{scenario}: 試行 {missing} が不足")
        if edition in originals:
            info = originals[edition]
            if len(info["iso"]) != 1:
                reasons.append(f"{edition}: ISOハッシュが試行ごとに不一致")
            if any(len(ids) != 1 for ids in info["boots"].values()):
                reasons.append(f"{edition}: 同一試行内でboot_idが異なります")
            if len({next(iter(ids)) for ids in info["boots"].values() if len(ids) == 1}) != 3:
                reasons.append(f"{edition}: 3回の独立したゲスト起動を確認できません")
            if len(info["cmdlines"]) != 1:
                reasons.append(f"{edition}: カーネル起動引数が試行ごとに異なります")
    if len(originals) == 2 and originals["official"]["cmdlines"] != originals["revive"]["cmdlines"]:
        reasons.append("公式版と独自版でカーネル起動引数が異なります。差分を確認してください")
    return records, sorted(set(reasons)), profile_reference


def build_markdown(records, reasons, profile):
    grouped = {(edition, scenario): [r for r in records if r["edition"] == edition and r["scenario"] == scenario]
               for edition in EDITIONS for scenario in SCENARIOS}
    complete = not reasons
    lines = ["# JP Revive Linux 2GB ベンチマーク", "", f"比較判定：**{'条件を満たした比較' if complete else '未成立（不足・相違あり）'}**", "",
             "各数値は、各起動の3サンプルの中央値を取り、その起動3回分の中央値です。使用メモリは `MemTotal - MemAvailable` の推定値です。", "",
             "| 版 | 状態 | 試行数 | 使用メモリ MiB | 空き見積 MiB | スワップ MiB | 起動プロセス応答 ms | 最大計測遅延 ms |",
             "| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |"]
    def fmt(value):
        return f"{value:.2f}" if value is not None else "未測定"
    for edition in EDITIONS:
        for scenario in SCENARIOS:
            rs = grouped[(edition, scenario)]
            ag = lambda field: median([r[field] for r in rs if r[field] is not None])
            lines.append(f"| {edition} | {scenario} | {len(rs)}/3 | {fmt(ag('mem_used_mib'))} | {fmt(ag('mem_available_mib'))} | {fmt(ag('swap_used_mib'))} | {fmt(ag('process_start_ms'))} | {fmt(ag('max_schedule_lag_ms'))} |")
    lines.extend(["", "## 公式版との使用メモリ差（独自版 − 公式版）", ""])
    if complete:
        for scenario in SCENARIOS:
            b = median([r["mem_used_mib"] for r in grouped[("official", scenario)]])
            v = median([r["mem_used_mib"] for r in grouped[("revive", scenario)]])
            lines.append(f"- {scenario}: {v-b:+.2f} MiB")
    else:
        lines.append("条件が揃うまでは差分や改善率を表示しません。")
    lines.extend(["", "## 比較上の注意", ""])
    if reasons:
        lines.extend(f"- {r}" for r in reasons)
    else:
        lines.append("- 測定条件と独立起動回数の機械的チェックは通過しました。応答性・実サイト・実機での快適さは別途評価が必要です。")
    if profile:
        lines.extend(["", "## 測定プロファイル", "", "```json", json.dumps(profile, ensure_ascii=False, indent=2), "```"])
    lines.extend(["", "注：`/usr/bin/true` の起動時間は簡易的なスケジューリング指標で、GUI操作の遅延ではありません。起動停止・RCU・Snap更新・Firefoxの実サイト表示の合否も、この測定だけでは判断できません。", ""])
    return "\n".join(lines)


def build_csv(records):
    out = io.StringIO()
    fields = ("edition", "scenario", "trial", "boot_id", "mem_used_mib", "mem_available_mib", "swap_used_mib", "process_start_ms", "max_schedule_lag_ms", "oom_kills_in_window")
    writer = csv.DictWriter(out, fieldnames=fields)
    writer.writeheader()
    writer.writerows(sorted(records, key=lambda r: (r["edition"], r["scenario"], r["trial"])))
    return out.getvalue()


def report(args):
    if args.output.resolve() == args.csv.resolve():
        raise ValueError("MarkdownとCSVの出力先を分けてください")
    for p in (args.output, args.csv):
        if p.exists() or p.is_symlink():
            raise FileExistsError(f"既存ファイルを上書きしません: {p}")
    records, reasons, profile = analyze_files(args.input)
    md = build_markdown(records, reasons, profile)
    csv_text = build_csv(records)
    for path, content in ((args.output, md), (args.csv, csv_text)):
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("x", encoding="utf-8", newline="") as f:
            f.write(content)
    print(f"出力: {args.output} / {args.csv}　比較 {'未成立' if reasons else '条件成立'}")


def fixtures(args):
    dest = Path(args.directory)
    if dest.exists() or dest.is_symlink():
        raise FileExistsError(f"既存の出力ディレクトリには書き込みません: {dest}")
    dest.mkdir(parents=True)
    for n in range(1, 4):
        words = "軽量Linuxの日本語入力とメモリを同じ条件で測定する。" * 500
        html = f"<!doctype html>\n<html lang='ja'><meta charset='utf-8'><title>Local tab {n}</title><body><h1>Local tab {n}</h1><p>{words}</p></body></html>\n"
        (dest / f"tab{n}.html").write_text(html, encoding="utf-8")
    print(f"固定オフラインテストページ3件: {dest}")


def parser():
    p = argparse.ArgumentParser(description=__doc__)
    subs = p.add_subparsers(dest="command", required=True)
    cap = subs.add_parser("capture", help="ゲスト1起動・1シナリオのサンプルを記録")
    cap.add_argument("--profile", type=Path, required=True)
    cap.add_argument("--edition", choices=EDITIONS, required=True)
    cap.add_argument("--scenario", choices=SCENARIOS, required=True)
    cap.add_argument("--trial", type=int, choices=(1, 2, 3), required=True)
    cap.add_argument("--image-sha256", required=True)
    cap.add_argument("--output", type=Path, required=True)
    cap.add_argument("--warmup", type=float, default=60, help="コマンド起動後の待機秒数（既定60）")
    cap.add_argument("--samples", type=int, default=3)
    cap.add_argument("--interval", type=float, default=5)
    cap.set_defaults(run=capture)
    rep = subs.add_parser("report", help="3起動×3場面×2版を集計")
    rep.add_argument("--input", type=Path, required=True)
    rep.add_argument("--output", type=Path, required=True)
    rep.add_argument("--csv", type=Path, required=True)
    rep.set_defaults(run=report)
    fix = subs.add_parser("fixtures", help="オフラインテスト用HTML3件を作成")
    fix.add_argument("--directory", type=Path, required=True)
    fix.set_defaults(run=fixtures)
    return p


def main(argv=None):
    args = parser().parse_args(argv)
    try:
        args.run(args)
    except (OSError, ValueError, RuntimeError, json.JSONDecodeError) as exc:
        print(f"エラー: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
