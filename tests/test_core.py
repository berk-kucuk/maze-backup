"""Unit checks that need neither restic nor a display."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from maze_backup import engine, schedule, targets  # noqa: E402
from maze_backup.config import Plan, Schedule  # noqa: E402


def test_classify():
    assert engine.classify("Fatal: wrong password or no key found") == "wrong-password"
    assert engine.classify("Is there a repository at the following location?") == "no-repo"
    assert engine.classify("unable to create lock: repository is already locked by PID") == "locked"
    assert engine.classify("ssh: Permission denied (publickey).") == "auth"
    assert engine.classify("write: no space left on device") == "disk-full"
    assert engine.classify("dial tcp: lookup x: no such host") == "unreachable"


def test_on_calendar():
    p = Plan(schedule=Schedule(mode="daily", time="7:05"))
    assert schedule.on_calendar(p) == "*-*-* 07:05:00"
    p.schedule = Schedule(mode="weekly", time="20:00", weekday=6)
    assert schedule.on_calendar(p) == "Sun *-*-* 20:00:00"
    p.schedule = Schedule(mode="manual")
    assert schedule.on_calendar(p) is None


def test_plan_id_sanitised():
    p = Plan.from_dict({"id": "../../etc", "name": "x"})
    assert len(p.id) == 8 and p.id.isalnum()


def test_ssh_dest_rejects_injection():
    p = Plan(target={"type": "sftp", "user": "a;rm -rf ~", "host": "h"})
    try:
        targets._ssh_dest(p)
    except ValueError:
        pass
    else:
        raise AssertionError("bad user accepted")
    p = Plan(target={"type": "sftp", "user": "zh1", "host": "-oProxyCommand=x"})
    try:
        targets._ssh_dest(p)
    except ValueError:
        pass
    else:
        raise AssertionError("option-like host accepted")


def test_repo_strings(tmp_path):
    p = Plan(id="abcdef01", target={"type": "rsyncnet", "user": "zh1", "host": "zh1.rsync.net",
                                     "path": "maze-backup"})
    repo, opts, _ = targets.repository(p)
    assert repo == "sftp:zh1@zh1.rsync.net:maze-backup"
    assert opts[0] == "-o" and opts[1].startswith('"sftp.args=-i ')   # one CSV field
    p = Plan(target={"type": "local", "folder": str(tmp_path), "path": "../../escape"})
    repo, _, _ = targets.repository(p)
    assert repo == str(tmp_path / "escape")
    p = Plan(id="abcdef01", target={"type": "gdrive", "path": "MazeBackup"})
    repo, _, env = targets.repository(p)
    assert repo == "rclone:mazebackup_abcdef01:MazeBackup" and "RCLONE_CONFIG" in env


def test_local_disk_missing():
    p = Plan(target={"type": "local", "uuid": "0000-NOPE"})
    try:
        targets.repository(p, mount_if_needed=False)
    except targets.TargetUnavailable as e:
        assert str(e) == "disk-missing"
    else:
        raise AssertionError


def test_password_strength():
    from maze_backup.gui.wizard import generate_password, password_strength
    assert password_strength("") == 0
    assert password_strength("aaaaaaaa") <= 1
    assert password_strength(generate_password()) == 4


if __name__ == "__main__":
    import tempfile
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            if "tmp_path" in fn.__code__.co_varnames:
                fn(Path(tempfile.mkdtemp()))
            else:
                fn()
            print("ok ", name)
