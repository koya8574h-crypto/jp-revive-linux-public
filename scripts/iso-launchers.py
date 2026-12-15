"""公式ライブセッションとFirefoxの既存ランチャーをISO向けに調整する。"""

from pathlib import Path
import re
import sys


def localize_live_session(launcher):
    original = launcher.read_text(encoding="utf-8")
    updated, count = re.subn(
        r"^Exec=/usr/libexec/start-lubuntu-live-env$",
        "Exec=/usr/local/libexec/jp-revive-live-session",
        original,
        flags=re.MULTILINE,
    )
    if count != 1:
        raise ValueError("LubuntuライブセッションのExec行が想定と異なります")
    launcher.write_text(updated, encoding="utf-8")


def firefox_launcher(source):
    updated, count = re.subn(
        r"^Exec=firefox(?=[ \t]|$)",
        "Exec=env GTK_IM_MODULE=xim /snap/bin/firefox",
        source,
        flags=re.MULTILINE,
    )
    if not count or count != len(re.findall(r"^Exec=", source, re.MULTILINE)):
        raise ValueError("Firefox同梱ランチャーの起動コマンドが想定と異なります")
    updated = updated.replace("Icon=${SNAP}/", "Icon=/snap/firefox/current/")
    # デスクトップIDはsnapdと同じにし、標準メニュー・既定ブラウザーで使う。
    return updated.replace("[Desktop Entry]\n", "[Desktop Entry]\nTryExec=/snap/bin/firefox\n", 1)


if __name__ == "__main__":
    operation, target = sys.argv[1:]
    if operation == "live":
        localize_live_session(Path(target))
    elif operation == "firefox":
        Path(target).write_text(firefox_launcher(sys.stdin.read()), encoding="utf-8")
    else:
        raise ValueError(f"不明なランチャーの種類: {operation}")
