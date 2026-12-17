"""Line-art roses for the UI, drawn to look sketched by hand with a fine ink pen.

How the hand-drawn look is made (inline SVG, no image files):
* every line is drawn twice: a fine main stroke and a fainter, slightly displaced second
  pass, like a pen going over its own line;
* points are jittered with a fixed seed, and several variants of each leaf and rose are
  used, so no two shapes are identical but the drawing never changes between reloads;
* fine hatching shades petals, leaves and buds;
* a turbulence filter adds the small tremor of a hand-held pen;
* strokes keep a fine-pen width in screen pixels whatever the drawing's size.
"""
from __future__ import annotations

import random
import re

BG = "#FDFDFC"  # app background (paper white): petals are filled with it so lines behind them stay hidden
INK = "#21201C"  # warm near-black ink
ACCENT = "#221FC3"  # ultramarine, the one accent colour

_NUM = re.compile(r"-?\d+(?:\.\d+)?")
_NS = 'vector-effect="non-scaling-stroke"'


def hash_seed(text: str) -> int:
    """Stable seed from text (Python's hash() changes between runs)."""
    h = 2166136261
    for ch in text:
        h = ((h ^ ord(ch)) * 16777619) & 0xFFFFFFFF
    return h % 100000


def _jitter(d: str, amount: float, seed: int) -> str:
    rng = random.Random(seed)
    return _NUM.sub(lambda m: f"{float(m.group()) + rng.uniform(-amount, amount):.2f}", d)


def _strokes(lines: list[str], seed: int, main: float = 1.0, ghost: float = 0.5) -> str:
    out = []
    for i, d in enumerate(lines):
        out.append(f'<path d="{_jitter(d, 0.35, seed + i)}" stroke-width="{main}" opacity=".92" {_NS}/>')
        out.append(f'<path d="{_jitter(d, 0.9, seed + 500 + i)}" stroke-width="{ghost}" opacity=".45" {_NS}/>')
    return "".join(out)


def _hatch(lines: list[str], seed: int) -> str:
    return "".join(f'<path d="{_jitter(d, 0.3, seed + i)}" stroke-width=".5" opacity=".55" {_NS}/>' for i, d in enumerate(lines))


def _group(gid: str, fill: str, lines: list[str], hatch: list[str], seed: int) -> str:
    body = f'<path d="{fill}" fill="{BG}" stroke="none"/>' if fill else ""
    return f'<g id="{gid}">{body}{_strokes(lines, seed)}{_hatch(hatch, seed + 900)}</g>'


# ---- shapes (local coordinates) ---------------------------------------------------------------

LEAF_FILL = "M0,0 C9,-11 27,-15 42,-1 C33,2 30,4 26,7 C17,12 7,10 0,0 Z"
LEAF = [
    "M0,0 C9,-11 27,-15 42,-1",
    "M42,-1 C33,2 30,4 26,7 C17,12 7,10 0,0",
    "M0,0 C14,-1 28,-1 40,-1",
    "M9,-1 L14,-7 M17,-1 L23,-9 M25,-1 L31,-8 M33,-1 L37,-5",
]
LEAF_HATCH = ["M5,0.8 L7,3.6", "M8.5,0.8 L11,4.6", "M13,0.8 L15.5,5.6", "M18,0.8 L20.5,6",
              "M23,0.6 L25.5,5.8", "M28,0.5 L30,4.8", "M33,0.3 L34.5,3.2"]

ROSE_FILL = ("M-27,-3 C-28,-12 -22,-18 -16,-14 C-14,-26 14,-26 16,-14 C22,-18 29,-12 28,-3 C31,4 30,14 26,18 "
             "C20,26 8,30 0,29 C-8,30 -20,26 -26,18 C-30,14 -30,4 -27,-3 Z")
ROSE_LINES = [
    "M-16,-14 C-14,-26 14,-26 16,-14",
    "M-16,-14 C-24,-16 -28,-10 -27,-3",
    "M16,-14 C24,-17 29,-10 28,-3",
    "M2,-8 C6,-9 8,-4 4,-2 C0,0 -5,-3 -3,-7 C-1,-12 8,-13 11,-8 C14,-3 10,4 4,5",
    "M-10,-10 C-12,-2 -6,5 4,5",
    "M11,-8 C14,-2 12,6 6,9",
    "M-12,-15 C-6,-19 4,-19 9,-15",
    "M-14,-4 C-14,8 -4,14 4,13 C12,12 16,4 15,-4",
    "M-14,-4 C-24,-8 -30,0 -27,10 C-24,20 -12,24 -2,22",
    "M-27,10 C-24,8 -20,8 -17,11",
    "M15,-4 C25,-9 31,0 28,10 C25,20 14,24 4,22",
    "M28,10 C25,8 21,8 18,11",
    "M-12,22 C-6,29 8,30 14,23",
    "M-5,27.5 C-9,30 -13,32 -18,31.5 C-14,30.5 -10,29.5 -7,28",
    "M5,27.5 C9,30 13,32 18,31.5 C14,30.5 10,29.5 7,28",
    "M0,29 C-0.5,31.5 -0.5,33.5 0,35.5",
    "M-27,-3 C-28.5,-6 -28,-9 -26,-11 C-25.5,-9 -25.2,-7 -24.5,-5.5",
    "M28,-3 C29.5,-6 29,-9 27,-11 C26.5,-9 26.2,-7 25.5,-5.5",
    "M-2,-23 C-1,-25.5 1,-26.5 3,-26 C1.5,-25 0.5,-24 0,-22.5",
]
ROSE_HATCH = [
    "M-24,6 C-22,10 -19,13 -15,15", "M-21,3 C-19,7 -16,10 -12,12", "M-25.5,11 C-23.5,14 -21,16.5 -18,18",
    "M22,6 C21,10 19,13 16,15", "M25,4 C24,8 22,11 19,13",
    "M-9,-12 C-10,-8 -9,-5 -7,-3", "M9,-11 C10,-8 9,-5 7,-3",
    "M-8,19.5 C-4,21.5 2,21.5 6,19.5", "M-5,24.5 C-1,26 3,26 7,24.5",
    "M-13,-19 C-11,-21 -9,-22 -6,-22.5", "M13,-19 C11,-21 9,-22 6,-22.5",
]

BUD_FILL = "M0,0 C-7,-6 -8,-16 0,-24 C8,-16 7,-6 0,0 Z"
BUD = ["M0,0 C-7,-6 -8,-16 0,-24 C8,-16 7,-6 0,0", "M0,-24 C-3,-15 -2,-7 0,0",
       "M0,0 C-5,-2 -10,-6 -11,-13 M0,0 C5,-2 10,-6 11,-13 M0,0 C-1,-5 -1,-9 0,-12"]
BUD_HATCH = ["M-3.5,-4 C-4.5,-9 -4.5,-14 -2.5,-19", "M3,-5 C4,-9 4,-13 2,-17", "M-5.5,-6 C-6,-9 -6,-12 -5,-15"]

CURL = ["M0,0 C-11,-6 -13,-21 -3,-25 C6,-28 11,-19 5,-15 C1,-13 -1,-18 2,-19"]

_DEFS = ("<defs>"
         + _group("leaf", LEAF_FILL, LEAF, LEAF_HATCH, 11)
         + _group("leaf2", LEAF_FILL, LEAF, LEAF_HATCH, 37)
         + _group("leaf3", LEAF_FILL, LEAF, LEAF_HATCH, 73)
         + _group("rose", ROSE_FILL, ROSE_LINES, ROSE_HATCH, 101)
         + _group("rose2", ROSE_FILL, ROSE_LINES, ROSE_HATCH, 211)
         + _group("bud", BUD_FILL, BUD, BUD_HATCH, 307)
         + _group("curl", "", CURL, [], 401)
         + "</defs>")


def _svg(name: str, view_box: str, body: str, width: str, extra_style: str = "", wobble: float = 1.2, freq: float = 0.9) -> str:
    """Wrap a drawing. `wobble` is the pen tremor in drawing units (smaller for drawings shown larger)."""
    fid = f"clink_{name}"
    # slow, low-frequency noise: a gentle waver like a hand-held fine pen, not a grainy chalk edge.
    # sRGB interpolation keeps colours exact (the default linearRGB tints the background fills).
    flt = (f'<filter id="{fid}" x="-5%" y="-5%" width="110%" height="110%" color-interpolation-filters="sRGB">'
           f'<feTurbulence type="fractalNoise" baseFrequency="{freq}" numOctaves="2" seed="7" result="n"/>'
           f'<feDisplacementMap in="SourceGraphic" in2="n" scale="{wobble}" xChannelSelector="R" yChannelSelector="G"/></filter>')
    # stems and branches written as plain paths get the same double-stroke treatment
    main = re.sub(r'<path d="([^"]+)"/>', lambda m: _strokes([m.group(1)], hash_seed(m.group(1))), body)
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{view_box}" style="width:{width};height:auto;{extra_style}" '
            f'fill="none" stroke="{INK}" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'
            f'{_DEFS}<defs>{flt}</defs><g filter="url(#{fid})">{main}</g></svg>')


def rose_vine(width: str = "100%") -> str:
    """Tall climbing vine with two roses, buds, leaves and curls."""
    body = """
<path d="M100,548 C82,505 118,470 104,422 C92,378 120,342 111,296 C104,255 124,214 115,170 C109,137 119,112 118,97"/>
<path d="M111,300 C95,300 80,308 70,320"/>
<path d="M113,238 C123,233 129,225 131,214"/>
<path d="M102,462 C94,459 88,453 85,444"/>
<path d="M116,112 C96,114 78,108 66,94"/>
<path d="M104,400 C120,396 134,402 142,414"/>
<path d="M100,520 C114,518 126,524 132,534"/>
<use href="#curl" transform="translate(66,94) rotate(-10)"/>
<use href="#curl" transform="translate(142,414) scale(-1,1) rotate(-40)"/>
<use href="#curl" transform="translate(132,534) scale(-0.8,0.8) rotate(-30)"/>
<use href="#leaf" transform="translate(114,152) rotate(-35)"/>
<use href="#leaf2" transform="translate(116,192) rotate(205)"/>
<use href="#leaf3" transform="translate(108,262) rotate(-20)"/>
<use href="#leaf" transform="translate(90,306) rotate(150) scale(0.8)"/>
<use href="#leaf2" transform="translate(109,372) rotate(195)"/>
<use href="#leaf3" transform="translate(103,432) rotate(-30)"/>
<use href="#leaf" transform="translate(97,492) rotate(205)"/>
<use href="#bud" transform="translate(131,214) rotate(20)"/>
<use href="#bud" transform="translate(85,444) rotate(-25) scale(0.9)"/>
<use href="#rose" transform="translate(118,68) scale(1.3)"/>
<use href="#rose2" transform="translate(62,296) scale(1.05) rotate(-12)"/>
"""
    return _svg("vine", "20 20 160 540", body, width, wobble=2.4, freq=0.045)


def sprig(width: str = "56px", style: str = "") -> str:
    """Small single rose on a short stem with two leaves."""
    body = """
<path d="M40,96 C36,80 44,66 40,52"/>
<use href="#leaf2" transform="translate(39,78) rotate(-40) scale(0.7)"/>
<use href="#leaf3" transform="translate(41,88) rotate(210) scale(0.6)"/>
<use href="#rose2" transform="translate(40,32) scale(0.75)"/>
"""
    return _svg("sprig", "8 6 64 94", body, width, style, wobble=1.6, freq=0.07)


def divider(width: str = "100%") -> str:
    """Horizontal vine with a small bud in the middle."""
    body = """
<path d="M5,20 C60,8 110,32 160,20 C210,8 260,32 315,20"/>
<use href="#leaf" transform="translate(70,18) rotate(-25) scale(0.55)"/>
<use href="#leaf3" transform="translate(250,22) rotate(155) scale(0.55)"/>
<use href="#curl" transform="translate(5,20) rotate(80) scale(0.6)"/>
<use href="#curl" transform="translate(315,20) scale(-0.6,0.6) rotate(80)"/>
<use href="#bud" transform="translate(160,20) scale(0.7)"/>
"""
    return _svg("divider", "0 0 320 40", body, width, wobble=1.4, freq=0.06)


# ---- ivy: heart-shaped leaves on a trailing vine (original drawing, generated from a few rules) ------

_PAIR = re.compile(r"(-?\d+(?:\.\d+)?),(-?\d+(?:\.\d+)?)")


def _map(d: str, fn) -> str:
    """Apply fn(x, y) -> (x, y) to every coordinate pair of a path."""
    return _PAIR.sub(lambda m: "%.2f,%.2f" % fn(float(m.group(1)), float(m.group(2))), d)


# heart leaf, notch at (0,0), tip pointing right at (32,0)
HEART_FILL = "M0,0 C-4,-6 -4,-13 4,-14 C12,-15 22,-8 32,0 C22,8 12,15 4,14 C-4,13 -4,6 0,0 Z"
HEART = [
    "M0,0 C-4,-6 -4,-13 4,-14 C12,-15 22,-8 32,0",
    "M32,0 C22,8 12,15 4,14 C-4,13 -4,6 0,0",
    "M0,0 C10,-0.8 21,-0.5 31,0",
    "M5,-0.4 C7,-4 10,-7 13,-9.5", "M12,-0.5 C14,-3.5 17,-5.5 20,-6.8", "M19,-0.4 C21,-2.5 23,-3.5 26,-4",
    "M5,0.4 C7,4 10,7 13,9.5", "M12,0.5 C14,3.5 17,5.5 20,6.8", "M19,0.4 C21,2.5 23,3.5 26,4",
    "M1,0 C0,-4 0,-8 2.5,-11", "M1,0 C0,4 0,8 2.5,11",
]


def _heart_hatch() -> list[str]:
    """Dense fine shading on the lower half and along the upper edge, like a pen-and-ink study."""
    out = []
    x = 2.5
    while x < 29:
        hw = 13.5 * (1 - (x / 32) ** 1.4)
        out.append(f"M{x:.1f},{1.2:.1f} L{x + 1.6:.1f},{1.2 + hw * 0.78:.1f}")
        if x > 6:
            out.append(f"M{x:.1f},{-hw * 0.72:.1f} L{x + 1.2:.1f},{-hw * 0.92:.1f}")
        x += 1.9
    return out


HEART_HATCH = _heart_hatch()


def _heart_variant(gid: str, seed: int, fold: float = 1.0, curl: float = 0.0) -> str:
    """fold < 1 squeezes the upper half (leaf seen at an angle); curl bends the tip."""
    def f(x, y):
        y = y * fold if y < 0 else y
        if curl and x > 18:
            y += curl * ((x - 18) / 14) ** 2
        return x, y
    return _group(gid, _map(HEART_FILL, f), [_map(d, f) for d in HEART], [_map(d, f) for d in HEART_HATCH], seed)


BERRY = ["M0,0 C0.6,-2 0.4,-4 0,-5.5", "M-2.4,-7.6 C-2.4,-9.4 -1,-10.4 0,-10.4 C1.4,-10.4 2.4,-9.2 2.4,-7.6 "
         "C2.4,-6.2 1.3,-5.2 0,-5.2 C-1.4,-5.2 -2.4,-6.2 -2.4,-7.6"]
TENDRIL = ["M0,0 C4,-3 9,-3 11,1 C13,5 9,8 6,6 C4,4.5 5.5,2.5 7.2,3.4"]

_IVY_DEFS = ("<defs>"
             + _heart_variant("ivy1", 503)
             + _heart_variant("ivy2", 617, fold=0.62)
             + _heart_variant("ivy3", 731, fold=0.85, curl=3.5)
             + _heart_variant("ivy4", 829, fold=0.5, curl=-2.5)
             + _group("berry", "", BERRY, [], 911)
             + _group("tendril", "", TENDRIL, [], 977)
             + "</defs>")


def _catmull(pts: list[tuple[float, float]]) -> str:
    d = f"M{pts[0][0]:.1f},{pts[0][1]:.1f}"
    for i in range(len(pts) - 1):
        p0 = pts[max(i - 1, 0)]; p1 = pts[i]; p2 = pts[i + 1]; p3 = pts[min(i + 2, len(pts) - 1)]
        c1 = (p1[0] + (p2[0] - p0[0]) / 6, p1[1] + (p2[1] - p0[1]) / 6)
        c2 = (p2[0] - (p3[0] - p1[0]) / 6, p2[1] - (p3[1] - p1[1]) / 6)
        d += f" C{c1[0]:.1f},{c1[1]:.1f} {c2[0]:.1f},{c2[1]:.1f} {p2[0]:.1f},{p2[1]:.1f}"
    return d


def _ivy(strands: list[list[tuple[float, float]]], seed: int, big: float, small: float, cluster: int) -> str:
    """Build an ivy drawing: leaves along each strand, bigger and denser at the start, thinning out to tendrils."""
    import math
    rng = random.Random(seed)
    back, front, stems = [], [], []
    for si, pts in enumerate(strands):
        stems.append(f'<path d="{_catmull(pts)}"/>')
        if si == 0:  # the main stem is thicker near its root: a second, offset line
            stems.append(f'<path d="{_catmull([(x, y + 1.6) for x, y in pts[: max(3, len(pts) // 3)]])}"/>')
        n = len(pts)
        for i in range(1, n):
            x, y = pts[i]
            px, py = pts[i - 1]
            along = math.degrees(math.atan2(y - py, x - px))
            t = i / (n - 1)
            scale = (big if si == 0 else big * 0.8) * (1 - t) + small * t
            k = 1 + (cluster if (si == 0 and t < 0.3) else 0)
            for j in range(k):
                side = 1 if (i + j + si) % 2 else -1
                ang = along + side * rng.uniform(40, 100) + (rng.uniform(-60, 60) if j else 0)
                # gravity: leaves droop, tips falling downward and outward like real ivy
                vx, vy = math.cos(math.radians(ang)), math.sin(math.radians(ang)) + 0.85
                ang = math.degrees(math.atan2(vy, vx))
                pet = (5 + rng.uniform(0, 5)) * scale
                bx, by = x + pet * math.cos(math.radians(ang)), y + pet * math.sin(math.radians(ang))
                s = scale * rng.uniform(0.65, 1.2)
                variant = rng.choice(["ivy1", "ivy2", "ivy3", "ivy4"])
                leaf = (f'<path d="M{x:.1f},{y:.1f} Q{(x + bx) / 2 + rng.uniform(-2, 2):.1f},{(y + by) / 2 + rng.uniform(-2, 2):.1f} {bx:.1f},{by:.1f}"/>'
                        f'<use href="#{variant}" transform="translate({bx:.1f},{by:.1f}) rotate({ang:.0f}) scale({s:.2f})"/>')
                (back if j else front).append(leaf)
            if t > 0.55 and rng.random() < 0.35:
                ang = along + rng.choice([-1, 1]) * rng.uniform(30, 70)
                front.append(f'<use href="#berry" transform="translate({x:.1f},{y:.1f}) rotate({ang + 90:.0f}) scale({0.9 + rng.random() * 0.4:.2f})"/>')
            if t > 0.4 and rng.random() < 0.22:
                front.append(f'<use href="#tendril" transform="translate({x:.1f},{y:.1f}) rotate({along + rng.uniform(-50, 50):.0f}) scale({0.8 + rng.random() * 0.5:.2f})"/>')
        ex, ey = pts[-1]
        ang = math.degrees(math.atan2(ey - pts[-2][1], ex - pts[-2][0]))
        front.append(f'<use href="#tendril" transform="translate({ex:.1f},{ey:.1f}) rotate({ang:.0f})"/>')
    return "".join(stems) + "".join(back) + "".join(front)


def _ivy_svg(name: str, view_box: str, body: str, width: str, wobble: float, freq: float, extra_style: str = "") -> str:
    fid = f"clink_{name}"
    flt = (f'<filter id="{fid}" x="-5%" y="-5%" width="110%" height="110%" color-interpolation-filters="sRGB">'
           f'<feTurbulence type="fractalNoise" baseFrequency="{freq}" numOctaves="2" seed="11" result="n"/>'
           f'<feDisplacementMap in="SourceGraphic" in2="n" scale="{wobble}" xChannelSelector="R" yChannelSelector="G"/></filter>')
    main = re.sub(r'<path d="([^"]+)"/>', lambda m: _strokes([m.group(1)], hash_seed(m.group(1)), main=0.9, ghost=0.45), body)
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{view_box}" style="width:{width};height:auto;{extra_style}" '
            f'fill="none" stroke="{INK}" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'
            f'{_IVY_DEFS}<defs>{flt}</defs><g filter="url(#{fid})">{main}</g></svg>')


def ivy_divider(width: str = "100%") -> str:
    """Horizontal trailing ivy: a dense cluster on the left thinning to the right, with hanging strands."""
    main = [(-4, 58), (22, 60), (48, 66), (76, 70), (104, 70), (134, 66), (166, 62), (200, 60), (236, 63), (272, 68),
            (308, 70), (344, 66), (380, 59), (416, 54), (452, 52), (488, 55), (524, 58), (560, 55), (596, 49), (632, 45), (668, 44), (700, 40)]
    hang = [(84, 70), (90, 86), (95, 100), (92, 114), (86, 124)]
    hang2 = [(318, 69), (326, 82), (330, 94), (327, 104)]
    rise = [(452, 52), (462, 40), (476, 31), (492, 27)]
    body = _ivy([main, hang, hang2, rise], seed=2026, big=1.25, small=0.42, cluster=2)
    return _ivy_svg("ivy_h", "-10 4 720 150", body, width, wobble=1.6, freq=0.05)


def ivy_hanging(width: str = "100%") -> str:
    """Vertical cascading ivy for the sidebar."""
    main = [(70, -4), (66, 30), (74, 62), (82, 96), (76, 130), (66, 166), (70, 202), (80, 238), (78, 274), (70, 310),
            (72, 346), (80, 380), (78, 414), (72, 446), (76, 478)]
    side = [(74, 62), (96, 82), (112, 108), (118, 138), (114, 166)]
    side2 = [(70, 202), (50, 226), (40, 254), (38, 282)]
    body = _ivy([main, side, side2], seed=7, big=1.15, small=0.45, cluster=2)
    return _ivy_svg("ivy_v", "-5 -10 160 520", body, width, wobble=1.5, freq=0.05)


# ---- flame lily (gloriosa): five wavy petals flicking like flames, five stamens between them ------


def _bend(length: float, a0: float, a1: float, power: float = 1.6, width: float = 1.0):
    """Map petal coordinates onto a centreline that starts at angle a0 and curls to a1 (degrees)."""
    import math
    steps = 80
    pts, ang = [(0.0, 0.0)], []
    x = y = 0.0
    for k in range(steps + 1):
        u = k / steps
        th = math.radians(a0 + (a1 - a0) * u ** power)
        ang.append(th)
        if k:
            x += math.cos(th) * length / steps
            y += math.sin(th) * length / steps
            pts.append((x, y))

    def f(px, py):
        s = min(max(-py / 38.0, 0.0), 1.0)
        i = round(s * steps)
        cx, cy = pts[i]
        th = ang[i]
        nx, ny = -math.sin(th), math.cos(th)
        return cx + px * width * nx, cy + px * width * ny
    return f


def _lily_petal() -> tuple[str, list[str], str]:
    """Flame-lily petal, base (0,0), tip (0,-38): narrow at the base, widest two-thirds out, crinkled margins.

    Returns (fill, outline strokes, hatching).
    """
    import math

    def half(s: float) -> float:  # half-width: a narrow claw at the base, 6.6 at s = 0.6, a sharp tip
        return 6.6 / 0.186 * s ** 1.5 * (1 - s)

    left, right = [], []
    for k in range(29):
        s = k / 28
        w = half(s)
        crinkle = 0.55 * min(s / 0.35, 1) * (1 - s) * 2  # waves grow along the petal and fade into the tip
        left.append((-w - crinkle * math.sin(2 * math.pi * 3.5 * s), -38 * s))
        right.append((w + crinkle * math.sin(2 * math.pi * 3.5 * s + 1.3), -38 * s))
    lp, rp = _catmull(left), _catmull(right[::-1])
    fill = lp + " L" + rp[1:] + " Z"
    hatch = []
    for k in range(6, 32, 3):  # short strokes near both edges, following the petal's width
        w = half(k / 38)
        hatch.append(f"M{-w * 0.78:.1f},{-k:.1f} L{-w * 0.45:.1f},{-k - 2.4:.1f}")
        if k % 2:
            hatch.append(f"M{w * 0.78:.1f},{-k:.1f} L{w * 0.5:.1f},{-k - 2:.1f}")
    return fill, [lp, rp, "M0,-1 C0,-12 0.2,-25 0.4,-35"], hatch


def flame_lily(width: str = "90px", style: str = "") -> str:
    """A flame lily seen from the front: five wavy petals flicking the same way like flames, five stamens between them."""
    import math
    cx = cy = 60.0
    n = 5
    move = lambda f: (lambda x, y: (lambda p: (p[0] + cx, p[1] + cy))(f(x, y)))  # noqa: E731
    fill, outline, hatch = _lily_petal()
    parts = []
    # petals: radiating from the heart, each tip flicking the same way, like flames
    for i in range(n):
        a0 = -90 + i * 360 / n
        f = move(_bend(45, a0, a0 + 40, power=2.4))
        parts.append(f'<path d="{_map(fill, f)}" fill="{BG}" stroke="none"/>')
        parts.append(_strokes([_map(d, f) for d in outline], 1300 + i * 17, main=0.9, ghost=0.45))
        parts.append(_hatch([_map(h, f) for h in hatch], 1500 + i * 13))
    # stamens: one in each gap between petals, a slender filament arching with the petals, an anther across its tip
    for i in range(n):
        a = math.radians(-90 + (i + 0.5) * 360 / n)
        r0, r1 = 3.0, 32.0
        sx, sy = cx + r0 * math.cos(a), cy + r0 * math.sin(a)
        ex, ey = cx + r1 * math.cos(a + 0.16), cy + r1 * math.sin(a + 0.16)
        mx, my = cx + 18 * math.cos(a - 0.05), cy + 18 * math.sin(a - 0.05)
        parts.append(_strokes([f"M{sx:.1f},{sy:.1f} Q{mx:.1f},{my:.1f} {ex:.1f},{ey:.1f}"], 1700 + i, main=0.7, ghost=0.35))
        t = a + 0.16 + math.pi / 2
        parts.append(_strokes([f"M{ex - 2.4 * math.cos(t):.1f},{ey - 2.4 * math.sin(t):.1f} L{ex + 2.4 * math.cos(t):.1f},{ey + 2.4 * math.sin(t):.1f}"],
                              1800 + i, main=1.3, ghost=0.6))
    # the small heart the petals and stamens grow from
    heart = f"M{cx - 3},{cy} C{cx - 3},{cy - 4} {cx + 3},{cy - 4} {cx + 3},{cy} C{cx + 3},{cy + 4} {cx - 3},{cy + 4} {cx - 3},{cy}"
    parts.append(f'<path d="{heart} Z" fill="{BG}" stroke="none"/>')
    parts.append(_strokes([heart], 1900, main=0.8, ghost=0.4))
    body = "".join(parts)
    fid = "clink_lily"
    flt = (f'<filter id="{fid}" x="-5%" y="-5%" width="110%" height="110%" color-interpolation-filters="sRGB">'
           f'<feTurbulence type="fractalNoise" baseFrequency="0.07" numOctaves="2" seed="5" result="n"/>'
           f'<feDisplacementMap in="SourceGraphic" in2="n" scale="1.3" xChannelSelector="R" yChannelSelector="G"/></filter>')
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="4 4 112 112" style="width:{width};height:auto;{style}" '
            f'fill="none" stroke="{INK}" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'
            f'<defs>{flt}</defs><g filter="url(#{fid})">{body}</g></svg>')
