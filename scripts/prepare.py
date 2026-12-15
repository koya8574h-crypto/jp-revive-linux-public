"""日本語プロファイルの生成と、対象ゲストでのAPTシミュレーション。"""

import argparse
from pathlib import Path
import platform
import re
import shutil
import subprocess
import tomllib

CONFIG = Path(__file__).resolve().parents[1] / "config"
PACKAGE_LISTS = ("standard.list", "japanese.list")


def load_packages():
    packages = []
    seen = set()
    for name in PACKAGE_LISTS:
        path = CONFIG / "packages" / name
        for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            package = line.partition("#")[0].strip()
            if not package:
                continue
            if not re.fullmatch(r"[a-z0-9][a-z0-9+.-]+", package) or package.endswith(("-", "+")):
                raise ValueError(f"{path.name}:{line_number} パッケージ名が無効です: {package}")
            if package in seen:
                raise ValueError(f"{path.name}:{line_number} 重複しています: {package}")
            seen.add(package)
            packages.append(package)
    if not packages:
        raise ValueError("パッケージ一覧が空です")
    return packages


def load_config():
    with (CONFIG / "base.toml").open("rb") as stream:
        base = tomllib.load(stream)["base"]
    with (CONFIG / "lightweight.toml").open("rb") as stream:
        policy = tomllib.load(stream)

    if not re.fullmatch(r"[a-f0-9]{64}", base["sha256"]):
        raise ValueError("ベースISOのSHA-256が無効です")
    expected_iso = f"lubuntu-{base['release']}-desktop-{base['architecture']}.iso"
    if base["iso"] != expected_iso:
        raise ValueError("ベースISOの名前と設定が一致しません")
    package_policy = policy["packages"]
    if type(package_policy["install_recommends"]) is not bool:
        raise ValueError("install_recommends には真偽値を指定してください")
    if package_policy["remove"] != [] or policy["services"]["disable"] != []:
        raise ValueError("初期プロファイルではパッケージ削除・サービス停止を扱いません")
    return base, package_policy["install_recommends"]


def apt_install_command(packages, install_recommends):
    recommends = "true" if install_recommends else "false"
    return [
        "apt-get",
        "--no-remove",
        "-o", f"APT::Install-Recommends={recommends}",
        "install", *packages,
    ]


def stage_profile(output, packages, install_recommends, *, disable_picom=False):
    # 既存のファイルとディレクトリ（リンクを含む）には上書きしない。
    output.mkdir(parents=True, exist_ok=False)
    rootfs = output / "rootfs"
    shutil.copytree(CONFIG / "overlay", rootfs)
    if disable_picom:
        autostart = rootfs / "etc/skel/.config/autostart"
        autostart.mkdir(parents=True, exist_ok=True)
        shutil.copy2(CONFIG / "iso" / "picom-autostart-off.desktop", autostart / "picom.desktop")
    (output / "packages.list").write_text("\n".join(packages) + "\n", encoding="utf-8", newline="\n")
    command = apt_install_command(packages, install_recommends)
    (output / "apt-install.txt").write_text(" ".join(command) + "\n", encoding="utf-8", newline="\n")


def apt_plan(base, packages, install_recommends):
    if platform.system() != "Linux":
        raise ValueError("APTシミュレーションは対象のUbuntuゲストで実行してください")
    release = platform.freedesktop_os_release()
    if release.get("ID") != "ubuntu" or release.get("VERSION_CODENAME") != base["codename"]:
        raise ValueError(f"Ubuntu {base['codename']} のゲストが必要です")
    architecture = subprocess.check_output(["dpkg", "--print-architecture"], text=True).strip()
    if architecture != base["architecture"]:
        raise ValueError(f"{base['architecture']} のゲストが必要です")
    command = apt_install_command(packages, install_recommends)
    command.insert(1, "--simulate")
    subprocess.run(command, check=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    subcommands = parser.add_subparsers(dest="command", required=True)
    subcommands.add_parser("packages", help="対象パッケージを順に表示する")
    stage = subcommands.add_parser("stage", help="新規ディレクトリに設定素材を生成する")
    stage.add_argument("output", type=Path, help="まだ存在しない出力先")
    stage.add_argument("--disable-picom", action="store_true", help="新規ユーザーのPicom自動起動を無効にする")
    subcommands.add_parser("apt-plan", help="UbuntuゲストのAPTで導入をシミュレーションする")
    args = parser.parse_args()

    try:
        base, install_recommends = load_config()
        packages = load_packages()
        if args.command == "packages":
            print("\n".join(packages))
        elif args.command == "stage":
            stage_profile(args.output, packages, install_recommends, disable_picom=args.disable_picom)
            print(f"出力先 {args.output}")
        else:
            apt_plan(base, packages, install_recommends)
    except FileExistsError:
        parser.exit(1, "エラー: 出力先または親ディレクトリが既に存在し、生成できません\n")
    except (OSError, ValueError, KeyError, subprocess.CalledProcessError) as error:
        parser.exit(1, f"エラー: {error}\n")


if __name__ == "__main__":
    main()
