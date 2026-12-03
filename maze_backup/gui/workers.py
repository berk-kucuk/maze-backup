"""Background work for the GUI: everything that talks to restic, rclone or
ssh runs in a QThread so the window never freezes."""

from __future__ import annotations

import subprocess
from typing import Any, Callable

from PyQt6 import sip
from PyQt6.QtCore import QObject, QThread, pyqtSignal

from .. import engine, targets
from ..config import Plan, Settings

_alive: set["Worker"] = set()


class Worker(QThread):
    """Runs ``fn(emit)`` off the GUI thread.

    ``event`` carries progress dicts, ``done`` the return value and
    ``failed`` an error code plus detail text.

    A worker never has a Qt parent. A page or dialog that started one may be
    deleted while it runs (removing a backup, closing a wizard); a QThread
    owned by it would be destroyed while still running, and Qt aborts the
    whole process for that. The worker lives in ``_alive`` until it has
    finished instead; ``cancel`` lets it be stopped early."""

    event = pyqtSignal(dict)
    done = pyqtSignal(object)
    failed = pyqtSignal(str, str)

    def __init__(self, fn: Callable[[Callable[[dict], None]], Any], parent: QObject | None = None,
                 cancel: Callable[[], None] | None = None):
        super().__init__(None)
        self._fn = fn
        self.cancel = cancel
        _alive.add(self)
        self.finished.connect(lambda: _alive.discard(self))

    def run(self):
        try:
            result = self._fn(self.event.emit)
        except engine.BackupError as e:
            self.failed.emit(e.code, e.detail)
        except engine.PlanBusy:
            self.failed.emit("busy", "")
        except targets.TargetUnavailable as e:
            self.failed.emit(str(e), "")
        except (OSError, ValueError, subprocess.SubprocessError) as e:
            self.failed.emit("failed", str(e))
        except Exception as e:  # noqa: BLE001 — never let a thread die silently
            self.failed.emit("failed", f"{type(e).__name__}: {e}")
        else:
            self.done.emit(result)


def _guarded(owner: QObject | None, fn):
    """Call ``fn`` only while ``owner`` still exists — results of work
    started by a page that has since been deleted are dropped."""
    if owner is None:
        return fn

    def call(*args):
        if not sip.isdeleted(owner):
            fn(*args)
    return call


def start(fn, on_done=None, on_fail=None, on_event=None, parent=None, cancel=None) -> Worker:
    """``parent`` is the widget the callbacks belong to (it does not own the
    thread); ``cancel`` stops the work early (e.g. ``ctx.stop``)."""
    w = Worker(fn, cancel=cancel)
    if on_done:
        w.done.connect(_guarded(parent, on_done))
    if on_fail:
        w.failed.connect(_guarded(parent, on_fail))
    if on_event:
        w.event.connect(_guarded(parent, on_event))
    if parent is not None and not sip.isdeleted(parent):
        # when the owner goes away, stop its work instead of letting it run on
        if cancel is not None:
            parent.destroyed.connect(lambda *_: cancel())
    w.start()
    return w


def shutdown(timeout_ms: int = 4000) -> None:
    """Stop and wait for every worker — called before the app exits, so no
    QThread is destroyed while it still runs."""
    for w in list(_alive):
        if w.cancel:
            try:
                w.cancel()
            except Exception:  # noqa: BLE001
                pass
    for w in list(_alive):
        if not w.wait(timeout_ms):
            w.terminate()
            w.wait(1000)


class RunManager(QObject):
    """Backup runs started from this process, one per plan at a time."""

    started = pyqtSignal(str)
    progress = pyqtSignal(str, dict)
    finished = pyqtSignal(str, dict)

    def __init__(self, settings_getter: Callable[[], Settings]):
        super().__init__()
        self._settings = settings_getter
        self._runs: dict[str, tuple[Worker, list]] = {}
        self.last_progress: dict[str, dict] = {}

    def running(self, plan_id: str) -> bool:
        return plan_id in self._runs

    def any_running(self) -> bool:
        return bool(self._runs)

    def start(self, plan: Plan, trigger: str = "manual", password: str | None = None) -> bool:
        if plan.id in self._runs:
            return False
        holder: list = []
        settings = self._settings()

        def job(emit):
            return engine.run_plan(plan, settings, emit, ctx_holder=holder,
                                   trigger=trigger, password=password)

        w = Worker(job, cancel=lambda: [c.stop() for c in holder])
        pid = plan.id
        w.event.connect(lambda e: self._on_event(pid, e))
        w.done.connect(lambda r: self._on_done(pid, r))
        w.failed.connect(lambda c, d: self._on_done(pid, {"ok": False, "error": c, "detail": d}))
        self._runs[pid] = (w, holder)
        self.last_progress[pid] = {"type": "phase", "phase": "connect"}
        self.started.emit(pid)
        w.start()
        return True

    def stop(self, plan_id: str) -> None:
        run = self._runs.get(plan_id)
        if run:
            for ctx in run[1]:
                ctx.stop()

    def stop_all(self) -> None:
        for pid in list(self._runs):
            self.stop(pid)

    def _on_event(self, pid: str, e: dict):
        if e.get("type") == "progress":
            self.last_progress[pid] = {**self.last_progress.get(pid, {}), **e}
        elif e.get("type") == "phase":
            self.last_progress[pid] = {**self.last_progress.get(pid, {}), "phase": e["phase"]}
        self.progress.emit(pid, self.last_progress[pid])

    def _on_done(self, pid: str, result: dict):
        self._runs.pop(pid, None)
        self.last_progress.pop(pid, None)
        self.finished.emit(pid, result or {})
