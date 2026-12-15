"""実在する公式メニュー、チェックサムの対応項目を更新する。"""

import argparse
import hashlib
from pathlib import Path
import re


def brand_grub(text):
    titles = {
        "Try or Install Lubuntu": "Try or Install JP Revive",
        "Try or Install JP Revive Linux": "Try or Install JP Revive",
        "Lubuntu (safe graphics)": "JP Revive (safe graphics)",
        "JP Revive Linux (safe graphics)": "JP Revive (safe graphics)",
        "OEM install (for manufacturers)": "JP Revive OEM install (for manufacturers)",
    }

    def title(match):
        prefix, quote, old = match.groups()
        return prefix + quote + titles.get(old, old) + quote

    text = re.sub(r"""^([ \t]*menuentry[ \t]+)(["'])([^"'\n]+)\2""", title, text, flags=re.MULTILINE)
    color = "set menu_color_highlight=black/cyan"
    if not re.search(r"^set menu_color_highlight=", text, re.MULTILINE):
        return color + "\n" + text
    return re.sub(r"^set menu_color_highlight=black/light-gray(?=\r?$)", color, text, flags=re.MULTILINE)


def update_grub(source, output):
    for name in ("grub.cfg", "loopback.cfg"):
        relative = Path("boot/grub") / name
        original = source / relative
        if name == "loopback.cfg" and not original.is_file():
            continue
        text = original.read_text(encoding="utf-8")
        text, count = re.subn(
            r"^(\s*linux\s+/casper/vmlinuz\b[^\n]*?)(\s+---(?:\s|$))",
            r"\1 locale=ja_JP.UTF-8 keyboard-configuration/modelcode=jp106"
            r" keyboard-configuration/layoutcode=jp\2",
            text, flags=re.MULTILINE,
        )
        if not count:
            raise ValueError(f"GRUBのcasper起動行を確認できません: {relative}")
        (output / relative).write_text(brand_grub(text), encoding="utf-8", newline="\n")


def file_digest(path, algorithm):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, algorithm).hexdigest()


def update_checksums(source, output, *, removed_paths=()):
    """Update manifests for a sparse staging tree and explicit ISO file removals."""
    manifests = {"md5sum.txt": "md5", "sha256sum.txt": "sha256"}
    removed = {path.removeprefix("./") for path in removed_paths}
    staged = {}
    for file in output.rglob("*"):
        path = file.relative_to(output).as_posix()
        if path not in manifests and file.is_file() and not file.is_symlink():
            staged[path] = file
    conflicting = removed.intersection(staged)
    if conflicting:
        paths = ", ".join(sorted(conflicting))
        raise ValueError(f"削除指定とステージングが重複しています: {paths}")
    additions = sorted(
        path for path in staged
        if not (source / path).exists() and not (source / path).is_symlink()
    )
    for name, algorithm in manifests.items():
        original = source / name
        if not original.is_file():
            continue
        lines = []
        listed = set()
        for line in original.read_text(encoding="utf-8").splitlines():
            digest, mode, path = re.fullmatch(r"([0-9a-f]+) ([ *])(.+)", line).groups()
            relative = path.removeprefix("./")
            if relative in removed:
                continue
            listed.add(relative)
            if relative in staged:
                digest = file_digest(staged[relative], algorithm)
            lines.append(f"{digest} {mode}{path}")
        for path in additions:
            if path not in listed:
                digest = file_digest(staged[path], algorithm)
                lines.append(f"{digest}  ./{path}")
        (output / name).write_text(
            "".join(f"{line}\n" for line in lines), encoding="utf-8", newline="\n"
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument(
        "--remove", action="append", default=[], metavar="ISO_PATH",
        help="削除するISO相対パスをチェックサム一覧から除外する。実ファイルは削除しない。繰り返し指定可能。",
    )
    args = parser.parse_args()
    update_grub(args.source, args.output)
    update_checksums(args.source, args.output, removed_paths=args.remove)
