"""Scheduled backups as systemd user timers.

One service template (maze-backup@.service) and one timer per plan
(maze-backup-<id>.timer) in ~/.config/systemd/user. Timers are Persistent,
so a backup missed while the machine was off runs right after the next boot.
They work whether or not the window or the tray icon is open.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

from .config import Plan

UNIT_DIR = Path.home() / ".config" / "systemd" / "user"
SERVICE = "maze-backup@.service"
DAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")


# The last reason a plan's timer could not be set up, for the UI to show.
_errors: dict[str, str] = {}


def _launcher() -> list[str]:
    exe = shutil.which("maze-backup")
    if exe:
        return [exe]
    main = Path(__file__).resolve().parent.parent / "main.py"
    return [sys.executable, str(main)]


def _unit_word(arg: str) -> str:
    """One ExecStart argument, quoted so that spaces, quotes and systemd's
    own %-specifiers and $-variables reach the program unchanged."""
    arg = arg.replace("\\", "\\\\").replace('"', '\\"')
    arg = arg.replace("%", "%%").replace("$", "$$")
    return f'"{arg}"'


def _unit_text(text: str) -> str:
    """Free text (a description) with systemd specifiers escaped."""
    return text.replace("\n", " ").replace("%", "%%")


def exec_start() -> str:
    return " ".join(_unit_word(a) for a in _launcher()) + " --run %i --trigger timer"


def last_error(plan_id: str) -> str:
    return _errors.get(plan_id, "")


def _systemctl(*args: str) -> bool:
    try:
        return subprocess.run(["systemctl", "--user", *args], capture_output=True,
                              timeout=30).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def _write_service() -> None:
    UNIT_DIR.mkdir(parents=True, exist_ok=True)
    text = f"""[Unit]
Description=Maze Backup — scheduled backup %i
Documentation=https://github.com/berk-kucuk/maze-backup
After=network-online.target

[Service]
Type=oneshot
ExecStart={exec_start()}
Nice=10
IOSchedulingClass=idle
"""
    path = UNIT_DIR / SERVICE
    if not path.exists() or path.read_text() != text:
        path.write_text(text)


def on_calendar(plan: Plan) -> str | None:
    s = plan.schedule
    hh, _, mm = (s.time or "20:00").partition(":")
    try:
        hh_i, mm_i = int(hh) % 24, int(mm or 0) % 60
    except ValueError:
        hh_i, mm_i = 20, 0
    if s.mode == "hourly":
        return "hourly"
    if s.mode == "daily":
        return f"*-*-* {hh_i:02d}:{mm_i:02d}:00"
    if s.mode == "weekly":
        return f"{DAYS[s.weekday % 7]} *-*-* {hh_i:02d}:{mm_i:02d}:00"
    return None


def timer_name(plan_id: str) -> str:
    return f"maze-backup-{plan_id}.timer"


def apply(plan: Plan) -> bool:
    """Create, update or remove the plan's timer to match its schedule.

    Returns False (and keeps the reason for ``last_error``) when systemd
    did not take the timer, so the UI can say the backup will not run."""
    _errors.pop(plan.id, None)
    cal = on_calendar(plan) if plan.enabled and not plan.restore_only else None
    path = UNIT_DIR / timer_name(plan.id)
    if not cal:
        remove(plan.id)
        return True
    try:
        _write_service()
        _write_power(plan)
        path.write_text(f"""[Unit]
Description=Maze Backup — {_unit_text(plan.name)}

[Timer]
OnCalendar={cal}
Persistent=true
RandomizedDelaySec=120
Unit=maze-backup@{plan.id}.service

[Install]
WantedBy=timers.target
""")
    except OSError as e:
        _errors[plan.id] = str(e)
        return False
    ok = _systemctl("daemon-reload") and \
        _systemctl("enable", "--now", timer_name(plan.id)) and \
        _systemctl("restart", timer_name(plan.id))
    if not ok:
        _errors[plan.id] = "systemctl"
    return ok


def _power_dropin(plan_id: str) -> Path:
    return UNIT_DIR / f"maze-backup@{plan_id}.service.d" / "power.conf"


def _write_power(plan: Plan) -> None:
    """'Only on mains power' is checked by the service each time it is
    started: a condition on the timer would only be checked once, when the
    timer itself starts at login, and then never again."""
    dropin = _power_dropin(plan.id)
    if plan.schedule.on_ac_only:
        dropin.parent.mkdir(parents=True, exist_ok=True)
        dropin.write_text("[Unit]\nConditionACPower=true\n")
    else:
        _remove_power(plan.id)


def _remove_power(plan_id: str) -> None:
    dropin = _power_dropin(plan_id)
    dropin.unlink(missing_ok=True)
    try:
        dropin.parent.rmdir()
    except OSError:
        pass


def remove(plan_id: str) -> None:
    path = UNIT_DIR / timer_name(plan_id)
    had_power = _power_dropin(plan_id).exists()
    _remove_power(plan_id)
    if path.exists():
        _systemctl("disable", "--now", timer_name(plan_id))
        path.unlink(missing_ok=True)
        _systemctl("daemon-reload")
    elif had_power:
        _systemctl("daemon-reload")


def next_run(plan_id: str) -> float | None:
    """Next elapse of the plan's timer as a UNIX time, if scheduled."""
    try:
        out = subprocess.run(
            ["systemctl", "--user", "show", timer_name(plan_id),
             "--property=NextElapseUSecRealtime", "--timestamp=unix"],
            capture_output=True, text=True, timeout=10).stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        return None
    _, _, value = out.partition("=")
    value = value.strip().lstrip("@")
    try:
        return float(value) if value else None
    except ValueError:
        return None
