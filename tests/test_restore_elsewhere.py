"""Restore on another computer — the full path, through the app's own code.

Machine A backs up a folder (the destination ends up holding only
ciphertext). Machine B starts with an EMPTY home — no settings, no cache, no
keyring entry — connects to the same destination with the restore-only
wizard and only the password, lists the versions, restores everything and
compares every file byte for byte; then opens the backup as a folder (FUSE)
and reads a file through it. A and B run as separate processes with separate
homes, like two computers sharing one server.

    python3 tests/test_restore_elsewhere.py        (needs restic; FUSE optional)
"""
import filecmp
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
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    tmp = tempfile.mkdtemp(prefix="maze-backup-elsewhere-")
    try:
        for m in ("A", "B", "shared"):
            os.makedirs(os.path.join(tmp, m))
        for step in ("a", "b"):
            h = os.path.join(tmp, step.upper())
            env = dict(os.environ, HOME=h, XDG_CONFIG_HOME=h + "/c", XDG_STATE_HOME=h + "/s",
                       XDG_CACHE_HOME=h + "/k", QT_QPA_PLATFORM="offscreen")
            r = subprocess.run([sys.executable, os.path.abspath(__file__), root, step,
                                os.path.join(tmp, "shared")], env=env, timeout=300)
            if r.returncode != 0:
                sys.exit(r.returncode)
    finally:
        out = subprocess.run(["mount"], capture_output=True, text=True).stdout
        for line in out.splitlines():
            if tmp in line:
                subprocess.run(["fusermount3", "-u", line.split(" on ")[1].split(" type ")[0]])
        shutil.rmtree(tmp, ignore_errors=True)
    sys.exit(0)

ROOT, STEP, SHARED = sys.argv[1], sys.argv[2], sys.argv[3]
sys.path.insert(0, ROOT)
PW = "e2e correct horse battery"
SRC = os.path.join(SHARED, "machineA-files")

from maze_backup import engine, paths  # noqa: E402
from maze_backup.config import Plan, Settings, Store  # noqa: E402

if STEP == "a":
    paths.ensure_dirs()
    for sub in ("Docs", "Docs/deep/er", "Photos"):
        os.makedirs(os.path.join(SRC, sub), exist_ok=True)
    for i in range(5):
        with open(os.path.join(SRC, "Docs", f"f{i}.txt"), "w") as fh:
            fh.write(f"secret document {i}\n" * 200)
    with open(os.path.join(SRC, "Docs/deep/er", "nested.bin"), "wb") as fh:
        fh.write(os.urandom(300_000))
    with open(os.path.join(SRC, "Photos", "p.jpg"), "wb") as fh:
        fh.write(os.urandom(900_000))
    plan = Plan(name="A", sources=[SRC], target={"type": "local", "folder": os.path.join(SHARED, "server"),
                                                 "path": "MazeBackup/A"})
    os.makedirs(os.path.join(SHARED, "server"), exist_ok=True)
    ctx = engine.Context(plan, PW, Settings(check_interval_days=0))
    engine.init(ctx)
    r = engine.run_plan(plan, Settings(check_interval_days=0), password=PW)
    assert r["ok"], r
    # nothing readable on the "server"
    for root, _d, files in os.walk(os.path.join(SHARED, "server")):
        for f in files:
            assert b"secret document" not in open(os.path.join(root, f), "rb").read()
    print("A: backed up, server holds only ciphertext")
    sys.exit(0)

# ── machine B: fresh HOME, GUI code paths ────────────────────────────────
from PyQt6.QtWidgets import QApplication  # noqa: E402

from maze_backup.gui.app import MainWindow, setup_app  # noqa: E402
from maze_backup.gui.wizard import BackupWizard  # noqa: E402

assert not paths.CONFIG_FILE.exists(), "machine B must start empty"
app = QApplication(sys.argv)
store = Store()
setup_app(app, store)
win = MainWindow(store)


def wait(cond, t=60):
    end = time.time() + t
    while time.time() < end:
        app.processEvents()
        if cond():
            return True
        time.sleep(0.05)
    return False


wiz = BackupWizard(store, attach=True, parent=win)
wiz.show()
assert wiz.step_keys == ["target", "connect", "encrypt"]
wiz.target_tiles["local"].setChecked(True)
wiz.go_next()
wiz.plan.target = {"type": "local", "folder": os.path.join(SHARED, "server"), "label": "server"}
wiz._fill_drives()
wiz.local_path.setText("MazeBackup/A")
wiz.go_next()
assert wiz.step_keys[wiz.index] == "encrypt", wiz.err.text()
wiz.pw1.setText("wrong password")
wiz.go_next()
assert wait(lambda: wiz.err.text() and not wiz.busy.isVisible())
print("B: wrong password ->", wiz.err.text())
assert wiz.result_plan is None
wiz.pw1.setText(PW)
wiz.go_next()
assert wait(lambda: wiz.result_plan is not None), wiz.err.text()
plan = wiz.result_plan
assert plan.restore_only and not plan.sources and plan.schedule.mode == "manual"
print("B: connected as restore-only:", plan.name)

win._plans_changed(select=plan.id)
page = win.pages[plan.id]
assert not page.run_btn.isVisible()
v = page.versions
assert wait(lambda: v.snaps), "versions did not load"
print("B: versions:", len(v.snaps))
assert wait(lambda: v.right_stack.currentWidget() is v.tree)

# restore everything through the dialog's code path
from maze_backup.gui.versions import RestoreDialog  # noqa: E402
out_base = os.path.join(SHARED, "restored-on-B")
dlg = RestoreDialog(plan, v._ctx, v.snaps[0], [], win)
dlg.dest.setText(out_base)
dlg.show()
dlg._go()
assert wait(lambda: dlg.go_btn.isEnabled() and dlg.target), dlg.status.text()
assert wait(lambda: "✓" in dlg.status.text() or dlg.open_btn.isVisible() or dlg.status.styleSheet())
print("B:", dlg.status.text())
restored_root = dlg.target + SRC
cmp = filecmp.dircmp(SRC, restored_root)


def identical(c):
    if c.left_only or c.right_only or c.diff_files or c.funny_files:
        return False
    _m, mismatch, errors = filecmp.cmpfiles(c.left, c.right, c.common_files, shallow=False)
    if mismatch or errors:
        return False
    return all(identical(s) for s in c.subdirs.values())


assert identical(cmp), "restored files differ"
print("B: every restored file is byte-identical to machine A")

# open as folder (decrypted on this computer via FUSE)
if engine.mount_available():
    from maze_backup.gui import versions as vmod  # noqa: E402
    vmod._xdg_open = lambda p: None          # don't pop a file manager in the test
    v._toggle_mount()
    mp = vmod.MOUNTS[plan.id][1]
    assert wait(lambda: os.path.isdir(os.path.join(mp, "snapshots", "latest"))), "mount did not appear"
    latest = os.path.join(mp, "snapshots", "latest")
    target = latest + SRC + "/Docs/deep/er/nested.bin"
    assert filecmp.cmp(target, os.path.join(SRC, "Docs/deep/er/nested.bin"), shallow=False)
    print("B: opened as folder; file read through the mount is identical")
    v._toggle_mount()
    assert wait(lambda: not os.path.ismount(mp), 15), "unmount failed"
    print("B: folder closed")
else:
    print("B: FUSE not available — mount skipped")
print("ALL OK")
