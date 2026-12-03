"""The backup engine: restic driven as a subprocess with JSON output.

The same code serves the GUI (in a worker thread), the systemd timer
(``maze-backup --run PLAN``) and the tray's on-connect trigger. Encryption,
deduplication and integrity checks are restic's; this module never touches
key material beyond handing the repository password to restic through its
environment, which only processes of the same user can read.
"""

from __future__ import annotations

import fcntl
import json
import os
import shutil
import signal
import socket
import subprocess
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from . import paths, secrets, targets
from .config import Plan, Settings, _glob_escape

Emit = Callable[[dict], None]

RESTIC_TAG = "maze-backup"
PRUNE_EVERY = 7 * 86400


def restic_path() -> str | None:
    return shutil.which("restic")


def tool_versions() -> dict[str, str]:
    out = {}
    for tool, args in (("restic", ["version"]), ("rclone", ["version"])):
        exe = shutil.which(tool)
        if not exe:
            out[tool] = ""
            continue
        try:
            first = subprocess.run([exe, *args], capture_output=True, text=True,
                                   timeout=10).stdout.splitlines()[0]
            out[tool] = first.split()[1].lstrip("v")
        except (OSError, IndexError, subprocess.TimeoutExpired):
            out[tool] = "?"
    return out


# ── errors ───────────────────────────────────────────────────────────────────

class BackupError(Exception):
    def __init__(self, code: str, detail: str = ""):
        super().__init__(code)
        self.code = code
        self.detail = detail


def classify(stderr: str) -> str:
    s = stderr.lower()
    if "wrong password" in s or "no key found" in s:
        return "wrong-password"
    if "is there a repository at the following location" in s or \
            "unable to open config file" in s or "repository does not exist" in s:
        return "no-repo"
    if "repository is already locked" in s:
        return "locked"
    if "permission denied (publickey" in s or "authentication failed" in s or \
            "401 unauthorized" in s or "403 forbidden" in s or "couldn't fetch token" in s:
        return "auth"
    if "no space left" in s or "quota" in s or "507 insufficient storage" in s:
        return "disk-full"
    if "no such host" in s or "connection refused" in s or "network is unreachable" in s or \
            "timeout" in s or "connection reset" in s or "could not resolve" in s:
        return "unreachable"
    if "executable file not found" in s and "rclone" in s:
        return "missing-rclone"
    return "failed"


# ── locking & history ────────────────────────────────────────────────────────

class PlanBusy(Exception):
    pass


class PlanLock:
    """One operation per plan at a time, across the GUI, the tray and the
    systemd timer (an advisory flock, released if the process dies)."""

    def __init__(self, plan_id: str):
        paths.ensure_dirs()
        self.path = paths.LOCK_DIR / f"{plan_id}.lock"
        self.fd: int | None = None

    def __enter__(self):
        self.fd = os.open(self.path, os.O_RDWR | os.O_CREAT, 0o600)
        try:
            fcntl.flock(self.fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            os.close(self.fd)
            self.fd = None
            raise PlanBusy()
        return self

    def __exit__(self, *exc):
        if self.fd is not None:
            fcntl.flock(self.fd, fcntl.LOCK_UN)
            os.close(self.fd)
            self.fd = None


def is_running(plan_id: str) -> bool:
    try:
        with PlanLock(plan_id):
            return False
    except PlanBusy:
        return True


def record(entry: dict) -> None:
    paths.ensure_dirs()
    entry.setdefault("ts", time.time())
    fd = os.open(paths.HISTORY_FILE, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
    with os.fdopen(fd, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(entry, ensure_ascii=False) + "\n")


def history(plan_id: str | None = None, limit: int = 500) -> list[dict]:
    """Newest first."""
    try:
        lines = paths.HISTORY_FILE.read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    out = []
    for line in reversed(lines):
        try:
            e = json.loads(line)
        except ValueError:
            continue
        if plan_id is None or e.get("plan") == plan_id:
            out.append(e)
            if len(out) >= limit:
                break
    return out


def last(plan_id: str, kind: str = "backup", ok_only: bool = False) -> dict | None:
    for e in history(plan_id, limit=5000):
        if e.get("kind") == kind and (e.get("ok") or not ok_only):
            return e
    return None


# ── running restic ───────────────────────────────────────────────────────────

@dataclass
class Context:
    plan: Plan
    password: str
    settings: Settings = field(default_factory=Settings)
    cancel: threading.Event = field(default_factory=threading.Event)
    proc: subprocess.Popen | None = None

    def stop(self) -> None:
        """Stop the running restic and everything it started. restic runs
        in its own process group (start_new_session), and its children — the
        ssh of an SFTP target, rclone — are in it too: SIGINT goes to the whole
        group (restic releases its repository lock on SIGINT), and whatever
        has not exited a few seconds later is killed, so nothing is left
        hanging on a server that does not answer."""
        self.cancel.set()
        p = self.proc
        if p and p.poll() is None:
            # restic starts ssh in a process group of its own (so a Ctrl-C does
            # not cut the connection mid-write), so the group signal misses it:
            # note every descendant now, before restic exits and they are
            # re-parented, and end them too.
            kids = _descendants(p.pid)
            _signal_group(p.pid, signal.SIGINT)
            threading.Timer(2.0, _signal_pids, (kids, signal.SIGTERM)).start()
            threading.Timer(5.0, _signal_group, (p.pid, signal.SIGKILL)).start()
            threading.Timer(5.0, _signal_pids, (kids, signal.SIGKILL)).start()


def _signal_group(pgid: int, sig: int) -> None:
    try:
        os.killpg(pgid, sig)
    except (ProcessLookupError, PermissionError, OSError):
        pass


def _descendants(pid: int) -> list[int]:
    """All processes below ``pid`` (from /proc), children first-level down."""
    parent: dict[int, int] = {}
    for d in os.listdir("/proc"):
        if not d.isdigit():
            continue
        try:
            with open(f"/proc/{d}/stat", "rb") as fh:
                stat = fh.read().decode(errors="replace")
            ppid = int(stat.rsplit(")", 1)[1].split()[1])
        except (OSError, ValueError, IndexError):
            continue
        parent[int(d)] = ppid
    out, frontier = [], [pid]
    while frontier:
        cur = frontier.pop()
        kids = [c for c, pp in parent.items() if pp == cur]
        out += kids
        frontier += kids
    return out


def _signal_pids(pids: list[int], sig: int) -> None:
    me = os.getuid()
    for pid in pids:
        try:
            if os.stat(f"/proc/{pid}").st_uid != me:
                continue
            os.kill(pid, sig)
        except (ProcessLookupError, PermissionError, FileNotFoundError, OSError):
            pass


def _command(ctx: Context, args: list[str]) -> tuple[list[str], dict[str, str]]:
    exe = restic_path()
    if not exe:
        raise BackupError("missing-restic")
    repo, extra, extra_env = targets.repository(ctx.plan)
    env = dict(os.environ)
    env.update(extra_env)
    env.update({
        "RESTIC_REPOSITORY": repo,
        "RESTIC_PASSWORD": ctx.password,
        "RESTIC_CACHE_DIR": str(paths.RESTIC_CACHE),
    })
    for k in ("RESTIC_PASSWORD_FILE", "RESTIC_PASSWORD_COMMAND", "RESTIC_REPOSITORY_FILE"):
        env.pop(k, None)
    cmd = [exe, *extra]
    s = ctx.settings
    if s.limit_upload_kib > 0:
        cmd += ["--limit-upload", str(s.limit_upload_kib)]
    if s.limit_download_kib > 0:
        cmd += ["--limit-download", str(s.limit_download_kib)]
    return [*cmd, *args], env


def run(ctx: Context, args: list[str], on_json: Callable[[dict], None] | None = None,
        on_line: Callable[[str], None] | None = None) -> tuple[int, str, str]:
    """Run restic; stream stdout lines (parsed as JSON when ``on_json``)."""
    cmd, env = _command(ctx, args)
    if ctx.cancel.is_set():
        raise BackupError("cancelled")
    proc = subprocess.Popen(cmd, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                            stdin=subprocess.DEVNULL, text=True, bufsize=1,
                            start_new_session=True)
    ctx.proc = proc
    err_chunks: list[str] = []

    def pump_err():
        for line in proc.stderr:
            err_chunks.append(line)
            if on_line:
                on_line(line.rstrip("\n"))

    t = threading.Thread(target=pump_err, daemon=True)
    t.start()
    out_lines: list[str] = []
    for line in proc.stdout:
        if on_json:
            try:
                on_json(json.loads(line))
                continue
            except ValueError:
                pass
        out_lines.append(line)
    rc = proc.wait()
    t.join(timeout=5)
    ctx.proc = None
    stderr = "".join(err_chunks)
    if ctx.cancel.is_set():
        _signal_group(proc.pid, signal.SIGTERM)    # children that outlived restic
        raise BackupError("cancelled")
    return rc, "".join(out_lines), stderr


def run_checked(ctx: Context, args: list[str], **kw) -> str:
    rc, out, err = run(ctx, args, **kw)
    if rc != 0:
        raise BackupError(classify(err), err.strip()[-2000:])
    return out


def run_unlocking(ctx: Context, args: list[str], **kw) -> tuple[int, str, str]:
    """Run; if a stale lock blocks it, remove stale locks once and retry."""
    rc, out, err = run(ctx, args, **kw)
    if rc != 0 and classify(err) == "locked":
        run(ctx, ["unlock"])
        rc, out, err = run(ctx, args, **kw)
    return rc, out, err


# ── operations ───────────────────────────────────────────────────────────────

def probe(ctx: Context) -> str:
    """'ok' (repository there, password right), 'no-repo', 'wrong-password'
    or another error code."""
    rc, _out, err = run(ctx, ["cat", "config"])
    if rc == 0:
        return "ok"
    if rc == 10:
        return "no-repo"
    if rc == 12:
        return "wrong-password"
    return classify(err)


def init(ctx: Context) -> None:
    if ctx.plan.target_type == "local":
        repo, _, _ = targets.repository(ctx.plan)
        Path(repo).parent.mkdir(parents=True, exist_ok=True)
    run_checked(ctx, ["init"])


def own_tag(plan: Plan) -> str | None:
    """The tag every snapshot of a backup carries. Restore-only entries show
    every snapshot in the repository (it may come from any computer)."""
    return None if plan.restore_only else f"plan-{plan.id}"


def snapshot_time(snap: dict) -> float:
    """A snapshot's time as a UNIX timestamp. restic writes RFC 3339 with
    nanoseconds and the local UTC offset of the machine that made it."""
    from datetime import datetime
    t = snap.get("time", "")
    try:
        base, _, rest = t.partition(".")
        tz = ""
        for sep in ("+", "-", "Z"):
            if sep in rest:
                tz = rest[rest.index(sep):]
                break
        if not rest and len(base) > 19:            # no fraction: offset follows the seconds
            base, tz = base[:19], base[19:]
        tz = "+00:00" if tz == "Z" else tz
        return datetime.fromisoformat(base + tz).timestamp()
    except ValueError:
        return 0.0


def sort_snapshots(snaps: list[dict]) -> list[dict]:
    """Newest first, by real time — the time text alone sorts wrongly across
    UTC offsets (a daylight-saving change, another computer's time zone)."""
    return sorted(snaps, key=snapshot_time, reverse=True)


def snapshots(ctx: Context) -> list[dict]:
    args = ["snapshots", "--json", "--no-lock"]
    tag = own_tag(ctx.plan)
    if tag:
        args += ["--tag", tag]
    out = run_checked(ctx, args)
    try:
        snaps = json.loads(out or "[]") or []
    except ValueError:
        snaps = []
    return sort_snapshots(snaps)


def list_files(ctx: Context, snapshot_id: str, on_node: Callable[[dict], None]) -> None:
    def handle(obj: dict):
        if obj.get("struct_type") == "node" or obj.get("message_type") == "node":
            on_node(obj)
    rc, _out, err = run(ctx, ["ls", "--json", "--no-lock", snapshot_id], on_json=handle)
    if rc != 0:
        raise BackupError(classify(err), err.strip()[-2000:])


def repo_stats(ctx: Context) -> dict:
    out = run_checked(ctx, ["stats", "--json", "--no-lock", "--mode", "raw-data"])
    try:
        return json.loads(out)
    except ValueError:
        return {}


def _expand(p: str) -> str:
    return os.path.expandvars(os.path.expanduser(p))


def _backup_args(plan: Plan, dry_run: bool = False) -> tuple[list[str], list[str]]:
    """The restic backup command line for ``plan`` (and the missing sources)."""
    sources = [s for s in (_expand(x) for x in plan.sources) if os.path.exists(s)]
    missing = [s for s in plan.sources if not os.path.exists(_expand(s))]
    if not sources:
        raise BackupError("no-sources")
    args = ["backup", "--json", "--exclude-caches",
            "--host", socket.gethostname(),
            "--tag", RESTIC_TAG, "--tag", f"plan-{plan.id}"]
    if dry_run:
        args.append("--dry-run")
    args += plan.filter_args(sources)
    args += ["--", *sources]
    return args, missing


def preview(ctx: Context, emit: Emit | None = None) -> dict:
    """What a backup with the current filters would take — restic walks
    the folders with --dry-run and writes nothing."""
    args, missing = _backup_args(ctx.plan, dry_run=True)
    summary: dict = {}

    def handle(obj: dict):
        if obj.get("message_type") == "summary":
            summary.update(obj)
        elif obj.get("message_type") == "status" and emit:
            emit({"type": "progress", **obj})

    rc, _out, err = run(ctx, args, on_json=handle)
    if rc not in (0, 3):
        raise BackupError(classify(err), err.strip()[-2000:])
    summary["missing_sources"] = missing
    return summary


def backup(ctx: Context, emit: Emit) -> dict:
    plan = ctx.plan
    args, missing = _backup_args(plan)

    summary: dict = {}
    errors: list[str] = []

    def handle(obj: dict):
        t = obj.get("message_type")
        if t == "status":
            emit({"type": "progress", **obj})
        elif t == "summary":
            summary.update(obj)
        elif t == "error":
            msg = (obj.get("error") or {}).get("message", "")
            item = obj.get("item", "")
            errors.append(f"{item}: {msg}" if item else msg)

    rc, _out, err = run_unlocking(ctx, args, on_json=handle)
    if rc not in (0, 3):
        raise BackupError(classify(err), err.strip()[-2000:])
    summary["partial"] = rc == 3
    summary["unreadable"] = errors[:50]
    summary["missing_sources"] = missing
    return summary


def forget(ctx: Context, prune: bool) -> None:
    r = ctx.plan.retention
    if r.is_unlimited():
        return
    # One group per backup (its tags): grouping by host and paths made every
    # change of folders or of the computer's name start a new group, and the
    # old groups then each kept a full set of versions for ever.
    args = ["forget", "--tag", f"plan-{ctx.plan.id}", "--group-by", "tags"]
    for flag, n in (("--keep-daily", r.daily), ("--keep-weekly", r.weekly),
                    ("--keep-monthly", r.monthly), ("--keep-yearly", r.yearly)):
        if n > 0:
            args += [flag, str(n)]
    # Always keep the newest snapshot, whatever the policy says.
    args += ["--keep-last", "1"]
    if prune:
        args.append("--prune")
    rc, _o, err = run_unlocking(ctx, args)
    if rc != 0:
        raise BackupError(classify(err), err.strip()[-2000:])


def check(ctx: Context, subset: str = "2%") -> None:
    args = ["check"]
    if subset:
        args.append(f"--read-data-subset={subset}")
    rc, _o, err = run_unlocking(ctx, args)
    if rc != 0:
        raise BackupError("check-failed" if classify(err) == "failed" else classify(err),
                          err.strip()[-2000:])


def restore(ctx: Context, snapshot_id: str, target_dir: str, includes: list[str],
            emit: Emit) -> dict:
    args = ["restore", snapshot_id, "--target", target_dir, "--json"]
    for inc in includes:
        # literal paths: restic reads --include as a pattern, so "Photo [1].jpg"
        # would otherwise match "Photo 1.jpg" instead
        args += ["--include", _glob_escape(inc)]
    summary: dict = {}

    def handle(obj: dict):
        t = obj.get("message_type")
        if t == "status":
            emit({"type": "progress", **obj})
        elif t == "summary":
            summary.update(obj)

    rc, _o, err = run(ctx, args, on_json=handle)
    if rc != 0:
        raise BackupError(classify(err), err.strip()[-2000:])
    return summary


def mount_command(ctx: Context, mountpoint: str) -> tuple[list[str], dict[str, str]]:
    """``restic mount``: the backup as a read-only folder on this computer.
    Nothing is downloaded up front — each file is fetched and decrypted here
    when it is opened. Runs in the foreground until unmounted."""
    Path(mountpoint).mkdir(parents=True, exist_ok=True)
    tag = own_tag(ctx.plan)
    return _command(ctx, ["mount", "--no-lock", *(["--tag", tag] if tag else []), mountpoint])


def unmount(mountpoint: str) -> None:
    for cmd in (["fusermount3", "-u", mountpoint], ["fusermount", "-u", mountpoint],
                ["umount", mountpoint]):
        if shutil.which(cmd[0]):
            try:
                if subprocess.run(cmd, capture_output=True, timeout=15).returncode == 0:
                    return
            except (OSError, subprocess.TimeoutExpired):
                pass


def mount_available() -> bool:
    return bool(shutil.which("fusermount3") or shutil.which("fusermount")) and \
        Path("/dev/fuse").exists()


# ── the full backup run ──────────────────────────────────────────────────────

def password_for(plan: Plan) -> str:
    pw = secrets.repo_password(plan.id)
    if pw is None:
        raise BackupError("need-password")
    return pw


def run_plan(plan: Plan, settings: Settings, emit: Emit | None = None,
             ctx_holder: list | None = None, trigger: str = "manual",
             password: str | None = None) -> dict:
    """Back up, apply the retention policy, prune and verify when due, and
    record the outcome. Returns the history entry."""
    emit = emit or (lambda _e: None)
    started = time.time()
    entry: dict = {"plan": plan.id, "name": plan.name, "kind": "backup",
                   "trigger": trigger, "ok": False}
    try:
        with PlanLock(plan.id):
            ctx = Context(plan, password or password_for(plan), settings)
            if ctx_holder is not None:
                ctx_holder.append(ctx)
            emit({"type": "phase", "phase": "connect"})
            emit({"type": "phase", "phase": "backup"})
            summary = backup(ctx, emit)
            entry["summary"] = {k: summary.get(k) for k in (
                "files_new", "files_changed", "files_unmodified", "data_added",
                "data_added_packed", "total_files_processed", "total_bytes_processed",
                "snapshot_id", "partial", "unreadable", "missing_sources")}
            entry["ok"] = True

            last_prune = last(plan.id, "prune", ok_only=True)
            due_prune = not last_prune or started - last_prune["ts"] > PRUNE_EVERY
            emit({"type": "phase", "phase": "prune" if due_prune else "forget"})
            try:
                forget(ctx, prune=due_prune)
                if due_prune and not plan.retention.is_unlimited():
                    record({"plan": plan.id, "name": plan.name, "kind": "prune", "ok": True})
            except BackupError as e:
                entry["warning"] = f"forget: {e.code}"

            interval = max(settings.check_interval_days, 0) * 86400
            last_check = last(plan.id, "check", ok_only=True)
            if interval and (not last_check or started - last_check["ts"] > interval):
                emit({"type": "phase", "phase": "check"})
                try:
                    check(ctx, "1%")
                    record({"plan": plan.id, "name": plan.name, "kind": "check", "ok": True,
                            "trigger": "auto"})
                except BackupError as e:
                    record({"plan": plan.id, "name": plan.name, "kind": "check", "ok": False,
                            "error": e.code, "detail": e.detail, "trigger": "auto"})
                    entry["warning"] = f"check: {e.code}"
    except PlanBusy:
        return {"ok": False, "error": "busy", "plan": plan.id}
    except targets.CredentialsMissing as e:
        # a missing password is not an unplugged disk: record it and let the
        # caller notify, even for a scheduled run
        entry["error"] = str(e)
    except targets.TargetUnavailable as e:
        entry["error"] = str(e)
        entry["unavailable"] = True
    except BackupError as e:
        entry["error"], entry["detail"] = e.code, e.detail
    except (OSError, ValueError, subprocess.SubprocessError) as e:
        entry["error"], entry["detail"] = "failed", str(e)
    entry["duration"] = round(time.time() - started, 1)
    # A scheduled run that finds the disk unplugged is not a failure worth
    # a red mark; it is retried when the disk shows up.
    if not (entry.get("unavailable") and trigger == "timer"):
        record(entry)
    emit({"type": "done", **entry})
    return entry
