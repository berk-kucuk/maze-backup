"""Removing a backup while its page still has work in flight must not crash.

Opening a backup's page starts listing its versions in a background thread.
Removing the backup deletes the page; if that thread (or a dialog's thread)
was owned by the page, Qt aborted the whole app with "QThread: Destroyed
while thread is still running". This drives exactly that: a destination that
answers slowly, the page opened, the backup removed mid-load.

    python3 tests/test_remove_while_busy.py    (needs restic; no network use:
                                                the server address is a
                                                non-routable one that never answers)
"""
import os
import shutil
import subprocess
import sys
import tempfile
import time

if __name__ == "__main__" and len(sys.argv) == 1:
    if not shutil.which("restic"):
        print("restic not installed — skipped")
        sys.exit(0)
    tmp = tempfile.mkdtemp(prefix="maze-backup-remove-")
    try:
        env = dict(os.environ, HOME=tmp, XDG_CONFIG_HOME=tmp + "/c", XDG_STATE_HOME=tmp + "/s",
                   XDG_CACHE_HOME=tmp + "/k", QT_QPA_PLATFORM="offscreen")
        r = subprocess.run([sys.executable, os.path.abspath(__file__), "child"], env=env, timeout=120)
        if r.returncode != 0:
            print(f"FAILED: the app exited with {r.returncode} (crash)")
        sys.exit(r.returncode)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PyQt6.QtWidgets import QApplication  # noqa: E402

from maze_backup import paths, secrets  # noqa: E402
from maze_backup.config import Plan, Store  # noqa: E402
from maze_backup.gui import app as appmod  # noqa: E402
from maze_backup.gui.app import MainWindow, setup_app  # noqa: E402

paths.ensure_dirs()
store = Store()
# 192.0.2.1 is TEST-NET-1 (RFC 5737): reserved, never answers — restic hangs
# in the SSH connect, so the versions thread is still running when we delete.
slow = Plan(id="deadbeef", name="Slow server", password_saved=False,
            target={"type": "sftp", "user": "u", "host": "192.0.2.1", "path": "x"})
other = Plan(id="cafef00d", name="Other", target={"type": "local", "folder": tempfile.gettempdir()})
store.plans = [slow, other]
store.save()
secrets.remember_for_session(slow.id, "pw")

app = QApplication(sys.argv)
store = Store()
setup_app(app, store)
appmod.confirm = lambda *a, **k: True          # answer "Remove" in the dialog
win = MainWindow(store)
win.show()
win.show_page(slow.id)
page = win.pages[slow.id]


def pump(seconds):
    end = time.time() + seconds
    while time.time() < end:
        app.processEvents()
        time.sleep(0.02)


pump(1.0)
assert page.versions.loaded, "versions should be loading"
win.plan_action(slow.id, "delete")             # page is deleted with work in flight
pump(3.0)                                      # deferred deletes run here
assert store.get(slow.id) is None
assert slow.id not in win.pages
win.show_page(other.id)
pump(0.5)


def leftovers():
    """restic / ssh still running for this test's home (nothing may hang on)."""
    home = os.environ["HOME"]
    out = []
    for d in os.listdir("/proc"):
        if d.isdigit():
            try:
                cmd = open(f"/proc/{d}/cmdline", "rb").read().replace(b"\0", b" ").decode(errors="replace")
            except OSError:
                continue
            if home in cmd and int(d) != os.getpid():
                out.append(cmd[:120])
    return out


end = time.time() + 10
while leftovers() and time.time() < end:
    pump(0.25)
assert not leftovers(), f"processes left running: {leftovers()}"
print("removed a backup while its versions were loading — no crash, nothing left running")
sys.exit(0)
