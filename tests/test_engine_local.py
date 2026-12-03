"""End-to-end with a real restic against a local folder: init, back up,
check the data on disk is encrypted, list, restore, wrong password, retention.

Skipped when restic is not installed. Uses a throw-away HOME, so it never
touches the real configuration, keyring or timers.

    python3 -m pytest tests/test_engine_local.py -v
    # or without pytest:
    python3 tests/test_engine_local.py
"""
import os
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def run_all() -> None:
    tmp = Path(tempfile.mkdtemp(prefix="maze-backup-test-"))
    try:
        os.environ.update(HOME=str(tmp / "home"), XDG_CONFIG_HOME=str(tmp / "cfg"),
                          XDG_STATE_HOME=str(tmp / "state"), XDG_CACHE_HOME=str(tmp / "cache"))
        sys.path.insert(0, str(ROOT))
        for m in [m for m in sys.modules if m.startswith("maze_backup")]:
            del sys.modules[m]
        from maze_backup import engine
        from maze_backup.config import Plan, Retention, Settings

        src = tmp / "home" / "Documents"
        (src / "sub").mkdir(parents=True)
        secret = "TOP-SECRET-MARKER-" + "x" * 40
        (src / "note.txt").write_text(secret)
        (src / "sub" / "data.bin").write_bytes(os.urandom(300_000))
        (tmp / "home" / ".cache").mkdir()
        (tmp / "home" / ".cache" / "junk").write_text("junk")
        dest = tmp / "usb"
        dest.mkdir()

        plan = Plan(name="test", sources=[str(src), str(tmp / "home" / ".cache")],
                    target={"type": "local", "folder": str(dest), "path": "MazeBackup/test"},
                    retention=Retention(daily=1, weekly=0, monthly=0, yearly=0))
        settings = Settings(check_interval_days=1)
        ctx = engine.Context(plan, "correct horse battery staple", settings)

        assert engine.probe(ctx) == "no-repo"
        engine.init(ctx)
        assert engine.probe(ctx) == "ok"

        events = []
        r = engine.run_plan(plan, settings, events.append, password=ctx.password)
        assert r["ok"], r
        assert r["summary"]["files_new"] >= 2
        assert any(e.get("type") == "phase" and e["phase"] == "check" for e in events)

        # nothing at the destination may contain the plaintext
        for f in (dest / "MazeBackup" / "test").rglob("*"):
            if f.is_file():
                assert secret.encode() not in f.read_bytes(), f"plaintext leaked into {f}"

        r2 = engine.run_plan(plan, settings, password=ctx.password)
        assert r2["ok"] and r2["summary"]["files_new"] == 0

        snaps = engine.snapshots(ctx)
        assert len(snaps) == 1, f"retention keep-daily=1 should leave one, got {len(snaps)}"

        nodes = []
        engine.list_files(ctx, snaps[0]["id"], nodes.append)
        paths = {n["path"] for n in nodes}
        assert str(src / "note.txt") in paths
        assert not any("junk" in p for p in paths), "cache excludes not applied"

        out = tmp / "restored"
        engine.restore(ctx, snaps[0]["id"], str(out), [str(src / "note.txt")], lambda e: None)
        restored = out / str(src / "note.txt").lstrip("/")
        assert restored.read_text() == secret
        assert not (out / str(src / "sub" / "data.bin").lstrip("/")).exists()

        bad = engine.Context(plan, "wrong password", settings)
        assert engine.probe(bad) == "wrong-password"
        r3 = engine.run_plan(plan, settings, password="wrong password")
        assert not r3["ok"] and r3["error"] == "wrong-password"

        hist = engine.history(plan.id)
        assert [e["kind"] for e in hist if e["kind"] == "backup"].count("backup") == 3
        print("engine end-to-end: all checks passed")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_engine_local():
    import pytest
    if not shutil.which("restic"):
        pytest.skip("restic not installed")
    run_all()


if __name__ == "__main__":
    if not shutil.which("restic"):
        print("restic not installed — skipped")
        sys.exit(0)
    run_all()
