"""Every backup in a folder of its own — through the wizard, with real restic.

1. The wizard asks for the backup's folder and refuses one that another
   backup in Maze Backup already uses at the same destination.
2. Creating a new backup in a folder that already holds a backup (made
   elsewhere) is refused — no quiet joining of someone else's repository.
3. Backups that already share one repository (made before this rule) each
   list only their own versions; a restore-only entry lists all of them.

    python3 tests/test_separate_folders.py      (needs restic)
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
    tmp = tempfile.mkdtemp(prefix="maze-backup-folders-")
    try:
        env = dict(os.environ, HOME=tmp, XDG_CONFIG_HOME=tmp + "/c", XDG_STATE_HOME=tmp + "/s",
                   XDG_CACHE_HOME=tmp + "/k", QT_QPA_PLATFORM="offscreen")
        sys.exit(subprocess.run([sys.executable, os.path.abspath(__file__), "child"], env=env,
                                timeout=300).returncode)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PyQt6.QtWidgets import QApplication  # noqa: E402

from maze_backup import engine, paths, secrets  # noqa: E402
from maze_backup.config import Plan, Settings, Store  # noqa: E402
from maze_backup.gui.app import setup_app  # noqa: E402
from maze_backup.gui.i18n import tr  # noqa: E402
from maze_backup.gui.versions import VersionsView  # noqa: E402
from maze_backup.gui.wizard import BackupWizard  # noqa: E402

HOME = os.environ["HOME"]
DEST = os.path.join(HOME, "usb")
SRC = os.path.join(HOME, "Documents")
os.makedirs(DEST)
os.makedirs(SRC)
open(os.path.join(SRC, "a.txt"), "w").write("a")
paths.ensure_dirs()
app = QApplication(sys.argv)
store = Store()
setup_app(app, store)
S = Settings(check_interval_days=0)


def pump(cond, t=60):
    end = time.time() + t
    while time.time() < end:
        app.processEvents()
        if cond():
            return True
        time.sleep(0.03)
    return False


def wizard_to_connect(name: str, folder: str) -> BackupWizard:
    w = BackupWizard(store)
    w.name_edit.setText(name)
    w.custom_list.addItem(SRC)
    w.go_next()                                   # source → target
    w.target_tiles["local"].setChecked(True)
    w.go_next()                                   # target → connect
    w.plan.target = {"type": "local", "folder": DEST, "label": "usb"}
    w._fill_drives()
    w.folder_edit.setText(folder)
    return w


# ── 0. the folder is asked for, and suggested from the name ──────────────
w = wizard_to_connect("Belgelerim", "")
w.go_next()
assert w.err.text() == tr("need_folder"), w.err.text()
w.folder_edit.setText("../escape")
w.go_next()
assert w.err.text() == tr("bad_folder"), w.err.text()
w2 = BackupWizard(store)
w2.name_edit.setText("Belgelerim")
w2.plan.name = "Belgelerim"
assert w2._suggest_folder() == "MazeBackup/Belgelerim", w2._suggest_folder()
print("0. the folder must be given; suggested as MazeBackup/<name>")

# ── 1. a folder used by another backup in Maze Backup is refused ─────────
first = Plan(name="First", sources=[SRC], target={"type": "local", "folder": DEST, "path": "MazeBackup/Shared"})
store.upsert(first)
w = wizard_to_connect("Second", "MazeBackup/Shared")
w.go_next()
assert w.err.text() == tr("folder_in_use", name="First"), w.err.text()
assert w.step_keys[w.index] == "connect"
w.folder_edit.setText("MazeBackup/Second")
w.go_next()
assert w.step_keys[w.index] == "encrypt", w.err.text()
print("1. a folder another backup uses is refused; a free one is accepted")

# ── 2. a folder that already holds a backup (made elsewhere) is refused ──
foreign = Plan(name="x", sources=[SRC], target={"type": "local", "folder": DEST, "path": "MazeBackup/Old"})
engine.init(engine.Context(foreign, "other-password", S))
w = wizard_to_connect("Third", "MazeBackup/Old")
w.go_next()
assert w.step_keys[w.index] == "encrypt", w.err.text()
w.pw1.setText("a long enough password")
w.pw2.setText("a long enough password")
w.confirm.setChecked(True)
w.go_next()                                       # → schedule
w.go_next()                                       # create
assert pump(lambda: w.err.text() == tr("wiz_exists_here")), w.err.text()
assert w.result_plan is None and w.step_keys[w.index] == "connect"
print("2. creating a backup where one already exists is refused (no quiet joining)")

# ── 3. backups that already share a repository list only their own ───────
a = Plan(name="A", sources=[SRC], target={"type": "local", "folder": DEST, "path": "MazeBackup/Legacy"})
b = Plan(name="B", sources=[SRC], target={"type": "local", "folder": DEST, "path": "MazeBackup/Legacy"})
engine.init(engine.Context(a, "pw", S))
for p in (a, b, a):
    assert engine.run_plan(p, S, password="pw")["ok"]
store.upsert(a)
store.upsert(b)
restore = Plan(name="R", mode="restore", target=dict(a.target))
store.upsert(restore)
counts = {}
for p in (a, b, restore):
    secrets.remember_for_session(p.id, "pw")
    v = VersionsView(store, p)
    v.load()
    assert pump(lambda: v.snaps), f"{p.name}: versions did not load"
    counts[p.name] = len(v.snaps)
    assert all(f"plan-{p.id}" in s.get("tags", []) for s in v.snaps) or p.restore_only
assert counts == {"A": 2, "B": 1, "R": 3}, counts
print(f"3. shared repository: A sees {counts['A']}, B sees {counts['B']}, restore-only sees {counts['R']}")
print("ALL OK")
sys.exit(0)
