"""Command line: the GUI by default, plus the headless entry points the
systemd timer and scripts use."""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys

from . import APP_NAME, __version__, engine
from .config import Store


def _notify(title: str, body: str, urgent: bool = False) -> None:
    if not shutil.which("notify-send"):
        return
    try:
        subprocess.run(["notify-send", "-a", APP_NAME, "-i", "maze-backup",
                        "-u", "critical" if urgent else "normal", title, body],
                       capture_output=True, timeout=10)
    except (OSError, subprocess.TimeoutExpired):
        pass


def cmd_run(plan_id: str, trigger: str) -> int:
    from .gui.i18n import tr, error_text
    store = Store()
    plan = store.get(plan_id)
    if not plan:
        print(f"no such plan: {plan_id}", file=sys.stderr)
        return 2
    if not plan.enabled or plan.restore_only:
        return 0

    def emit(e: dict):
        if e.get("type") == "phase":
            print(f"[{plan.name}] {e['phase']}", flush=True)

    result = engine.run_plan(plan, store.settings, emit, trigger=trigger)
    note = store.settings.notify
    if result.get("ok"):
        s = result.get("summary") or {}
        print(f"[{plan.name}] ok — snapshot {s.get('snapshot_id', '')[:8]}")
        if note == "all":
            _notify(tr("notify_ok_title"), tr("notify_ok_body", name=plan.name))
        return 0
    if result.get("unavailable") and trigger == "timer":
        print(f"[{plan.name}] destination not available, skipped")
        return 0
    if result.get("error") == "busy":
        print(f"[{plan.name}] already running")
        return 0
    print(f"[{plan.name}] failed: {result.get('error')}\n{result.get('detail', '')}",
          file=sys.stderr)
    if note in ("all", "errors"):
        _notify(tr("notify_fail_title"),
                tr("notify_fail_body", name=plan.name, reason=error_text(result.get("error", ""))),
                urgent=True)
    return 1


def cmd_list() -> int:
    store = Store()
    for p in store.plans:
        last = engine.last(p.id, ok_only=True)
        print(f"{p.id}  {p.name:<24} {p.target_type:<10} "
              f"{'last ok ' + str(int(last['ts'])) if last else 'never'}")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="maze-backup", description=f"{APP_NAME} {__version__}")
    ap.add_argument("--run", metavar="PLAN", help="run one backup plan and exit")
    ap.add_argument("--run-all", action="store_true", help="run every enabled plan and exit")
    ap.add_argument("--trigger", default="manual", choices=("manual", "timer", "connect"),
                    help=argparse.SUPPRESS)
    ap.add_argument("--list", action="store_true", help="list backup plans")
    ap.add_argument("--background", action="store_true", help="start hidden in the tray")
    ap.add_argument("--version", action="version", version=f"{APP_NAME} {__version__}")
    args = ap.parse_args(argv)

    if args.run:
        return cmd_run(args.run, args.trigger)
    if args.run_all:
        rc = 0
        for p in Store().plans:
            rc |= cmd_run(p.id, args.trigger)
        return rc
    if args.list:
        return cmd_list()
    from .gui.app import run_gui
    return run_gui(background=args.background)
