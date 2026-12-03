"""Backup plans and application settings, stored as one JSON file."""

from __future__ import annotations

import json
import re
import secrets
import time
from dataclasses import asdict, dataclass, field
from typing import Any

from . import paths

TARGET_TYPES = ("local", "rsyncnet", "nextcloud", "gdrive", "sftp")
SCHEDULE_MODES = ("manual", "hourly", "daily", "weekly")

# Excluded when "skip caches and temporary files" is on. Patterns use restic's
# --exclude syntax; $HOME is expanded at run time.
DEFAULT_EXCLUDES = [
    "$HOME/.cache",
    "$HOME/.local/share/Trash",
    "$HOME/.local/share/Steam/steamapps",
    "$HOME/.var/app/*/cache",
    "$HOME/.mozilla/firefox/*/cache2",
    "$HOME/.config/*/Cache",
    "$HOME/.config/*/GPUCache",
    "$HOME/.config/*/Code Cache",
    "node_modules",
    "__pycache__",
    ".venv",
    "*.tmp",
    "*.swp",
    "*.part",
    "*.crdownload",
]


# Hidden items (name starting with a dot) offered as exceptions when hidden
# files are skipped. Keys are on by default: they are small, painful to lose,
# and the backup is encrypted anyway.
HIDDEN_CHOICES = [".ssh", ".gnupg", ".config", ".local", ".mozilla", ".thunderbird"]
DEFAULT_HIDDEN_KEEP = [".ssh", ".gnupg"]


def _glob_escape(path: str) -> str:
    """Escape restic pattern characters in a literal path."""
    return "".join("\\" + c if c in "*?[]\\" else c for c in path)


def new_id() -> str:
    return secrets.token_hex(4)


@dataclass
class Schedule:
    mode: str = "daily"          # manual | hourly | daily | weekly
    time: str = "20:00"          # HH:MM for daily / weekly
    weekday: int = 0             # 0 = Monday, for weekly
    on_connect: bool = True      # local targets: back up when the disk appears
    on_ac_only: bool = False     # skip timer runs on battery


@dataclass
class Retention:
    daily: int = 7
    weekly: int = 4
    monthly: int = 12
    yearly: int = 2

    def is_unlimited(self) -> bool:
        return not any((self.daily, self.weekly, self.monthly, self.yearly))


@dataclass
class Plan:
    id: str = field(default_factory=new_id)
    name: str = ""
    sources: list[str] = field(default_factory=list)
    skip_caches: bool = True
    excludes: list[str] = field(default_factory=list)
    # Skip hidden files and folders (name starts with a dot) directly inside
    # each backed-up folder, except those in hidden_keep.
    skip_hidden: bool = True
    hidden_keep: list[str] = field(default_factory=lambda: list(DEFAULT_HIDDEN_KEEP))
    max_file_mb: int = 0          # skip files larger than this; 0 = no limit
    target: dict[str, Any] = field(default_factory=dict)
    schedule: Schedule = field(default_factory=Schedule)
    retention: Retention = field(default_factory=Retention)
    password_saved: bool = True
    created: float = field(default_factory=time.time)
    enabled: bool = True
    # "backup": this computer backs up to it. "restore": an existing backup
    # connected only to get files back (e.g. on a new machine) — no sources,
    # no schedule, nothing is ever written to it.
    mode: str = "backup"

    @property
    def restore_only(self) -> bool:
        return self.mode == "restore"

    @property
    def target_type(self) -> str:
        return self.target.get("type", "local")

    @property
    def rclone_remote(self) -> str:
        return f"mazebackup_{self.id}"

    def filter_args(self, sources: list[str]) -> list[str]:
        """restic options that decide what is backed up, for the given
        (expanded) source folders. Order matters: restic lets a later
        "!pattern" re-include what an earlier pattern excluded, so hidden
        items are excluded first, the kept ones re-included, and the cache
        and user patterns come last (they still apply inside kept folders).

        Hidden items are skipped in the home folder only — that is where app
        settings, caches and browser profiles live. A folder chosen on its
        own (a project, say) keeps its .git, .env and other dotfiles."""
        import os
        args: list[str] = []
        if self.skip_hidden:
            keep = [k for k in self.hidden_keep
                    if k.startswith(".") and "/" not in k and k not in (".", "..")]
            home = os.path.realpath(os.path.expanduser("~"))
            for s in sources:
                if os.path.realpath(s) != home:
                    continue
                base = _glob_escape(s.rstrip("/"))
                args += ["--exclude", f"{base}/.*"]
                for k in keep:
                    if os.path.lexists(os.path.join(s, k)):
                        args += ["--exclude", f"!{base}/{_glob_escape(k)}"]
        for ex in self.all_excludes():
            args += ["--exclude", os.path.expandvars(os.path.expanduser(ex))]
        if self.max_file_mb > 0:
            args += ["--exclude-larger-than", f"{int(self.max_file_mb)}M"]
        return args

    def all_excludes(self) -> list[str]:
        out = list(DEFAULT_EXCLUDES) if self.skip_caches else []
        out += [e for e in self.excludes if e.strip()]
        return out

    @classmethod
    def from_dict(cls, d: dict) -> "Plan":
        d = dict(d)
        sched = Schedule(**{k: v for k, v in d.pop("schedule", {}).items()
                            if k in Schedule.__dataclass_fields__})
        ret = Retention(**{k: v for k, v in d.pop("retention", {}).items()
                           if k in Retention.__dataclass_fields__})
        known = {k: v for k, v in d.items() if k in cls.__dataclass_fields__}
        plan = cls(**known)
        plan.schedule, plan.retention = sched, ret
        if not re.fullmatch(r"[0-9a-f]{8}", plan.id):
            # The id names systemd units, lock files and the rclone remote;
            # anything else in it is refused rather than escaped.
            plan.id = new_id()
        return plan


@dataclass
class Settings:
    language: str = "en"          # en (default) | tr
    theme: str = "dark"           # dark | light
    run_in_tray: bool = True      # keep running in the tray when closed
    notify: str = "errors"        # all | errors | never
    limit_upload_kib: int = 0     # 0 = unlimited
    limit_download_kib: int = 0
    check_interval_days: int = 30  # verify a sample of the data this often


class Store:
    """Loads and saves the configuration file.

    Nothing that was in the file is ever lost by saving: a file that cannot
    be read at all is moved aside (``load_error`` names the copy, for the UI
    to tell the user), and a single plan that cannot be understood is kept
    as it is and written back with the others."""

    def __init__(self) -> None:
        self.plans: list[Plan] = []
        self.settings = Settings()
        self.load_error = ""
        self._unparsed: list = []
        self.load()

    def load(self) -> None:
        self.load_error = ""
        self._unparsed = []
        data: dict = {}
        try:
            text = paths.CONFIG_FILE.read_text(encoding="utf-8")
        except FileNotFoundError:
            text = None
        except OSError as e:
            text = None
            self.load_error = str(e)
        if text is not None:
            try:
                data = json.loads(text)
                if not isinstance(data, dict):
                    raise ValueError("not an object")
            except ValueError:
                aside = paths.CONFIG_FILE.with_name(
                    f"config.json.broken-{time.strftime('%Y%m%d-%H%M%S')}")
                try:
                    paths.CONFIG_FILE.replace(aside)
                    self.load_error = str(aside)
                except OSError as e:
                    self.load_error = str(e)
                data = {}
        self.plans = []
        raw_plans = data.get("plans", [])
        for raw in raw_plans if isinstance(raw_plans, list) else []:
            try:
                plan = Plan.from_dict(raw)
                if not isinstance(plan.target, dict) or not isinstance(plan.sources, list):
                    raise TypeError("malformed plan")
                self.plans.append(plan)
            except Exception:  # noqa: BLE001 — keep it as it is, never drop it
                self._unparsed.append(raw)
        s = data.get("settings", {})
        try:
            self.settings = Settings(**{k: v for k, v in s.items()
                                        if k in Settings.__dataclass_fields__})
        except (AttributeError, TypeError):
            self.settings = Settings()

    def save(self) -> None:
        paths.ensure_dirs()
        data = {
            "version": 1,
            "settings": asdict(self.settings),
            "plans": [asdict(p) for p in self.plans] + list(self._unparsed),
        }
        paths.write_private(paths.CONFIG_FILE, json.dumps(data, indent=2, ensure_ascii=False))

    def get(self, plan_id: str) -> Plan | None:
        return next((p for p in self.plans if p.id == plan_id), None)

    def upsert(self, plan: Plan) -> None:
        for i, p in enumerate(self.plans):
            if p.id == plan.id:
                self.plans[i] = plan
                break
        else:
            self.plans.append(plan)
        self.save()

    def remove(self, plan_id: str) -> None:
        self.plans = [p for p in self.plans if p.id != plan_id]
        self.save()
