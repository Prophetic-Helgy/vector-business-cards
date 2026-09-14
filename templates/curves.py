# -*- coding: utf-8 -*-
"""PDF «в кривые»: та же геометрия classic, но весь <text> -> <path>.

fontTools: переменные TTF из fonts/ инстансируются по оси wght (400/500/700;
italic — из файлов -Italic). Итоговый SVG содержит нуль <text> и нуль
@font-face — PDF с самим вектором, без встроенных шрифтов и живого текста.
Геометрия и описатели блоков — те же, что в classic (переиспользуем geom).
"""
import os
import re

from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.pens.transformPen import TransformPen
from fontTools.ttLib import TTFont
from fontTools.varLib import instancer

import config
from core import fonts as F
from core import svglib as S
from templates import classic

_font_cache = {}


def _load_font(family, style, wght):
    """TTFont, зафиксированный на wght (кэш на процесс — инстанс ~0.5 c)."""
    key = (family, style, wght)
    if key not in _font_cache:
        path = os.path.join(config.FONTS_DIR, F.FONT_FILES[(family, style)])
        f = TTFont(path)
        if "fvar" in f:
            f = instancer.instantiateVariableFont(f, {"wght": int(wght)}, inplace=False)
        _font_cache[key] = f
    return _font_cache[key]


_NUM = re.compile(r"-?\d+\.\d{5,}")


def _round4(s):
    """Лишние хвосты float'ов (13+ знаков) -> 4 знака. Точность 0.0001 мм."""
    return _NUM.sub(lambda m: f"{float(m.group(0)):.4f}".rstrip("0").rstrip("."), s)


def _glyph_path(s, x, y, fam, size, wght, style, anchor="start", ls=0.0, length=0.0):
    """<path> строки: базлайн в (x, y) мм, кегль size мм.

    ls (letter-spacing) и length (textLength) — та же семантика, что в svglib.text:
    length растягивает advances пропорционально на точную ширину.
    x — точка по anchor (start/middle/end).
    """
    font = _load_font(fam, style, wght)
    upm = font["head"].unitsPerEm
    sc = size / upm                      # мм на шрифтовую единицу
    glyf = font.getGlyphSet()
    cmap = font.getBestCmap()
    hmtx = font["hmtx"]
    names = [cmap.get(ord(c)) for c in s]
    advs = [hmtx[n][0] * sc for n in names]
    # позиции по базлайну (mm): advance + letter-spacing после каждой буквы
    offs = [0.0]
    for a in advs:
        offs.append(offs[-1] + a + ls)
    w_natural = offs[-1] - ls            # без хвостового spacing
    k = (length / w_natural) if (length and w_natural > 0) else 1.0
    total = w_natural * k
    if anchor == "middle":
        x0 = x - total / 2
    elif anchor == "end":
        x0 = x - total
    else:
        x0 = x
    parts = []
    for i, n in enumerate(names):
        if not n:
            continue
        pen = SVGPathPen(glyf)
        tpen = TransformPen(pen, (sc, 0, 0, -sc, x0 + offs[i] * k, y))
        glyf[n].draw(tpen)
        d = pen.getCommands()
        if d:
            parts.append(d)
    return _round4("".join(parts))


def text_width(s, fam, size, wght=400, style="normal", ls=0.0):
    """Натуральная ширина строки, мм — та же математика advances, что в
    _glyph_path (автоподгонка кегля и переносы во «Флаере»)."""
    font = _load_font(fam, style, wght)
    upm = font["head"].unitsPerEm
    sc = size / upm
    cmap = font.getBestCmap()
    hmtx = font["hmtx"]
    w = sum(hmtx[n][0] * sc for n in (cmap.get(ord(c)) for c in s) if n)
    return w + ls * max(len(s) - 1, 0)


def _text_el(s, x, y, fam, size, fill, anchor, ls, weight, length, op, style):
    d = _glyph_path(s, x, y, fam, size, weight, style, anchor, ls, length)
    if not d:
        return ""
    opa = f' opacity="{op}"' if op != 1 else ""
    return f'<path d="{d}" fill="{fill}" fill-rule="nonzero"{opa}/>'


def _svg_of(card, desc, dx, dy):
    k = desc[0]
    if k == "text":
        _, x, y, s, fam, size, fill, anchor, ls, weight, length, op, style = desc
        return _text_el(s, x + dx, y + dy, fam, size, fill, anchor, ls,
                        weight, length, op, style)
    if k == "column":
        _, x, y0, items, lh, size, fill, fam, weight, style = desc
        return "".join(_text_el(t, x + dx, y0 + dy + i * lh, fam, size, fill,
                                "start", 0, weight, 0, 1, style)
                       for i, t in enumerate(items))
    if k == "phone":
        _, gx, gy, gr, accent, tx, ty, s, fam, tsz, ink, weight, style = desc
        return (S.phone_glyph(gx + dx, gy + dy, gr, accent)
                + _text_el(s, tx + dx, ty + dy, fam, tsz, ink, "start", 0,
                           weight, 0, 1, style))
    if k in ("logo", "qr"):
        return classic._svg_of(card, desc, dx, dy)
    raise ValueError(f"неизвестный описатель блока: {k!r}")


def _side_svg(card, side, guides):
    sp, pal = card.spec, card.palette
    off = (card.layout or {}).get(side, {})
    # без @font-face вообще: шрифтов в кривом SVG нет
    bg_img = card.front.bg_image if side == "front" else card.back.bg_image
    p = [S.svg_open(sp.field_w, sp.field_h, pal.bg, sp.serif_family, sp.sans_family,
                    font_css="", bg_image=bg_img),
         classic._scale_group(card)]
    geom = classic._front_geom(card) if side == "front" else classic._back_geom(card)
    for bid, b in geom.items():
        dx, dy = off.get(bid, (0.0, 0.0))
        p.append(_svg_of(card, b["desc"], dx, dy))
    p.append("</g>")
    if guides:
        p.append(S.die_line(sp.bleed, sp.bleed, sp.field_w - sp.bleed,
                            sp.field_h - sp.bleed, sp.corner_r))
    p.append("</svg>")
    return "".join(p)


def build_front_curves(card, guides=True):
    return _side_svg(card, "front", guides)


def build_back_curves(card, guides=True):
    return _side_svg(card, "back", guides)
