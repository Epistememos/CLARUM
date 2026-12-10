"""White line-art roses for the UI (inline SVG, no external files)."""
from __future__ import annotations

BG = "#0F0700"  # app background: petals are filled with it so lines behind them stay hidden
INK = "#EFE8DC"  # warm off-white, never pure white
ROSE = "#E8A1AC"  # light rose accent

_DEFS = f"""
<defs>
  <g id="leaf">
    <path d="M0,0 C9,-11 27,-15 42,-1 C33,2 30,4 26,7 C17,12 7,10 0,0 Z" fill="{BG}"/>
    <path d="M0,0 C14,-1 28,-1 40,-1"/>
    <path d="M9,-1 L14,-7 M17,-1 L23,-9 M25,-1 L31,-8 M33,-1 L37,-5"/>
    <path d="M9,0 L13,5 M17,0 L21,7 M25,0 L28,6"/>
  </g>
  <g id="rose">
    <path d="M-27,-3 C-28,-12 -22,-18 -16,-14 C-14,-26 14,-26 16,-14 C22,-18 29,-12 28,-3 C31,4 30,14 26,18 C20,26 8,30 0,29 C-8,30 -20,26 -26,18 C-30,14 -30,4 -27,-3 Z" fill="{BG}" stroke="none"/>
    <path d="M-16,-14 C-14,-26 14,-26 16,-14"/>
    <path d="M-16,-14 C-24,-16 -28,-10 -27,-3"/>
    <path d="M16,-14 C24,-17 29,-10 28,-3"/>
    <path d="M2,-8 C6,-9 8,-4 4,-2 C0,0 -5,-3 -3,-7 C-1,-12 8,-13 11,-8 C14,-3 10,4 4,5"/>
    <path d="M-10,-10 C-12,-2 -6,5 4,5"/>
    <path d="M11,-8 C14,-2 12,6 6,9"/>
    <path d="M-12,-15 C-6,-19 4,-19 9,-15"/>
    <path d="M-14,-4 C-14,8 -4,14 4,13 C12,12 16,4 15,-4"/>
    <path d="M-14,-4 C-24,-8 -30,0 -27,10 C-24,20 -12,24 -2,22"/>
    <path d="M-27,10 C-24,8 -20,8 -17,11"/>
    <path d="M15,-4 C25,-9 31,0 28,10 C25,20 14,24 4,22"/>
    <path d="M28,10 C25,8 21,8 18,11"/>
    <path d="M-12,22 C-6,29 8,30 14,23"/>
    <path d="M-6,28 C-10,32 -14,32 -16,30 M6,28 C10,32 14,32 16,30"/>
  </g>
  <g id="bud">
    <path d="M0,0 C-7,-6 -8,-16 0,-24 C8,-16 7,-6 0,0 Z" fill="{BG}"/>
    <path d="M0,-24 C-3,-15 -2,-7 0,0"/>
    <path d="M0,0 C-5,-2 -10,-6 -11,-13 M0,0 C5,-2 10,-6 11,-13 M0,0 C-1,-5 -1,-9 0,-12"/>
  </g>
  <g id="curl">
    <path d="M0,0 C-11,-6 -13,-21 -3,-25 C6,-28 11,-19 5,-15 C1,-13 -1,-18 2,-19"/>
  </g>
</defs>"""


def _svg(view_box: str, body: str, width: str, extra_style: str = "") -> str:
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{view_box}" style="width:{width};height:auto;{extra_style}" '
            f'fill="none" stroke="{INK}" stroke-width="1.3" stroke-linecap="round" stroke-linejoin="round" '
            f'aria-hidden="true">{_DEFS}{body}</svg>')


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
<use href="#leaf" transform="translate(116,192) rotate(205)"/>
<use href="#leaf" transform="translate(108,262) rotate(-20)"/>
<use href="#leaf" transform="translate(90,306) rotate(150) scale(0.8)"/>
<use href="#leaf" transform="translate(109,372) rotate(195)"/>
<use href="#leaf" transform="translate(103,432) rotate(-30)"/>
<use href="#leaf" transform="translate(97,492) rotate(205)"/>
<use href="#bud" transform="translate(131,214) rotate(20)"/>
<use href="#bud" transform="translate(85,444) rotate(-25) scale(0.9)"/>
<use href="#rose" transform="translate(118,68) scale(1.3)"/>
<use href="#rose" transform="translate(62,296) scale(1.05) rotate(-12)"/>
"""
    return _svg("20 20 160 540", body, width)


def sprig(width: str = "56px", style: str = "") -> str:
    """Small single rose on a short stem with two leaves."""
    body = """
<path d="M40,96 C36,80 44,66 40,52"/>
<use href="#leaf" transform="translate(39,78) rotate(-40) scale(0.7)"/>
<use href="#leaf" transform="translate(41,88) rotate(210) scale(0.6)"/>
<use href="#rose" transform="translate(40,32) scale(0.75)"/>
"""
    return _svg("8 6 64 94", body, width, style)


def divider(width: str = "100%") -> str:
    """Horizontal vine with a small bud in the middle."""
    body = """
<path d="M5,20 C60,8 110,32 160,20 C210,8 260,32 315,20"/>
<use href="#leaf" transform="translate(70,18) rotate(-25) scale(0.55)"/>
<use href="#leaf" transform="translate(250,22) rotate(155) scale(0.55)"/>
<use href="#curl" transform="translate(5,20) rotate(80) scale(0.6)"/>
<use href="#curl" transform="translate(315,20) scale(-0.6,0.6) rotate(80)"/>
<use href="#bud" transform="translate(160,20) scale(0.7)"/>
"""
    return _svg("0 0 320 40", body, width)
