"""Backup filters, checked against a real restic backup.

A home folder with keys, caches, browser data, dotfiles, a project with its
own .git and a large file is backed up with the default filters; the
snapshot must hold exactly what the rules promise:

  kept     ~/.ssh, ~/.gnupg (default exceptions), ordinary folders,
           hidden items deeper down (a project's .git)
  skipped  every other hidden item directly in the home folder (.cache, .mozilla,
           .bashrc …), files over the size limit
and with "skip hidden" turned off, the hidden items come back.

    python3 tests/test_filters.py        (needs restic)
"""
import os
import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


def make_home(h: Path):
    for rel, size in {
        ".ssh/id_ed25519": 400, ".gnupg/pubring.kbx": 300, ".cache/thumbs/a.png": 5000,
        ".mozilla/firefox/x/places.sqlite": 9000, ".config/app/settings.ini": 100,
        ".bashrc": 50, "Documents/thesis.odt": 2000, "Documents/project/.git/config": 80,
        "Documents/project/main.py": 120, "Videos/big.mkv": 3_000_000,
    }.items():
        p = h / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(os.urandom(size))


def snapshot_paths(engine, ctx) -> set[str]:
    snap = engine.snapshots(ctx)[0]
    nodes = []
    engine.list_files(ctx, snap["id"], nodes.append)
    return {n["path"] for n in nodes}


def main():
    if not shutil.which("restic"):
        print("restic not installed — skipped")
        return
    tmp = Path(tempfile.mkdtemp(prefix="maze-backup-filters-"))
    try:
        # The hidden-item rule applies to the home folder, so the test home is HOME.
        os.environ.update(HOME=str(tmp / "home"), XDG_CONFIG_HOME=str(tmp / "c"),
                          XDG_STATE_HOME=str(tmp / "s"), XDG_CACHE_HOME=str(tmp / "k"))
        from maze_backup import engine
        from maze_backup.config import Plan, Settings
        home = tmp / "home"
        make_home(home)
        H = str(home)

        def run(**opts):
            repo = tmp / f"repo-{len(list(tmp.glob('repo-*')))}"
            repo.mkdir()
            plan = Plan(name="t", sources=[H], target={"type": "local", "folder": str(repo), "path": "r"},
                        **opts)
            ctx = engine.Context(plan, "pw", Settings(check_interval_days=0))
            engine.init(ctx)
            prev = engine.preview(ctx)
            r = engine.run_plan(plan, Settings(check_interval_days=0), password="pw")
            assert r["ok"], r
            return snapshot_paths(engine, ctx), prev, r

        got, prev, r = run(max_file_mb=1)
        must = [".ssh/id_ed25519", ".gnupg/pubring.kbx", "Documents/thesis.odt",
                "Documents/project/.git/config", "Documents/project/main.py"]
        never = [".cache", ".mozilla", ".config", ".bashrc", "Videos/big.mkv"]
        for m in must:
            assert f"{H}/{m}" in got, f"missing: {m}"
        for n in never:
            assert not any(p == f"{H}/{n}" or p.startswith(f"{H}/{n}/") for p in got), f"should skip: {n}"
        files = sum(1 for p in got if Path(p.replace(H, str(home))).is_file())
        assert prev["total_files_processed"] == r["summary"]["files_new"] == files, (prev, r["summary"])
        print(f"default filters: {files} files; keys kept, caches/browser/dotfiles/large skipped")
        print(f"preview matched the real backup ({prev['total_files_processed']} files)")

        got, _p, _r = run(skip_hidden=False, skip_caches=False)
        for n in (".cache/thumbs/a.png", ".mozilla/firefox/x/places.sqlite", ".bashrc", "Videos/big.mkv"):
            assert f"{H}/{n}" in got, f"with filters off, missing: {n}"
        print("filters off: everything is backed up")

        got, _p, _r = run(hidden_keep=[".config"])
        assert f"{H}/.config/app/settings.ini" in got and f"{H}/.ssh" not in got
        print("custom exceptions: only the chosen hidden folder is kept")
        print("ALL OK")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    main()
