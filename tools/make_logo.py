#!/usr/bin/env python3
"""Generate the Maze Backup logo set from the Cloud Maze mark.

The geometry lives in tools/logo_cloud_maze.py (a labyrinth whose rings are
clouds, in the Maze maze language). This script writes the files the app and
the package use:

  maze_backup/gui/logo/maze-backup.svg          full mark (48 px and up)
  maze_backup/gui/logo/maze-backup-small.svg    reduced mark (16–32 px)
  maze_backup/gui/logo/maze-backup-<size>.png   16 22 24 32 48 64 128 256 512
  maze-backup-logo.png                          1024 master (README, outside use)

    python3 tools/make_logo.py        (needs numpy and rsvg-convert)
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LOGO = ROOT / "maze_backup" / "gui" / "logo"
sys.path.insert(0, str(Path(__file__).resolve().parent))

import logo_cloud_maze  # noqa: E402

SMALL_SIZES = (16, 22, 24, 32)
LARGE_SIZES = (48, 64, 128, 256, 512)


def main() -> None:
    LOGO.mkdir(parents=True, exist_ok=True)
    (LOGO / "maze-backup.svg").write_text(logo_cloud_maze.build())
    (LOGO / "maze-backup-small.svg").write_text(logo_cloud_maze.build(small=True))
    for size in SMALL_SIZES + LARGE_SIZES:
        src = LOGO / ("maze-backup-small.svg" if size in SMALL_SIZES else "maze-backup.svg")
        subprocess.run(["rsvg-convert", "-w", str(size), "-h", str(size), str(src),
                        "-o", str(LOGO / f"maze-backup-{size}.png")], check=True)
    subprocess.run(["rsvg-convert", "-w", "1024", "-h", "1024", str(LOGO / "maze-backup.svg"),
                    "-o", str(ROOT / "maze-backup-logo.png")], check=True)
    print("logo set written to", LOGO)


if __name__ == "__main__":
    main()
