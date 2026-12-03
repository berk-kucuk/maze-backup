"""Every tr("…") key used in the code exists in both languages."""
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from maze_backup.gui.i18n import EN, TR  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent / "maze_backup"


def test_keys_complete():
    used = set()
    for f in ROOT.rglob("*.py"):
        used |= set(re.findall(r"""\btr\(\s*["']([a-z0-9_\-]+)["']\s*[,)]""", f.read_text()))
    missing_en = sorted(used - EN.keys())
    missing_tr = sorted(used - TR.keys())
    assert not missing_en, missing_en
    assert not missing_tr, missing_tr
    assert set(EN) == set(TR), sorted(set(EN) ^ set(TR))


if __name__ == "__main__":
    test_keys_complete()
    print("i18n keys complete")
