"""Where Maze Backup keeps its own files (XDG base directories)."""

import os
from pathlib import Path

from . import APP_ID


def _xdg(var: str, default: str) -> Path:
    value = os.environ.get(var, "")
    base = Path(value) if value and os.path.isabs(value) else Path.home() / default
    return base / APP_ID


CONFIG_DIR = _xdg("XDG_CONFIG_HOME", ".config")
STATE_DIR = _xdg("XDG_STATE_HOME", ".local/state")
CACHE_DIR = _xdg("XDG_CACHE_HOME", ".cache")

CONFIG_FILE = CONFIG_DIR / "config.json"
RCLONE_CONF = CONFIG_DIR / "rclone.conf"
SSH_DIR = CONFIG_DIR / "ssh"
HISTORY_FILE = STATE_DIR / "history.jsonl"
LOG_DIR = STATE_DIR / "logs"
LOCK_DIR = CACHE_DIR / "locks"
RESTIC_CACHE = CACHE_DIR / "restic"


def ensure_dirs() -> None:
    """Create the private directories. Everything here may hold names of the
    user's files or credentials, so nothing is readable by other users."""
    for d in (CONFIG_DIR, STATE_DIR, CACHE_DIR, SSH_DIR, LOG_DIR, LOCK_DIR, RESTIC_CACHE):
        d.mkdir(parents=True, exist_ok=True)
        try:
            d.chmod(0o700)
        except OSError:
            pass


def write_private(path: Path, text: str) -> None:
    """Write ``text`` atomically with mode 0600 from the first byte."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write(text)
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp, path)
