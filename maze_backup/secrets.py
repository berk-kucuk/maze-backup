"""Passwords in the desktop keyring (Secret Service, through libsecret's
secret-tool). Secrets go to secret-tool on stdin, never on the command line."""

from __future__ import annotations

import shutil
import subprocess

from . import APP_ID

_TOOL = "secret-tool"


def available() -> bool:
    return shutil.which(_TOOL) is not None


def _attrs(plan_id: str, kind: str) -> list[str]:
    return ["application", APP_ID, "plan", plan_id, "kind", kind]


def store(plan_id: str, kind: str, secret: str, label: str) -> bool:
    if not available():
        return False
    try:
        r = subprocess.run([_TOOL, "store", f"--label={label}", *_attrs(plan_id, kind)],
                           input=secret, text=True, capture_output=True, timeout=60)
    except (OSError, subprocess.TimeoutExpired):
        return False
    return r.returncode == 0


def lookup(plan_id: str, kind: str) -> str | None:
    if not available():
        return None
    try:
        r = subprocess.run([_TOOL, "lookup", *_attrs(plan_id, kind)],
                           capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.TimeoutExpired):
        return None
    if r.returncode != 0 or not r.stdout:
        return None
    return r.stdout


def clear(plan_id: str, kind: str) -> None:
    if not available():
        return
    try:
        subprocess.run([_TOOL, "clear", *_attrs(plan_id, kind)],
                       capture_output=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        pass


def clear_all(plan_id: str) -> None:
    for kind in ("repo", "nextcloud"):
        clear(plan_id, kind)


# Passwords typed in this session for plans that do not keep theirs in the
# keyring. Held only in memory, only for the life of the process.
_session: dict[str, str] = {}


def remember_for_session(plan_id: str, password: str) -> None:
    _session[plan_id] = password


def repo_password(plan_id: str) -> str | None:
    return _session.get(plan_id) or lookup(plan_id, "repo")
