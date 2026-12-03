"""Glass dialogs show all of their text.

A word-wrapped message in a top-level dialog was sized from a one-line guess
and came out clipped ("Remove backup" showed half a sentence). Every dialog
is opened here and every visible wrapped label is measured: it must be as
tall as its text needs at its width, and lie inside the window — also after
the content grows (a restore's result line).

    QT_QPA_PLATFORM=offscreen python3 tests/test_dialog_fit.py
"""
import os
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
for k in ("XDG_CONFIG_HOME", "XDG_STATE_HOME", "XDG_CACHE_HOME"):
    os.environ[k] = tempfile.mkdtemp(prefix="maze-backup-fit-")

from PyQt6.QtCore import QPoint  # noqa: E402
from PyQt6.QtWidgets import QApplication, QDialog, QLabel  # noqa: E402

from maze_backup import engine  # noqa: E402
from maze_backup.config import Plan, Store  # noqa: E402
from maze_backup.gui import chrome  # noqa: E402
from maze_backup.gui.app import setup_app  # noqa: E402
from maze_backup.gui.i18n import set_language, tr  # noqa: E402

app = QApplication(sys.argv)
store = Store()
setup_app(app, store)
problems: list[str] = []
checked = 0


def pump():
    for _ in range(8):
        app.processEvents()
        time.sleep(0.01)


def measure(d: QDialog, name: str):
    global checked
    for lbl in d.findChildren(QLabel):
        if not (lbl.wordWrap() and lbl.isVisibleTo(d) and lbl.text().strip()):
            continue
        checked += 1
        need = lbl.heightForWidth(lbl.width())
        bottom = lbl.mapTo(d, QPoint(0, lbl.height())).y()
        if lbl.height() < need:
            problems.append(f"{name}: '{lbl.text()[:40]}…' is {lbl.height()} px, needs {need}")
        if bottom > d.height():
            problems.append(f"{name}: '{lbl.text()[:40]}…' ends below the window")
    if (d.width(), d.height()) == (640, 480):
        problems.append(f"{name}: opened at the default 640×480 — never sized")


def check(make, name: str, after=None):
    orig = QDialog.exec

    def fake(self):
        self.show()
        pump()
        measure(self, name)
        if after:
            after(self)
            pump()
            measure(self, name + " (grown)")
        self.close()
        return 0

    QDialog.exec = fake
    try:
        make()
    finally:
        QDialog.exec = orig


plan = Plan(name="Maze-Linux-Home", target={"type": "local", "folder": "/tmp", "path": "x"})
for lang in ("en", "tr"):
    set_language(lang)
    check(lambda: chrome.confirm(None, tr("remove_plan"), tr("confirm_delete", name=plan.name),
                                 tr("remove_plan"), tr("cancel"), destructive=True), f"[{lang}] remove")
    check(lambda: chrome.confirm(None, "x", tr("wiz_exists_here") + " " + tr("confirm_delete", name="a" * 60),
                                 "OK", tr("cancel")), f"[{lang}] long confirm")
    from maze_backup.gui.wizard import PasswordPrompt
    check(lambda: PasswordPrompt(plan).exec(), f"[{lang}] password")
    from maze_backup.gui.versions import RestoreDialog

    def grow(d):
        d.status.setText(tr("rs_done", n=1234, path="/home/someone/Restored/" + "Very long folder name " * 4))
        d.fit()

    check(lambda: RestoreDialog(plan, engine.Context(plan, "pw"),
                                {"id": "abc", "time": "2026-12-03T12:00:00Z"}, []).exec(),
          f"[{lang}] restore", after=grow)

if problems:
    print("\n".join(problems))
    sys.exit(1)
print(f"all dialogs fit their text ({checked} wrapped labels measured)")
