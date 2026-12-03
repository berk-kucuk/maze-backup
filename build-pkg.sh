#!/usr/bin/env bash
# =============================================================================
#  Maze Backup — local Arch package builder
#
#  Builds maze-backup-<version>-<rel>-any.pkg.tar.zst straight from the
#  current working tree (uncommitted changes included), using packaging/PKGBUILD.
#  The package version is read from maze_backup/__init__.py so it always
#  matches the code being built.
#
#  Building needs no privileges and this script asks for none: it runs the
#  tests, then makepkg, and stops. Installing is a separate, explicit step you
#  run yourself — the command is printed at the end.
#
#  Usage:
#    ./build-pkg.sh              build the package into ./dist-pkg/
#    ./build-pkg.sh --skip-tests build without running the test suite
#    ./build-pkg.sh --clean      remove ./dist-pkg/ and exit
# =============================================================================
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PKG_SRC="$ROOT/packaging"
OUT="$ROOT/dist-pkg"
NAME="maze-backup"

if [[ -t 1 ]]; then
  GREEN='\033[0;32m'; BLUE='\033[0;34m'; YELLOW='\033[1;33m'; RED='\033[0;31m'; RESET='\033[0m'
else
  GREEN=''; BLUE=''; YELLOW=''; RED=''; RESET=''
fi
info() { echo -e "${BLUE}[*]${RESET} $*"; }
ok()   { echo -e "${GREEN}[✓]${RESET} $*"; }
warn() { echo -e "${YELLOW}[!]${RESET} $*"; }
die()  { echo -e "${RED}[✗]${RESET} $*" >&2; exit 1; }

RUN_TESTS=1
for arg in "$@"; do
  case "$arg" in
    --skip-tests) RUN_TESTS=0 ;;
    --clean)      rm -rf "$OUT"; ok "Removed $OUT"; exit 0 ;;
    -h|--help)    sed -n '2,19p' "${BASH_SOURCE[0]}" | sed 's/^#\s\?//'; exit 0 ;;
    *)            die "Unknown option: $arg" ;;
  esac
done

command -v makepkg >/dev/null 2>&1 || die "makepkg not found — run this on Arch (pacman)."
[[ -f "$PKG_SRC/PKGBUILD" ]] || die "Missing $PKG_SRC/PKGBUILD"
[[ -f "$ROOT/maze_backup/gui/logo/maze-backup.svg" ]] \
  || die "Logo set missing — run: python3 tools/make_logo.py"

# ── Version comes from the source of truth ────────────────────────────────────
VER="$(sed -n 's/^__version__ = "\(.*\)"/\1/p' "$ROOT/maze_backup/__init__.py")"
[[ -n "$VER" ]] || die "Could not read __version__ from maze_backup/__init__.py"
info "Building ${NAME} ${VER} from working tree"

# ── Run the test suite first ──────────────────────────────────────────────────
# Core and text checks need nothing; the end-to-end test drives a real restic
# against a throw-away folder under a temp HOME (it skips itself when restic
# is not installed) and touches none of your own backups, keyring or timers.
if [[ "$RUN_TESTS" -eq 1 && -d "$ROOT/tests" ]]; then
  PY=/opt/maze/venv/bin/python3
  [[ -x "$PY" ]] || PY="$(command -v python3)"
  info "Running tests with $PY ..."
  LOG="$(mktemp -t ${NAME}-tests.XXXXXX.log)"
  for t in test_core.py test_i18n_keys.py test_engine_local.py test_restore_elsewhere.py test_remove_while_busy.py test_filters.py test_separate_folders.py test_dialog_fit.py test_backend_fixes.py; do
    if ! QT_QPA_PLATFORM=offscreen "$PY" "$ROOT/tests/$t" >>"$LOG" 2>&1; then
      tail -30 "$LOG"
      die "Tests failed ($t) — see $LOG"
    fi
  done
  ok "Tests passed"
  rm -f "$LOG"
fi

# ── Fresh build directory ─────────────────────────────────────────────────────
BUILD="$OUT/build"
rm -rf "$BUILD"
mkdir -p "$BUILD"

# ── Stage the source tree that goes into the tarball ──────────────────────────
STAGE="$OUT/stage/${NAME}-${VER}"
rm -rf "$OUT/stage"
mkdir -p "$STAGE"
cp -r "$ROOT/maze_backup" "$STAGE/"
find "$STAGE/maze_backup" -name __pycache__ -type d -prune -exec rm -rf {} +
find "$STAGE/maze_backup" -name '*.pyc' -delete
cp -r "$ROOT/packaging" "$STAGE/"
for f in main.py maze-backup-logo.png LICENSE README.md; do
  if [[ -f "$ROOT/$f" ]]; then cp "$ROOT/$f" "$STAGE/"; else warn "skipping missing $f"; fi
done

info "Creating source tarball"
tar czf "$BUILD/${NAME}-${VER}.tar.gz" -C "$OUT/stage" "${NAME}-${VER}"
rm -rf "$OUT/stage"

# ── Assemble the makepkg working dir ──────────────────────────────────────────
cp "$PKG_SRC/PKGBUILD" "$BUILD/"
# Pin pkgver to the version we just built, in the build copy and in
# packaging/PKGBUILD too, so the source PKGBUILD never lags behind the package.
sed -i "s/^pkgver=.*/pkgver=${VER}/" "$BUILD/PKGBUILD"
if ! grep -qx "pkgver=${VER}" "$PKG_SRC/PKGBUILD"; then
    sed -i "s/^pkgver=.*/pkgver=${VER}/" "$PKG_SRC/PKGBUILD"
    info "packaging/PKGBUILD pkgver -> ${VER}"
fi

info "Running makepkg ..."
( cd "$BUILD" && makepkg -f --noconfirm --nodeps )

PKG="$(find "$BUILD" -maxdepth 1 -name '*.pkg.tar.zst' -print -quit)"
[[ -n "$PKG" ]] || die "makepkg finished but produced no .pkg.tar.zst"
mv -f "$PKG" "$OUT/"
FINAL="$OUT/$(basename "$PKG")"
mv -f "$BUILD/${NAME}-${VER}.tar.gz" "$OUT/"
rm -rf "$BUILD"

ok "Package ready: $FINAL"
echo "    Source:  $OUT/${NAME}-${VER}.tar.gz"
echo
echo "  To install (this script does not do it for you):"
echo "    sudo pacman -U \"$FINAL\""
echo
