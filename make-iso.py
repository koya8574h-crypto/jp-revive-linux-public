#!/usr/bin/env python3
"""JP Revive v0.1.0 Beta. Download and verify official media, then build locally."""
import argparse
import hashlib
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import tempfile
import tomllib
import urllib.request

HERE = Path(__file__).resolve().parent
BASE = tomllib.loads((HERE / "config/base.toml").read_text(encoding="utf-8"))["base"]
KEY = "843938DF228D22F7B3742BC0D94AA3F0EFE21092"
STAMP = "20261116T120000Z"
SIZE = 3927552000
KEY_URL = "https://keyserver.ubuntu.com/pks/lookup?op=get&search=0x" + KEY


def get(url, path, limit):
    if path.is_symlink() or path.exists():
        raise ValueError(f"既存ファイルには書き込めません: {path}")
    print("取得中", path.name, flush=True)
    with urllib.request.urlopen(url, timeout=90) as response, path.open("xb") as dest:
        if not response.geturl().startswith("https://"):
            raise ValueError("HTTPSが必要です")
        total = 0
        while chunk := response.read(1024 * 1024):
            total += len(chunk)
            if total > limit:
                raise ValueError("期待したサイズを超えました")
            dest.write(chunk)
            if total % (256 * 1024**2) == 0:
                print(total // 1024**2, "MiB", flush=True)


def verify(folder):
    sums = folder / "SHA256SUMS"
    iso = folder / BASE["iso"]
    for f in (sums, iso, folder / "SHA256SUMS.gpg", folder / "ubuntu.gpg"):
        if f.is_symlink() or not f.is_file():
            raise ValueError(f"入力を確認してください: {f}")
    result = subprocess.run(["gpgv", "--keyring", "./ubuntu.gpg",
                             "--status-fd", "1", "SHA256SUMS.gpg", "SHA256SUMS"], cwd=folder,
                            check=True, stdout=subprocess.PIPE, encoding="ascii", errors="replace")
    valid = [line.split()[2] for line in result.stdout.splitlines()
             if line.startswith("[GNUPG:] VALIDSIG ")]
    if KEY not in valid:
        raise ValueError("署名鍵の指紋が一致しません")
    pairs = [line.split() for line in sums.read_text(encoding="utf-8").splitlines()]
    if [x[0] for x in pairs if len(x) == 2 and x[1].lstrip("*") == iso.name] != [BASE["sha256"]]:
        raise ValueError("署名付き一覧が想定と異なります")
    if iso.stat().st_size != SIZE:
        raise ValueError("ISOのバイト数が違います")
    with iso.open("rb") as source:
        if hashlib.file_digest(source, "sha256").hexdigest() != BASE["sha256"]:
            raise ValueError("ISOのSHA-256が一致しません")
    print("公式ISOの署名・SHA-256を確認しました", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, help="手元にある公式ISOと署名など4ファイルのディレクトリ")
    parser.add_argument("--verify-only", action="store_true", help="入力を検証して終了")
    parser.add_argument("--output", type=Path, help="ISO出力先（新しいディレクトリ）")
    args = parser.parse_args()
    if not args.verify_only:
        if sys.platform != "linux" or platform.machine() != "x86_64" or os.geteuid() == 0:
            parser.error("amd64 Ubuntuのビルド専用環境で一般ユーザーとして実行してください")
        required = ("sudo", "unshare", "xorriso", "unsquashfs", "mksquashfs", "gpgv", "bash")
        missing = [x for x in required if not shutil.which(x)]
        if missing or not Path("/usr/lib/qt6/bin/lrelease").is_file():
            parser.error("依存ツールを確認してください。INSTALL.md 参照 " + " ".join(missing))
        if not args.output:
            parser.error("--output が必要です")
        output = args.output.absolute()
        if output.exists() or output.is_symlink() or not output.parent.is_dir():
            parser.error("存在する親ディレクトリの下に新しい出力先を指定してください")
        if shutil.disk_usage(output.parent).free < 32 * 1024**3:
            parser.error("出力先に32 GiB以上の空き容量が必要です")
    if args.input:
        folder = args.input.resolve(strict=True)
    else:
        folder = Path(tempfile.mkdtemp(prefix="jp-revive-input-", dir=Path.cwd()))
        print("入力の保管先", folder, flush=True)
        for name in ("SHA256SUMS", "SHA256SUMS.gpg"):
            get(BASE["release_url"] + name, folder / name, 2**20)
        get(KEY_URL, folder / "key.asc", 2**20)
        subprocess.run(["gpg", "--no-options", "--batch", "--homedir", str(folder),
                        "--dearmor", "--output", str(folder / "ubuntu.gpg"),
                        str(folder / "key.asc")], check=True)
        get(BASE["release_url"] + BASE["iso"], folder / BASE["iso"], SIZE)
    verify(folder)
    if args.verify_only:
        return
    command = ["sudo", "env", "JP_REVIVE_DISABLE_PICOM=0", "unshare", "--mount",
               "--propagation", "private", "bash", str(HERE / "scripts/build-iso.sh"),
               str(folder / BASE["iso"]), str(folder / "SHA256SUMS"),
               str(folder / "ubuntu.gpg"), STAMP, str(output)]
    print("ビルド開始。入力の検証をビルド側でも繰り返します。", flush=True)
    subprocess.run(command, check=True, cwd=HERE)
    subprocess.run(["sha256sum", "-c", "SHA256SUMS"], cwd=output, check=True)
    print("完了", output)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        sys.exit(f"処理を中止しました: {error}")
