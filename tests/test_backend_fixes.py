"""Regression tests for the backend review (each test reproduces one finding).

Runs in a throw-away home whose path contains a space, so paths with
spaces are exercised everywhere. Nothing touches the real configuration,
keyring entries or systemd timers (systemctl is stubbed where units are made).

    python3 tests/test_backend_fixes.py      (needs restic; ssh for #10)
"""
import json
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

if __name__ == "__main__" and len(sys.argv) == 1:
    tmp = tempfile.mkdtemp(prefix="maze backup fixes ")          # note the spaces
    try:
        env = dict(os.environ, HOME=tmp, XDG_CONFIG_HOME=tmp + "/my config",
                   XDG_STATE_HOME=tmp + "/state", XDG_CACHE_HOME=tmp + "/cache",
                   QT_QPA_PLATFORM="offscreen")
        sys.exit(subprocess.run([sys.executable, os.path.abspath(__file__), "child"], env=env,
                                timeout=600).returncode)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from maze_backup import engine, paths, schedule, targets  # noqa: E402
from maze_backup.config import Plan, Retention, Settings, Store  # noqa: E402

HOME = Path(os.environ["HOME"])
S = Settings(check_interval_days=0)
results: list[tuple[str, bool, str]] = []
paths.ensure_dirs()


def case(name):
    def wrap(fn):
        try:
            fn()
            results.append((name, True, ""))
        except AssertionError as e:
            results.append((name, False, str(e)))
        except Exception as e:  # noqa: BLE001
            results.append((name, False, f"{type(e).__name__}: {e}"))
        return fn
    return wrap


def local_plan(name: str, sources, **kw) -> Plan:
    dest = HOME / "usb"
    dest.mkdir(exist_ok=True)
    return Plan(name=name, sources=[str(s) for s in sources],
                target={"type": "local", "folder": str(dest), "path": f"MazeBackup/{name}"}, **kw)


HAS_RESTIC = bool(shutil.which("restic"))


@case("1 restore: file names with [ ] * ? are restored as named")
def _1():
    if not HAS_RESTIC:
        return
    src = HOME / "pics"
    src.mkdir()
    (src / "Tatil [1].jpg").write_text("A")
    (src / "Tatil 1.jpg").write_text("B")
    (src / "star*.txt").write_text("C")
    p = local_plan("brackets", [src], skip_hidden=False)
    ctx = engine.Context(p, "pw", S)
    engine.init(ctx)
    assert engine.run_plan(p, S, password="pw")["ok"]
    snap = engine.snapshots(ctx)[0]
    out = HOME / "restored1"
    engine.restore(ctx, snap["id"], str(out), [str(src / "Tatil [1].jpg"), str(src / "star*.txt")],
                   lambda e: None)
    got = sorted(x.name for x in (out / str(src).lstrip("/")).iterdir())
    assert got == ["Tatil [1].jpg", "star*.txt"], f"restored {got}"


@case("2 ssh: host key must be pinned and checked (no accept-new)")
def _2():
    p = Plan(id="00ab12cd", target={"type": "rsyncnet", "user": "zh1", "host": "zh1.rsync.net",
                                     "path": "MazeBackup/x"})
    opts = targets._ssh_opts(p)
    joined = " ".join(opts)
    assert "accept-new" not in joined, "first contact is trusted blindly (accept-new)"
    assert "StrictHostKeyChecking=yes" in joined
    ok, err = targets.install_ssh_key(p, "secret")
    assert not ok and "host key" in err.lower(), f"password sent without a verified host key: {ok} {err}"


@case("3 config: an unreadable config.json is kept, never overwritten")
def _3():
    paths.write_private(paths.CONFIG_FILE, '{"plans": [ {"id": "aaaaaaaa", "name": "Keep me"} ')  # broken
    st = Store()
    st.settings.theme = "light"
    st.save()
    broken = list(paths.CONFIG_DIR.glob("config.json.broken-*"))
    assert broken, "the unreadable file was not kept aside"
    assert "Keep me" in broken[0].read_text(), "kept copy lost the plans"
    assert st.load_error, "the load error is not reported"
    paths.CONFIG_FILE.unlink()
    for b in broken:
        b.unlink()


@case("3b config: a plan that cannot be parsed survives a save")
def _3b():
    good = {"id": "bbbbbbbb", "name": "Good", "target": {"type": "local", "folder": "/x"}}
    bad = {"id": "cccccccc", "name": "Bad", "schedule": "not-a-dict"}
    paths.write_private(paths.CONFIG_FILE, json.dumps({"plans": [good, bad]}))
    st = Store()
    st.save()
    names = [x.get("name") for x in json.loads(paths.CONFIG_FILE.read_text())["plans"]]
    assert "Bad" in names, f"unparsed plan dropped on save: {names}"
    paths.CONFIG_FILE.unlink()


@case("4 nextcloud: a missing password is a recorded failure, not 'disk unplugged'")
def _4():
    p = Plan(name="NC", sources=[str(HOME)],
             target={"type": "nextcloud", "url": "https://cloud.example.invalid", "user": "u",
                     "path": "MazeBackup/x"})
    r = engine.run_plan(p, S, password="pw", trigger="timer")
    assert not r.get("unavailable"), "treated like an unplugged disk"
    assert r.get("error") == "nextcloud-password", r
    assert engine.last(p.id) is not None, "a timer run with a missing password left no trace"


@case("5 schedule: 'not on battery' is checked at every run (service), not on the timer")
def _5():
    calls = []
    orig = schedule._systemctl
    schedule._systemctl = lambda *a: calls.append(a) or True
    try:
        p = Plan(id="0123abcd", name="AC", schedule=__import__("maze_backup.config", fromlist=["Schedule"])
                 .Schedule(mode="daily", time="20:00", on_ac_only=True))
        schedule.apply(p)
        timer = (schedule.UNIT_DIR / schedule.timer_name(p.id)).read_text()
        dropin = schedule.UNIT_DIR / f"maze-backup@{p.id}.service.d" / "power.conf"
        assert "ConditionACPower" not in timer, "condition sits on the timer"
        assert dropin.exists() and "ConditionACPower=true" in dropin.read_text(), "no per-run condition"
        p.schedule.on_ac_only = False
        schedule.apply(p)
        assert not dropin.exists(), "condition left behind after turning it off"
        schedule.remove(p.id)
    finally:
        schedule._systemctl = orig


@case("6 schedule: a timer that could not be set up is reported")
def _6():
    orig = schedule._systemctl
    schedule._systemctl = lambda *a: False
    try:
        p = Plan(id="0badf00d", name="T")
        assert schedule.apply(p) is False
        assert schedule.last_error(p.id), "the failure is not kept for the UI to show"
    finally:
        schedule._systemctl = orig
        schedule.remove(p.id)


@case("7 filters: a project folder chosen directly keeps its .git; home skips hidden")
def _7():
    proj = HOME / "Projects" / "site"
    (proj / ".git").mkdir(parents=True)
    (proj / ".git" / "config").write_text("x")
    (proj / "index.html").write_text("x")
    (HOME / ".cache").mkdir(exist_ok=True)
    p = Plan(sources=[str(proj), str(HOME)])
    args = p.filter_args([str(proj), str(HOME)])
    pats = [args[i + 1] for i, a in enumerate(args) if a == "--exclude"]
    assert not any(x.startswith(str(proj)) and x.endswith("/.*") for x in pats), \
        f"hidden rule applied to a directly chosen project folder: {pats}"
    assert any(x.endswith("/.*") and x.startswith(str(HOME).replace(" ", " ")) for x in pats), \
        "hidden rule missing for the home folder"


@case("8 retention: changing the folders does not leave old versions unthinned")
def _8():
    if not HAS_RESTIC:
        return
    a = HOME / "a"
    b = HOME / "b"
    a.mkdir()
    b.mkdir()
    (a / "f").write_text("1")
    (b / "g").write_text("2")
    p = local_plan("groups", [a], retention=Retention(1, 0, 0, 0), skip_hidden=False)
    ctx = engine.Context(p, "pw", S)
    engine.init(ctx)
    assert engine.run_plan(p, S, password="pw")["ok"]
    p.sources = [str(a), str(b)]                      # the user adds a folder
    assert engine.run_plan(p, S, password="pw")["ok"]
    n = len(engine.snapshots(ctx))
    assert n == 1, f"{n} versions kept with 'keep 1 daily' after changing folders"


@case("9 versions: sorted by real time, not by the time text")
def _9():
    snaps = [{"id": "a", "time": "2026-10-25T01:30:00.000000000+03:00"},   # 22:30 UTC
             {"id": "b", "time": "2026-10-25T01:10:00.000000000+02:00"}]   # 23:10 UTC (newer)
    assert [s["id"] for s in engine.sort_snapshots(snaps)] == ["b", "a"]


@case("10 sftp: an ssh key path with spaces reaches ssh whole")
def _10():
    p = Plan(id="1a2b3c4d", target={"type": "sftp", "user": "u", "host": "127.0.0.1", "port": 1,
                                     "path": "MazeBackup/x"})
    targets.pin_host_key(p, "127.0.0.1 ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIHnS9v7I2tZ7aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa\n")
    _repo, opts, _env = targets.repository(p)
    import csv
    value = next(csv.reader([opts[1]]))[0].split("=", 1)[1]     # restic reads -o as CSV
    key = str(targets.ssh_key_path(p.id))
    assert " " in key, "test setup: the key path should contain a space"
    assert key in shlex.split(value), f"key path split apart: {shlex.split(value)}"
    if HAS_RESTIC and shutil.which("ssh"):
        r = subprocess.run(["restic", "-r", _repo, *opts, "snapshots"], capture_output=True, text=True,
                           env=dict(os.environ, RESTIC_PASSWORD="x"), timeout=60)
        assert f"Identity file {key} not accessible" in r.stderr or "Connection refused" in r.stderr, \
            r.stderr[-400:]
        assert f"Identity file {key.split(' ')[0]} not accessible" not in r.stderr, "ssh got half a path"


@case("10b schedule: launcher paths with spaces are quoted in ExecStart")
def _10b():
    line = schedule.exec_start()
    assert line.count('"') >= 2 or " " not in line.split(" --run")[0], line


failed = [r for r in results if not r[1]]
for name, ok, why in results:
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else f"\n     → {why}"))
print(f"{len(results) - len(failed)}/{len(results)} passed")
sys.exit(1 if failed else 0)
