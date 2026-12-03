#!/usr/bin/env python3
"""Maze Backup — Cloud Maze mark.

A labyrinth whose rings are clouds: three concentric cloud-shaped walls,
each with one opening, the openings stepping top → bottom → left so the way
in winds round; the Maze spark in the core. The Maze maze language (one wall
weight, rings, corridors, core, glow on OLED black) with the backup idea —
your files, safe off-site — carried by the walls themselves.

The cloud is geometry, not a hand-drawn outline: the union of three circles
and a flat base, traced as a polar outline r(θ) around the core and scaled
for the inner rings, so every ring is the same cloud.

    python3 tools/logo_cloud_maze.py  → design/logo-cloud-maze/
"""
from __future__ import annotations

import math
import subprocess
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "design" / "logo-cloud-maze"
WALL = "#f4f4f6"

# The cloud: three bumps and a flat base (y grows downwards).
# Classic cloud proportions on a 24-unit grid, scaled to the tile: width
# 1.5 × height, flat base, both end bumps tangent to the base (round bottom
# corners), the big bump central and highest, each bump clearly protruding.
_K = 680 / 24                     # 24 units → 680 px wide
_X0, _Y0 = 172, 190
def _u(x, y):
    return _X0 + x * _K, _Y0 + y * _K
BASE = _Y0 + 20 * _K              # flat base
BUMPS = [(*_u(6.2, 14.4), 5.6 * _K),      # left: tangent to the base
         (*_u(12.6, 10.6), 6.6 * _K),     # centre: the big, highest bump
         (*_u(19.0, 15.2), 4.8 * _K)]     # right: tangent to the base
SLAB = (_u(6.2, 0)[0], _u(19.0, 0)[0], _u(0, 14)[1], BASE)
BODY = _u(12.4, 15.2)             # inside the body; sees every bump

PITCH = 66          # wall-to-wall distance between rings (corridor = PITCH - wall)


def inside0(x, y):
    """Vectorised: inside the outer cloud."""
    m = (x >= SLAB[0]) & (x <= SLAB[1]) & (y >= SLAB[2]) & (y <= SLAB[3])
    for cx, cy, r in BUMPS:
        m |= (x - cx) ** 2 + (y - cy) ** 2 <= r * r
    return m & (y <= BASE)


def _outer_edge(step=0.25):
    """Dense samples of the outer cloud edge (rays from BODY)."""
    th = np.radians(np.arange(-180, 180, step))
    dx, dy = np.cos(th), np.sin(th)
    lo, hi = np.zeros_like(th), np.full_like(th, 700.0)
    # bracket: march to the first exit
    t = np.zeros_like(th)
    alive = np.ones_like(th, dtype=bool)
    for _ in range(240):
        nt = t + 3
        ok = inside0(BODY[0] + dx * nt, BODY[1] + dy * nt) & alive
        t = np.where(ok, nt, t)
        alive &= ok
    lo, hi = t, t + 3
    for _ in range(24):
        mid = (lo + hi) / 2
        ok = inside0(BODY[0] + dx * mid, BODY[1] + dy * mid)
        lo, hi = np.where(ok, mid, lo), np.where(ok, hi, mid)
    return np.stack([BODY[0] + dx * lo, BODY[1] + dy * lo], axis=1)


EDGE = _outer_edge()


def field(px, py):
    """Signed distance to the cloud edge: positive inside."""
    pts = np.stack([np.ravel(px), np.ravel(py)], axis=1)
    out = np.empty(len(pts))
    for i in range(0, len(pts), 4000):
        c = pts[i:i + 4000]
        d2 = ((c[:, None, :] - EDGE[None, :, :]) ** 2).sum(-1)
        out[i:i + 4000] = np.sqrt(d2.min(1))
    out = out.reshape(np.shape(px))
    return np.where(inside0(px, py), out, -out)


def trace(origin, angles_deg, level):
    """Where rays from ``origin`` first cross the level-``level`` line of
    the distance field (vectorised over angles)."""
    ox, oy = origin
    th = np.radians(np.atleast_1d(np.asarray(angles_deg, dtype=float)))
    dx, dy = np.cos(th), np.sin(th)
    ts = np.arange(0, 700, 4.0)
    X = ox + dx[:, None] * ts[None, :]
    Y = oy + dy[:, None] * ts[None, :]
    F = field(X, Y)
    below = F < level
    idx = np.argmax(below, axis=1)                   # first step outside the level
    lo, hi = ts[np.maximum(idx - 1, 0)], ts[idx]
    for _ in range(18):
        mid = (lo + hi) / 2
        f = field(ox + dx * mid, oy + dy * mid)
        lo, hi = np.where(f >= level, mid, lo), np.where(f >= level, hi, mid)
    return np.stack([ox + dx * lo, oy + dy * lo], axis=1)


def pole():
    """The point deepest inside the cloud (the core goes there)."""
    xs, ys = np.meshgrid(np.arange(200, 830, 6.0), np.arange(240, 770, 6.0))
    f = field(xs, ys)
    i = np.unravel_index(np.argmax(f), f.shape)
    return float(xs[i]), float(ys[i]), float(f[i])


def ring_path(level, origin, gap_at, gap_px, step=0.4):
    ox, oy = origin
    ang = gap_at + np.arange(0, 360, step)
    pts = trace(origin, ang, level)
    r = np.hypot(pts[:, 0] - ox, pts[:, 1] - oy)
    half = np.degrees(gap_px / 2 / np.maximum(r, 1))
    off = (ang - gap_at + 180) % 360 - 180
    keep = np.abs(off) > half
    pts = pts[keep]
    return "M" + " L".join(f"{x:.1f} {y:.1f}" for x, y in pts)


def spark(cx, cy, s, fill="#fff"):
    k = round(s * 0.12, 2)
    return (f'<path fill="{fill}" d="M{cx} {cy - s} C{cx + k} {cy - k} {cx + k} {cy - k} {cx + s} {cy} '
            f'C{cx + k} {cy + k} {cx + k} {cy + k} {cx} {cy + s} C{cx - k} {cy + k} {cx - k} {cy + k} {cx - s} {cy} '
            f'C{cx - k} {cy - k} {cx - k} {cy - k} {cx} {cy - s}Z"/>')


def build(small: bool = False) -> str:
    px, py, depth = pole()
    core_o = (px, py)
    if small:
        # 16–48 px: one heavy cloud wall with its exit, and the lit core
        w = 76
        rings = [(0, BODY, -97.8, 150)]
        spokes, room = [], None
        sp = None
    else:
        w = 28
        # two cloud walls, then a round core room — the innermost offset of a
        # flat-based cloud turns into a bell, so the core is a circle instead
        rings = [(0, BODY, -97.8, 72), (PITCH, core_o, 90, 66)]   # exit: top-left of the big bump
        room = (depth - 2 * PITCH, 180, 54)          # radius, gap angle, gap px
        spokes = []
        sp = 30
    body = []
    for lv, o, gap_at, gap in rings:
        body.append(f'<path d="{ring_path(lv, o, gap_at, gap)}" fill="none" stroke="{WALL}" '
                    f'stroke-width="{w}" stroke-linejoin="round" stroke-linecap="butt"/>')
    for lo_, li, th in spokes:
        (x0, y0), = trace(core_o, [th], lo_)
        (x1, y1), = trace(core_o, [th], li)
        body.append(f'<path d="M{x0:.1f} {y0:.1f} L{x1:.1f} {y1:.1f}" stroke="{WALL}" '
                    f'stroke-width="{w}" stroke-linecap="butt"/>')
    if room:
        r, gap_at, gap = room
        half = math.degrees(gap / 2 / r)
        a0, a1 = math.radians(gap_at + half), math.radians(gap_at - half + 360)
        x0, y0 = px + r * math.cos(a0), py + r * math.sin(a0)
        x1, y1 = px + r * math.cos(a1), py + r * math.sin(a1)
        body.append(f'<path d="M{x0:.1f} {y0:.1f} A{r:.1f} {r:.1f} 0 1 1 {x1:.1f} {y1:.1f}" fill="none" '
                    f'stroke="{WALL}" stroke-width="{w}" stroke-linecap="butt"/>')
        # every extra wall stands square to the walls it joins:
        # one straight up from the core room to the inner cloud …
        (tx, ty), = trace(core_o, [-90], PITCH)
        body.append(f'<path d="M{px:.1f} {py - r:.1f} L{tx:.1f} {ty:.1f}" stroke="{WALL}" '
                    f'stroke-width="{w}" stroke-linecap="butt"/>')
        # … and one across the bottom corridor, on the flat base
        bx = px + 150
        body.append(f'<path d="M{bx:.1f} {BASE:.1f} L{bx:.1f} {BASE - PITCH:.1f}" stroke="{WALL}" '
                    f'stroke-width="{w}" stroke-linecap="butt"/>')
    gy = 540
    glow = (f'<radialGradient id="glow" cx="512" cy="{gy}" r="420" gradientUnits="userSpaceOnUse">'
            '<stop offset="0" stop-color="#ffffff" stop-opacity="0.17"/>'
            '<stop offset="0.5" stop-color="#ffffff" stop-opacity="0.05"/>'
            '<stop offset="1" stop-color="#ffffff" stop-opacity="0"/></radialGradient>'
            '<radialGradient id="core" cx=".5" cy=".5" r=".5">'
            '<stop offset="0" stop-color="#ffffff" stop-opacity=".6"/>'
            '<stop offset=".45" stop-color="#ffffff" stop-opacity=".12"/>'
            '<stop offset="1" stop-color="#ffffff" stop-opacity="0"/></radialGradient>')
    if small:
        body.append(f'<circle cx="{px:.1f}" cy="{py + 30:.1f}" r="70" fill="#ffffff"/>')
    core = "" if sp is None else (f'<circle cx="{px:.1f}" cy="{py:.1f}" r="80" fill="url(#core)"/>'
                                  + spark(round(px, 1), round(py, 1), sp))
    return ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1024 1024" width="1024" height="1024">'
            f'<title>Maze Backup</title><defs>{glow}</defs>'
            '<rect width="1024" height="1024" rx="220" fill="#000"/>'
            f'<circle cx="512" cy="{gy}" r="420" fill="url(#glow)"/>'
            + "".join(body) + core + "</svg>\n")


def build_glyph(color: str = WALL) -> str:
    """The mark for use inside the app (sidebar, title, welcome): no tile and
    no glow, heavier walls, cropped to the cloud — still the same maze (outer
    cloud with its exit, inner cloud with its door, the lit core)."""
    px, py, depth = pole()
    w = 52
    # outer cloud (exit at the top), a round room (door facing down) and the
    # lit core — at 24–32 px a second cloud wall would close up into a bell
    r = depth - 100
    half = math.degrees(70 / 2 / r)
    a0, a1 = math.radians(90 + half), math.radians(90 - half + 360)
    x0_, y0_ = px + r * math.cos(a0), py + r * math.sin(a0)
    x1_, y1_ = px + r * math.cos(a1), py + r * math.sin(a1)
    body = [f'<path d="{ring_path(0, BODY, -97.8, 104)}" fill="none" stroke="{color}" '
            f'stroke-width="{w}" stroke-linejoin="round" stroke-linecap="butt"/>',
            f'<path d="M{x0_:.1f} {y0_:.1f} A{r:.1f} {r:.1f} 0 1 1 {x1_:.1f} {y1_:.1f}" fill="none" '
            f'stroke="{color}" stroke-width="{w}" stroke-linecap="butt"/>',
            f'<circle cx="{px:.1f}" cy="{py:.1f}" r="{r - w / 2 - 30:.1f}" fill="{color}"/>']
    xs, ys = EDGE[:, 0], EDGE[:, 1]
    pad = w / 2 + 2
    x0, y0 = xs.min() - pad, ys.min() - pad
    vw, vh = xs.max() - xs.min() + 2 * pad, ys.max() - ys.min() + 2 * pad
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{x0:.0f} {y0:.0f} {vw:.0f} {vh:.0f}" '
            f'width="{vw:.0f}" height="{vh:.0f}"><title>Maze Backup</title>' + "".join(body) + "</svg>\n")


def sheet() -> str:
    p = ['<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" '
         'width="1500" height="700">', '<rect width="100%" height="100%" fill="#0d0d10"/>',
         '<text x="40" y="58" font-family="Inter" font-size="34" font-weight="700" fill="#f2f2f4">'
         'Maze Backup — Cloud Maze</text>',
         '<image x="40" y="100" width="520" height="520" xlink:href="maze-backup.svg"/>']
    x = 600
    for size in (256, 128, 64):
        p.append(f'<image x="{x}" y="{100}" width="{size}" height="{size}" xlink:href="maze-backup.svg"/>')
        x += size + 30
    x = 600
    for size in (48, 32, 24, 16):
        p.append(f'<image x="{x}" y="400" width="{size}" height="{size}" xlink:href="maze-backup-small.svg"/>')
        x += size + 30
    p.append('<text x="600" y="490" font-family="Inter" font-size="18" fill="#6a6a74">'
             '256 · 128 · 64 (full mark)   ·   48 · 32 · 24 · 16 (small mark)</text>')
    fam = [("family-linux.png", "Maze Linux"), ("family-ai.png", "Maze AI"),
           ("family-guard.png", "Maze Guard"), ("maze-backup.svg", "Maze Backup")]
    for j, (f, name) in enumerate(fam):
        p.append(f'<image x="{600 + j * 140}" y="540" width="112" height="112" xlink:href="{f}"/>')
        p.append(f'<text x="{600 + j * 140}" y="680" font-family="Inter" font-size="16" fill="#9a9aa4">{name}</text>')
    p.append("</svg>")
    return "\n".join(p)


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "maze-backup.svg").write_text(build())
    (OUT / "maze-backup-small.svg").write_text(build(small=True))
    # the family marks, for the comparison row on the sheet
    fam = ROOT.parent
    for src, f in ((fam / "maze-branding/design/maze-linux/maze-linux-mark-256.png", "family-linux.png"),
                   (fam / "maze-branding/design/maze-ai/png/maze-ai-256.png", "family-ai.png"),
                   (fam / "maze-guard/maze/gui/logo/maze-guard-256.png", "family-guard.png")):
        if src.exists():
            (OUT / f).write_bytes(src.read_bytes())
    (OUT / "sheet.svg").write_text(sheet())
    subprocess.run(["rsvg-convert", "-o", str(OUT / "sheet.png"), str(OUT / "sheet.svg")],
                   check=True, cwd=OUT)
    print("written to", OUT)


if __name__ == "__main__":
    main()
