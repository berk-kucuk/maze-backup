"""What state a plan is in, for chips, the hero card and the tray."""

from __future__ import annotations

import time
from dataclasses import dataclass

from .. import engine, targets
from ..config import Plan
from .i18n import error_text, tr

# How old the last good backup may get before the plan counts as overdue.
_GRACE = {"hourly": 3 * 3600, "daily": 2 * 86400, "weekly": 9 * 86400, "manual": 30 * 86400}


@dataclass
class PlanState:
    kind: str           # ok | warn | error | running | idle
    text: str           # chip text
    last_ok: dict | None
    last_any: dict | None
    reason: str = ""    # error text for the hero card
    disk_present: bool = True


def plan_state(plan: Plan, running: bool) -> PlanState:
    hist = engine.history(plan.id, limit=200)
    last_any = next((e for e in hist if e.get("kind") == "backup"), None)
    last_ok = next((e for e in hist if e.get("kind") == "backup" and e.get("ok")), None)
    disk = True
    if plan.target_type == "local" and plan.target.get("uuid"):
        disk = targets.drive_present(plan.target["uuid"])

    if running:
        return PlanState("running", tr("st_running"), last_ok, last_any, disk_present=disk)
    if last_any and not last_any.get("ok"):
        code = last_any.get("error", "failed")
        if code == "cancelled":
            pass
        elif last_any.get("unavailable"):
            return PlanState("warn", tr("st_disk"), last_ok, last_any, error_text(code), disk)
        else:
            return PlanState("error", tr("st_error"), last_ok, last_any, error_text(code), disk)
    if not last_ok:
        if not disk:
            return PlanState("idle", tr("st_disk"), None, last_any, disk_present=disk)
        return PlanState("idle", tr("st_never"), None, last_any, disk_present=disk)
    age = time.time() - last_ok["ts"]
    if age > _GRACE.get(plan.schedule.mode, _GRACE["manual"]):
        return PlanState("warn", tr("st_disk") if not disk else tr("st_stale"),
                         last_ok, last_any, disk_present=disk)
    if not plan.enabled:
        return PlanState("idle", tr("st_paused"), last_ok, last_any, disk_present=disk)
    return PlanState("ok", tr("st_ok"), last_ok, last_any, disk_present=disk)
