"""Build the plinth logo files: the wave mark and the "plinth" wordmark.

The wordmark text is converted to outlines, so the SVG files need no font.

    pip install fonttools uharfbuzz resvg-py
    python -m fontTools.varLib.instancer "Outfit[wght].ttf" wght=500 -o Outfit-Medium.ttf
    python tools/make_logo.py --font Outfit-Medium.ttf      # → docs/assets/logo, system/plymouth

Font: Outfit (SIL Open Font License 1.1), https://github.com/google/fonts/tree/main/ofl/outfit
"""
from __future__ import annotations

import argparse
import math
import os

INK_LIGHT = "#1c1c1e"     # on light backgrounds
INK_DARK = "#f4f1ec"      # on dark backgrounds (warm white, like the display)
AVATAR_BG = "#111113"

# The wave: two periods, small – big – big – small, as one smooth curve.
WAVE_ASPECT = 2.8         # width : peak-to-peak height of the big half waves


def wave_y(t: float) -> float:
    """t 0..1 → y (−1..1, up = negative). Sine with an envelope that swells and fades."""
    env = 0.3 + 0.7 * math.sin(math.pi * t) ** 4
    return -math.sin(4 * math.pi * t) * env


_PEAK = max(abs(wave_y(i / 2000)) for i in range(2001))


def wave_path(x0: float, y_mid: float, width: float) -> str:
    """Smooth path (Catmull-Rom → cubic Béziers) of the wave from x0, centred on y_mid."""
    h = width / WAVE_ASPECT / 2 / _PEAK            # scale so the big peaks are width/ASPECT apart
    n = 96
    pts = [(x0 + width * i / n, y_mid + h * wave_y(i / n)) for i in range(n + 1)]
    d = f"M{pts[0][0]:.1f} {pts[0][1]:.1f}"
    for i in range(n):
        p0 = pts[max(i - 1, 0)]
        p1, p2 = pts[i], pts[i + 1]
        p3 = pts[min(i + 2, n)]
        c1 = (p1[0] + (p2[0] - p0[0]) / 6, p1[1] + (p2[1] - p0[1]) / 6)
        c2 = (p2[0] - (p3[0] - p1[0]) / 6, p2[1] - (p3[1] - p1[1]) / 6)
        d += f"C{c1[0]:.1f} {c1[1]:.1f} {c2[0]:.1f} {c2[1]:.1f} {p2[0]:.1f} {p2[1]:.1f}"
    return d


def text_outline(font_path: str, text: str):
    """Glyph outlines of text (shaped with HarfBuzz, so kerning is right). y points down, baseline at 0."""
    import uharfbuzz as hb
    from fontTools.pens.svgPathPen import SVGPathPen
    from fontTools.pens.transformPen import TransformPen
    from fontTools.ttLib import TTFont

    blob = hb.Blob.from_file_path(font_path)
    face = hb.Face(blob)
    font = hb.Font(face)
    buf = hb.Buffer()
    buf.add_str(text)
    buf.guess_segment_properties()
    hb.shape(font, buf, {"kern": True, "liga": False})

    tt = TTFont(font_path)
    gs = tt.getGlyphSet()
    order = tt.getGlyphOrder()
    pen = SVGPathPen(gs)
    x = 0
    for info, pos in zip(buf.glyph_infos, buf.glyph_positions):
        name = order[info.codepoint]
        gs[name].draw(TransformPen(pen, (1, 0, 0, -1, x + pos.x_offset, -pos.y_offset)))
        x += pos.x_advance
    hhea = tt["hhea"]
    return pen.getCommands(), x, tt["head"].unitsPerEm, hhea.ascent, hhea.descent


def glyph_width(tt, name: str) -> float:
    from fontTools.pens.boundsPen import BoundsPen
    gs = tt.getGlyphSet()
    pen = BoundsPen(gs)
    gs[name].draw(pen)
    return pen.bounds[2] - pen.bounds[0]


def bbox_of(d: str):
    from fontTools.pens.boundsPen import BoundsPen
    from fontTools.svgLib.path import parse_path
    pen = BoundsPen(None)
    parse_path(d, pen)
    return pen.bounds   # xmin, ymin, xmax, ymax


def svg(w, h, body, title="plinth"):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w:.0f} {h:.0f}" role="img">'
            f'<title>{title}</title>{body}</svg>\n')


def wave_el(d, sw, color):
    return (f'<path d="{d}" fill="none" stroke="{color}" stroke-width="{sw:.1f}" '
            f'stroke-linecap="round" stroke-linejoin="round"/>')


def build(font: str, out: str, splash: str | None = None):
    from fontTools.ttLib import TTFont
    os.makedirs(out, exist_ok=True)
    text_d, adv, upm, asc, desc = text_outline(font, "plinth")
    tt = TTFont(font)
    xh = tt["OS/2"].sxHeight
    stem = glyph_width(tt, "l")         # stem width of the letters

    # Wave: peak-to-peak as high as the x-height, centred on it, stroke = letter stem.
    sw = stem * 0.85                  # a touch lighter than the letters, keeps the peaks round
    ww = xh * 0.75 * WAVE_ASPECT
    gap = xh * 0.42
    wd = wave_path(sw / 2, -xh / 2, ww)
    tx0 = bbox_of(text_d)[0]
    shift_text = (sw + ww + gap) - tx0
    from fontTools.pens.svgPathPen import SVGPathPen
    from fontTools.pens.transformPen import TransformPen
    from fontTools.svgLib.path import parse_path
    p = SVGPathPen(None)
    parse_path(text_d, TransformPen(p, (1, 0, 0, 1, shift_text, 0)))
    td = p.getCommands()

    tx0, ty0, tx1, ty1 = bbox_of(td)
    wx0, wy0, wx1, wy1 = bbox_of(wd)
    x0, y0 = min(tx0, wx0 - sw / 2), min(ty0, wy0 - sw / 2)
    x1, y1 = max(tx1, wx1 + sw / 2), max(ty1, wy1 + sw / 2)
    m = 0.08 * upm
    W, H = x1 - x0 + 2 * m, y1 - y0 + 2 * m
    shift = f'transform="translate({m - x0:.1f} {m - y0:.1f})"'

    def wordmark(color):
        return svg(W, H, f'<g {shift}>{wave_el(wd, sw, color)}<path d="{td}" fill="{color}"/></g>')

    files = {
        "logo-light.svg": wordmark(INK_LIGHT),
        "logo-dark.svg": wordmark(INK_DARK),
        "logo.svg": wordmark("currentColor"),
    }

    def square(side, wave_w, stroke, bg=None, ink="currentColor", rx=0):
        d = wave_path((side - wave_w) / 2, side / 2, wave_w)
        body = f'<rect width="{side}" height="{side}" rx="{rx}" fill="{bg}"/>' if bg else ""
        return svg(side, side, body + wave_el(d, stroke, ink))

    # mark alone, cropped tightly around the wave (same proportions as in the wordmark)
    mw = 100.0
    msw = mw / ww * sw
    md = wave_path(msw, 0, mw)
    bx0, by0, bx1, by1 = bbox_of(md)
    mpad = msw / 2 + 1
    mshift = f'transform="translate({mpad - bx0 + 0:.1f} {mpad - by0:.1f})"'
    mW, mH = bx1 - bx0 + 2 * mpad, by1 - by0 + 2 * mpad
    for name, ink in (("mark.svg", "currentColor"), ("mark-light.svg", INK_LIGHT), ("mark-dark.svg", INK_DARK)):
        files[name] = svg(mW, mH, f'<g {mshift}>{wave_el(md, msw, ink)}</g>')
    # favicon: bolder, on a rounded tile, readable at 16 px
    files["favicon.svg"] = square(64, 46, 46 / ww * sw * 1.45, bg=AVATAR_BG, ink=INK_DARK, rx=14)
    # avatar for the GitHub organisation
    files["avatar.svg"] = square(512, 330, 330 / ww * sw * 1.15, bg=AVATAR_BG, ink=INK_DARK)

    # GitHub: social preview images (1280 × 640) with a line of text under the logo
    def social(subtitle):
        sw_, sh_ = 1280, 640
        k = 560 / W                                      # logo 560 px wide
        sub_d, sub_adv, *_ = text_outline(font, subtitle)
        sk = 34 / upm                                    # subtitle 34 px
        lx, ly = (sw_ - W * k) / 2, 250 - H * k / 2
        sx, sy = (sw_ - sub_adv * sk) / 2, 420
        return svg(sw_, sw_ // 2,
                   f'<rect width="{sw_}" height="{sh_}" fill="{AVATAR_BG}"/>'
                   f'<g transform="translate({lx:.1f} {ly:.1f}) scale({k:.5f})"><g {shift}>'
                   f'{wave_el(wd, sw, INK_DARK)}<path d="{td}" fill="{INK_DARK}"/></g></g>'
                   f'<g transform="translate({sx:.1f} {sy:.1f}) scale({sk:.5f})"><path d="{sub_d}" fill="#8e8e93"/></g>')
    files["social-plinth.svg"] = social("A record stand that listens")
    files["social-plinth-hardware.svg"] = social("Enclosure, print files and build guide")
    files["social-plinth-plugins.svg"] = social("Plugin catalog")

    for name, content in files.items():
        with open(os.path.join(out, name), "w") as f:
            f.write(content)

    if splash:
        # For the boot splash (system/make_splash.py): the text alone, and where the wave goes, in the same units
        import json
        os.makedirs(splash, exist_ok=True)
        with open(os.path.join(splash, "wordmark.svg"), "w") as f:
            f.write(svg(W, H, f'<g {shift}><path d="{td}" fill="{INK_DARK}"/></g>'))
        dx, dy = m - x0, m - y0
        geo = {"size": [round(W, 1), round(H, 1)], "ink": INK_DARK,
               "wave": {"x0": round(sw / 2 + dx, 1), "y_mid": round(-xh / 2 + dy, 1), "width": round(ww, 1),
                        "half_height": round(ww / WAVE_ASPECT / 2 / _PEAK, 2), "stroke": round(sw, 1),
                        "envelope": [0.3, 0.7, 4]}}
        with open(os.path.join(splash, "logo.json"), "w") as f:
            json.dump(geo, f, indent=1)

    try:
        import resvg_py
    except ImportError:
        print("resvg-py missing – SVG only")
        return
    renders = {"logo-light.png": ("logo-light.svg", 1200), "logo-dark.png": ("logo-dark.svg", 1200),
               "avatar.png": ("avatar.svg", 512), "favicon-32.png": ("favicon.svg", 32),
               "avatar-1024.png": ("avatar.svg", 1024), "favicon-180.png": ("favicon.svg", 180),
               "social-plinth.png": ("social-plinth.svg", 1280),
               "social-plinth-hardware.png": ("social-plinth-hardware.svg", 1280),
               "social-plinth-plugins.png": ("social-plinth-plugins.svg", 1280)}
    for png, (src, width) in renders.items():
        data = resvg_py.svg_to_bytes(svg_path=os.path.join(out, src), width=width)
        with open(os.path.join(out, png), "wb") as f:
            f.write(bytes(data))
    print(f"wordmark {W:.0f} × {H:.0f} units; files in {out}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--font", required=True, help="Outfit Medium (static instance at wght=500)")
    ap.add_argument("--out", default="docs/assets/logo")
    ap.add_argument("--splash", default="system/plymouth", help="where the boot splash gets wordmark.svg + logo.json")
    a = ap.parse_args()
    build(a.font, a.out, a.splash)
