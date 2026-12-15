"""Gate only the OEM worker's transition to the account setup wizard."""
import os
from pathlib import Path
import select
import subprocess
import sys
import tempfile
import time

# Offline recovery took 1225 s under 2-vCPU TCG. Allow about 20% headroom.
LIMIT = 1500
WORKER = "[Autologin]\nSession=Lubuntu\nUser=oem\n"
WIZARD = "[Autologin]\nSession=lubuntu-oem-environment\nUser=oem\n"
CONNECTIONS = {("firefox:gpu-2404", "mesa-2404:gpu-2404"),
               ("firefox:gnome-46-2404", "gnome-46-2404:gnome-46-2404")}


def ready(root):
    def snap(*args):
        return subprocess.check_output(["/usr/bin/snap", *args], text=True, timeout=45,
                                       stdin=subprocess.DEVNULL, env=dict(os.environ, LC_ALL="C"))

    try:
        snap("wait", "system", "seed.loaded")
        rows = snap("connections", "firefox").splitlines()
        profiles = (root / "sys/kernel/security/apparmor/profiles").read_text().splitlines()
        return (CONNECTIONS <= {tuple(row.split()[1:3]) for row in rows}
                and "snap-update-ns.firefox (enforce)" in profiles
                and "snap.firefox.firefox (enforce)" in profiles
                and (root / "snap/snapd/current").is_dir()
                and os.access(root / "snap/bin/firefox", os.X_OK))
    except (OSError, subprocess.SubprocessError):
        return False


def lock(handle):
    import fcntl
    fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)


def prepare(root, probe, interrupted, confirm, clock=time.monotonic):
    conf = root / "etc/sddm.conf"
    deadline = clock() + LIMIT
    with open(__file__, "rb") as handle:
        try:
            lock(handle)
        except BlockingIOError:
            return False
        if conf.read_text() == WIZARD:
            return True
        if conf.read_text().rstrip() != WORKER.rstrip():
            return False
        while clock() < deadline:
            if probe():
                if clock() >= deadline or not confirm() or clock() >= deadline:
                    return False
                if conf.read_text().rstrip() != WORKER.rstrip():
                    return False
                # The generator derives the graphics wait from this single rename.
                fd, stage = tempfile.mkstemp(dir=conf.parent)
                try:
                    with os.fdopen(fd, "wb") as tmp:
                        tmp.write(WIZARD.encode())
                        tmp.flush()
                        os.chmod(stage, 0o644)
                        os.fsync(tmp.fileno())
                    os.replace(stage, conf)
                finally:
                    Path(stage).unlink(missing_ok=True)
                return True
            if interrupted(max(0, min(5, deadline - clock()))):
                break
    return False


def worker():
    # A closed pipe, cancellation or unresponsive GUI never authorizes a write.
    def readable(seconds):
        return bool(select.select([sys.stdin], [], [], seconds)[0])

    def confirm():
        print("READY", flush=True)
        return readable(15) and os.read(0, 1) == b"Y"

    root = Path("/")
    return prepare(root, lambda: ready(root), readable, confirm)


def dialog():
    from PyQt6.QtCore import QProcess, QTimer
    from PyQt6.QtWidgets import QApplication, QDialog, QLabel, QPushButton, QVBoxLayout, QMessageBox

    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)

    class Progress(QDialog):
        def reject(self):
            if cancel.isEnabled():
                super().reject()

    window = Progress()
    title = "利用者への引き渡し"
    window.setWindowTitle(title)
    layout = QVBoxLayout(window)
    layout.addWidget(QLabel("Firefox を使えるように準備しています。\n"
                            "完了するまで再起動せずにお待ちください（最長25分）。"))
    cancel = QPushButton("中止")
    layout.addWidget(cancel)
    cancel.clicked.connect(window.reject)
    job = QProcess()
    timer = QTimer()
    timer.setSingleShot(True)
    start = time.monotonic()

    def authorize():
        if (window.isVisible() and time.monotonic() - start < LIMIT
                and bytes(job.readLine()).strip() == b"READY"):
            cancel.setEnabled(False)
            window.setWindowTitle("引き渡し設定を保存しています")
            job.write(b"Y")

    def finished(code, status):
        if code == 0 and status == QProcess.ExitStatus.NormalExit:
            window.accept()
        else:
            window.done(2)

    job.readyReadStandardOutput.connect(authorize)
    job.finished.connect(finished)
    job.errorOccurred.connect(lambda _: window.done(2))
    timer.timeout.connect(lambda: window.done(2))
    timer.start(LIMIT * 1000)
    job.start("/usr/bin/sudo", ["-n", "/usr/bin/python3", "-I", "-B", __file__, "--worker"])
    result = window.exec()
    timer.stop()
    job.closeWriteChannel()
    if job.state() != QProcess.ProcessState.NotRunning:
        job.terminate()
        if not job.waitForFinished(2000):
            job.kill()
            job.waitForFinished(2000)
    if result == 2:
        QMessageBox.warning(None, title, "準備を確認できませんでした。\n"
                            "ほかの引き渡し処理がないことを確認し、もう一度実行してください。")
    return result == QDialog.DialogCode.Accepted


if __name__ == "__main__":
    sys.exit(0 if (worker() if sys.argv[1:] == ["--worker"] else dialog()) else 1)
