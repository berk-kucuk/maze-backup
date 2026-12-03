"""Destinations: how each target type becomes a restic repository.

    local      USB stick / external disk, found by filesystem UUID so the
               backup follows the disk whatever it is mounted as. A plain
               folder (another internal disk, a NAS mount) has no UUID.
    rsyncnet   rsync.net over SFTP with a dedicated SSH key.
    sftp       any SSH server, same as rsync.net with a port.
    nextcloud  WebDAV through rclone; the app password stays in the keyring
               and reaches rclone only through its environment.
    gdrive     Google Drive through rclone with the drive.file scope: Maze
               Backup can see only the files it created itself.
"""

from __future__ import annotations

import json
import os
import re
import shlex
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

from . import paths, secrets
from .config import Plan


class TargetUnavailable(Exception):
    """The destination cannot be reached right now (disk unplugged…)."""


class CredentialsMissing(TargetUnavailable):
    """A password the destination needs is not stored. Unlike an unplugged
    disk this does not fix itself: it is reported, not skipped quietly."""


# ── local disks ──────────────────────────────────────────────────────────────

@dataclass
class Drive:
    device: str
    uuid: str
    label: str
    size: int
    fstype: str
    mountpoint: str
    removable: bool
    model: str

    @property
    def display(self) -> str:
        return self.label or self.model or Path(self.device).name


def _human(n: float) -> str:
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1000 or unit == "TB":
            return f"{n:.0f} {unit}" if unit in ("B", "KB") else f"{n:.1f} {unit}"
        n /= 1000
    return f"{n:.1f} TB"


human_size = _human


def list_drives(include_internal: bool = False) -> list[Drive]:
    """Filesystems on removable / hot-plugged disks (mounted or not)."""
    try:
        out = subprocess.run(
            ["lsblk", "-J", "-b", "-o",
             "PATH,UUID,LABEL,SIZE,FSTYPE,MOUNTPOINT,RM,HOTPLUG,TYPE,MODEL,TRAN"],
            capture_output=True, text=True, timeout=10).stdout
        tree = json.loads(out).get("blockdevices", [])
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return []

    drives: list[Drive] = []

    def walk(nodes, parent_removable=False, parent_model=""):
        for n in nodes:
            removable = bool(n.get("rm")) or bool(n.get("hotplug")) or \
                n.get("tran") == "usb" or parent_removable
            model = (n.get("model") or parent_model or "").strip()
            fs = n.get("fstype") or ""
            if n.get("uuid") and fs and fs not in ("swap", "crypto_LUKS", "LVM2_member") \
                    and (removable or include_internal):
                mp = n.get("mountpoint") or ""
                if mp not in ("/", "/boot", "/boot/efi", "/efi", "[SWAP]"):
                    drives.append(Drive(n.get("path", ""), n["uuid"], n.get("label") or "",
                                        int(n.get("size") or 0), fs, mp, removable, model))
            walk(n.get("children") or [], removable, model)

    walk(tree)
    return drives


def mountpoint_for(uuid: str) -> str:
    for d in list_drives(include_internal=True):
        if d.uuid == uuid:
            return d.mountpoint
    return ""


def drive_present(uuid: str) -> bool:
    return Path(f"/dev/disk/by-uuid/{uuid}").exists()


def mount(uuid: str) -> str:
    """Mount the filesystem through udisks (no root needed for removable
    disks) and return its mount point, or "" on failure."""
    if not re.fullmatch(r"[0-9A-Za-z-]+", uuid or ""):
        return ""
    try:
        subprocess.run(["udisksctl", "mount", "--no-user-interaction",
                        "-b", f"/dev/disk/by-uuid/{uuid}"],
                       capture_output=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        return ""
    return mountpoint_for(uuid)


def free_space(path: str) -> int:
    try:
        st = os.statvfs(path)
        return st.f_bavail * st.f_frsize
    except OSError:
        return 0


# ── SSH (rsync.net / SFTP) ───────────────────────────────────────────────────

def ssh_key_path(plan_id: str) -> Path:
    return paths.SSH_DIR / f"id_ed25519_{plan_id}"


def ensure_ssh_key(plan_id: str) -> Path:
    """A dedicated, passphrase-less ed25519 key per plan, so scheduled backups
    run unattended and the key can be revoked on the server on its own."""
    key = ssh_key_path(plan_id)
    if not key.exists():
        paths.ensure_dirs()
        subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "",
                        "-C", f"maze-backup-{plan_id}", "-f", str(key)],
                       check=True, capture_output=True, timeout=30)
    return key


def public_key(plan_id: str) -> str:
    try:
        return ssh_key_path(plan_id).with_suffix(".pub").read_text().strip()
    except OSError:
        return ""


def known_hosts_path(plan_id: str) -> Path:
    return paths.SSH_DIR / f"known_hosts_{plan_id}"


def host_key_pinned(plan: Plan) -> bool:
    try:
        return known_hosts_path(plan.id).stat().st_size > 0
    except OSError:
        return False


_KEY_TYPES = re.compile(r"(ssh-(ed25519|rsa|dss)|ecdsa-sha2-nistp\d+|sk-[a-z0-9@.-]+)")


def scan_host_key(plan: Plan) -> tuple[str, list[str], str]:
    """Ask the server for its host keys (nothing is trusted yet).

    Returns (known_hosts lines, fingerprints to show the user, error). The
    user compares the fingerprints with the ones their provider publishes
    before ``pin_host_key`` stores the lines."""
    try:
        host = _ssh_dest(plan).split("@", 1)[1]
    except ValueError as e:
        return "", [], str(e)
    port = int(plan.target.get("port") or 22)
    try:
        r = subprocess.run(["ssh-keyscan", "-T", "10", "-p", str(port), host],
                           capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired) as e:
        return "", [], str(e)
    lines = "".join(l + "\n" for l in r.stdout.splitlines()
                    if l.strip() and not l.startswith("#"))
    if not lines:
        return "", [], (r.stderr or "").strip() or "no host key received"
    try:
        f = subprocess.run(["ssh-keygen", "-l", "-E", "sha256", "-f", "-"], input=lines,
                           capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.TimeoutExpired) as e:
        return "", [], str(e)
    prints = []
    for l in f.stdout.splitlines():
        parts = l.split()          # bits  SHA256:…  host  (TYPE)
        if len(parts) >= 4:
            prints.append(f"{parts[1]}  {parts[-1].strip('()')}")
    return lines, prints, ""


def pin_host_key(plan: Plan, lines: str) -> None:
    """Store the host keys the user confirmed; from now on ssh accepts this
    server only if it presents one of them."""
    good = []
    for l in lines.splitlines():
        parts = l.split()
        if len(parts) >= 3 and _KEY_TYPES.fullmatch(parts[1]):
            good.append(" ".join(parts[:3]))
    if not good:
        raise ValueError("no usable host key")
    paths.ensure_dirs()
    paths.write_private(known_hosts_path(plan.id), "\n".join(good) + "\n")


def unpin_host_key(plan_id: str) -> None:
    known_hosts_path(plan_id).unlink(missing_ok=True)


def _ssh_opts(plan: Plan, batch: bool = True) -> list[str]:
    """ssh options for this plan. The server must present the host key the
    user confirmed when the backup was set up; an unknown or changed key is
    refused, never accepted on first sight. (Plans made before keys were
    pinned use the keys ssh already knows, still strictly.)"""
    t = plan.target
    opts = ["-i", str(ssh_key_path(plan.id)), "-o", "IdentitiesOnly=yes",
            "-o", "StrictHostKeyChecking=yes", "-o", "ServerAliveInterval=30"]
    if host_key_pinned(plan):
        kh = str(known_hosts_path(plan.id)).replace('"', "")
        opts += ["-o", f'UserKnownHostsFile="{kh}"', "-o", "GlobalKnownHostsFile=/dev/null",
                 "-o", "UpdateHostKeys=no"]
    if batch:
        opts += ["-o", "BatchMode=yes"]
    port = int(t.get("port") or 22)
    if port != 22:
        opts += ["-p", str(port)]
    return opts


def _ssh_dest(plan: Plan) -> str:
    t = plan.target
    user, host = t.get("user", "").strip(), t.get("host", "").strip()
    if not re.fullmatch(r"[A-Za-z0-9._-]+", user) or not re.fullmatch(r"[A-Za-z0-9.-]+", host):
        raise ValueError("invalid user or host")
    return f"{user}@{host}"


_APPEND_KEY = "dd of=.ssh/authorized_keys oflag=append conv=notrunc"


def install_ssh_key(plan: Plan, account_password: str) -> tuple[bool, str]:
    """Append the plan's public key to the server's authorized_keys, logging
    in once with the account password. The password reaches ssh through
    SSH_ASKPASS and an environment variable, never argv. rsync.net's
    restricted shell allows exactly this dd command; other servers run it
    too (after creating ~/.ssh, which rsync.net accounts already have).

    The password is only ever sent to a server whose host key the user has
    confirmed — never to whoever answers first."""
    if not host_key_pinned(plan):
        return False, "host key not verified"
    ensure_ssh_key(plan.id)
    pub = public_key(plan.id)
    base = ["ssh", *_ssh_opts(plan, batch=False),
            "-o", "PreferredAuthentications=keyboard-interactive,password",
            "-o", "PubkeyAuthentication=no", "-o", "NumberOfPasswordPrompts=1",
            _ssh_dest(plan)]
    askpass = paths.CONFIG_DIR / "askpass.sh"
    env = dict(os.environ, SSH_ASKPASS=str(askpass), SSH_ASKPASS_REQUIRE="force",
               MAZE_BACKUP_SSHPASS=account_password)
    env.setdefault("DISPLAY", ":0")
    err = ""
    try:
        paths.write_private(askpass, "#!/bin/sh\nprintf '%s\\n' \"$MAZE_BACKUP_SSHPASS\"\n")
        askpass.chmod(0o700)
        for remote_cmd in (_APPEND_KEY, f"mkdir -p .ssh && {_APPEND_KEY}"):
            try:
                r = subprocess.run([*base, remote_cmd], input=pub + "\n", text=True,
                                   capture_output=True, env=env, timeout=60)
            except (OSError, subprocess.TimeoutExpired) as e:
                return False, str(e)
            if r.returncode == 0:
                return True, ""
            err = (r.stderr or "").strip()
            if "Permission denied" in err:
                break       # wrong password: no point in a second try
    finally:
        try:
            askpass.unlink()
        except OSError:
            pass
    return False, err


def test_ssh(plan: Plan) -> tuple[bool, str]:
    try:
        r = subprocess.run(["ssh", *_ssh_opts(plan), _ssh_dest(plan), "ls -d ."],
                           capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired, ValueError) as e:
        return False, str(e)
    return r.returncode == 0, (r.stderr or "").strip()


# ── rclone (Nextcloud / Google Drive) ────────────────────────────────────────

def rclone_available() -> bool:
    return shutil.which("rclone") is not None


def obscure(secret: str) -> str:
    r = subprocess.run(["rclone", "obscure", "-"], input=secret, text=True,
                       capture_output=True, timeout=15, check=True)
    return r.stdout.strip()


def _rclone_env(plan: Plan) -> dict[str, str]:
    env = {"RCLONE_CONFIG": str(paths.RCLONE_CONF)}
    if plan.target_type == "nextcloud":
        pw = secrets.lookup(plan.id, "nextcloud")
        if pw is None:
            raise CredentialsMissing("nextcloud-password")
        env[f"RCLONE_CONFIG_{plan.rclone_remote.upper()}_PASS"] = obscure(pw)
    return env


def nextcloud_dav_url(server: str, user: str) -> str:
    server = server.strip().rstrip("/")
    if not server.startswith(("https://", "http://")):
        server = "https://" + server
    return f"{server}/remote.php/dav/files/{user}/"


def configure_nextcloud(plan: Plan, app_password: str) -> None:
    """Write the remote to Maze Backup's own rclone.conf WITHOUT the password;
    the password lives in the keyring and is handed over per run."""
    t = plan.target
    paths.ensure_dirs()
    if not paths.RCLONE_CONF.exists():
        paths.write_private(paths.RCLONE_CONF, "")
    subprocess.run(["rclone", "config", "create", "--non-interactive", plan.rclone_remote,
                    "webdav", f"url={nextcloud_dav_url(t['url'], t['user'])}",
                    "vendor=nextcloud", f"user={t['user']}"],
                   env=dict(os.environ, RCLONE_CONFIG=str(paths.RCLONE_CONF)),
                   capture_output=True, text=True, timeout=30, check=True)
    secrets.store(plan.id, "nextcloud", app_password, f"Maze Backup — Nextcloud ({plan.name})")


def gdrive_auth_command(plan: Plan) -> tuple[list[str], dict[str, str]]:
    """The command that opens the browser for Google sign-in and stores the
    token in Maze Backup's rclone.conf (run it as a QProcess)."""
    paths.ensure_dirs()
    if not paths.RCLONE_CONF.exists():
        paths.write_private(paths.RCLONE_CONF, "")
    cmd = ["rclone", "config", "create", plan.rclone_remote, "drive",
           "scope=drive.file", "config_is_local=true"]
    return cmd, {"RCLONE_CONFIG": str(paths.RCLONE_CONF)}


def rclone_remote_configured(plan: Plan) -> bool:
    try:
        r = subprocess.run(["rclone", "listremotes"], capture_output=True, text=True, timeout=10,
                           env=dict(os.environ, RCLONE_CONFIG=str(paths.RCLONE_CONF)))
    except (OSError, subprocess.TimeoutExpired):
        return False
    return f"{plan.rclone_remote}:" in r.stdout.split()


def remove_rclone_remote(plan: Plan) -> None:
    if not rclone_available():
        return
    try:
        subprocess.run(["rclone", "config", "delete", plan.rclone_remote],
                       capture_output=True, timeout=10,
                       env=dict(os.environ, RCLONE_CONFIG=str(paths.RCLONE_CONF)))
    except (OSError, subprocess.TimeoutExpired):
        pass


def test_rclone(plan: Plan) -> tuple[bool, str]:
    try:
        env = dict(os.environ, **_rclone_env(plan))
        r = subprocess.run(["rclone", "lsd", "--max-depth", "1", f"{plan.rclone_remote}:"],
                           capture_output=True, text=True, timeout=60, env=env)
    except (OSError, subprocess.TimeoutExpired, subprocess.CalledProcessError,
            TargetUnavailable) as e:
        return False, str(e)
    lines = (r.stderr or "").strip().splitlines()
    return r.returncode == 0, lines[-1] if lines else ""


# ── the repository ───────────────────────────────────────────────────────────

def _clean_rel(path: str) -> str:
    parts = [p for p in Path(path.strip()).parts if p not in ("/", "", ".", "..")]
    return "/".join(parts) or "MazeBackup"


def repository(plan: Plan, mount_if_needed: bool = True) -> tuple[str, list[str], dict[str, str]]:
    """(restic repository string, extra restic options, extra environment)."""
    t = plan.target
    kind = plan.target_type
    if kind == "local":
        uuid = t.get("uuid", "")
        if uuid:
            mp = mountpoint_for(uuid)
            if not mp and drive_present(uuid) and mount_if_needed:
                mp = mount(uuid)
            if not mp:
                raise TargetUnavailable("disk-missing")
            return str(Path(mp) / _clean_rel(t.get("path", ""))), [], {}
        folder = t.get("folder", "")
        if not folder or not Path(folder).is_dir():
            raise TargetUnavailable("folder-missing")
        return str(Path(folder) / _clean_rel(t.get("path", ""))), [], {}

    if kind in ("rsyncnet", "sftp"):
        dest = _ssh_dest(plan)
        rel = t.get("path", "").strip() or "maze-backup"
        # Absolute paths are kept as given; relative ones sit in the home dir.
        repo = f"sftp:{dest}:{rel}"
        # restic splits sftp.args like a shell: quote each word so a path
        # with spaces (a home folder like "/home/Ayşe Yılmaz") stays whole.
        args = " ".join(shlex.quote(a) for a in _ssh_opts(plan))
        # restic reads each -o value as one CSV field: quote it so commas
        # and quotes in it are taken literally.
        opt = f"sftp.args={args}"
        return repo, ["-o", '"' + opt.replace('"', '""') + '"'], {}

    if kind in ("nextcloud", "gdrive"):
        rel = _clean_rel(t.get("path", "") or "MazeBackup")
        return f"rclone:{plan.rclone_remote}:{rel}", [], _rclone_env(plan)

    raise ValueError(f"unknown target type {kind!r}")


def describe(plan: Plan) -> str:
    """Short human description of where the backup goes."""
    t = plan.target
    kind = plan.target_type
    if kind == "local":
        where = t.get("label") or t.get("folder") or "?"
        return f"{where} · /{_clean_rel(t.get('path', ''))}"
    if kind in ("rsyncnet", "sftp"):
        return f"{t.get('user', '')}@{t.get('host', '')}:{t.get('path', '') or 'maze-backup'}"
    if kind == "nextcloud":
        host = re.sub(r"^https?://", "", t.get("url", "")).rstrip("/")
        return f"{host} · /{_clean_rel(t.get('path', ''))}"
    if kind == "gdrive":
        return f"Google Drive · /{_clean_rel(t.get('path', ''))}"
    return kind
