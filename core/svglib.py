# -*- coding: utf-8 -*-
"""Общие SVG-эмиттеры визитки. 1 user unit = 1mm.

Self-contained: шрифты вшиты @font-face + data: URI (core/fonts, OFL) —
никаких сетевых запросов. Chrome печатает PDF с настоящими шрифтами
(векторные глифы); в превью QSvgRenderer резолвит family по имени —
шрифты регистрируются через core.fonts.register_qt_fonts().
"""
from xml.sax.saxutils import escape, quoteattr

from core import fonts as _fonts

# ---------- фиксированные векторные контуры ----------
# Телефон (иконка в круге, viewBox 24x24, центр ~12,12)
PHONE_D = ("M6.62 10.79 c1.44 2.83 3.76 5.14 6.59 6.59 l2.2 -2.2 c.27 -.27 .67 -.36 1.02 -.24"
           "1.12 .37 2.33 .57 3.57 .57 .55 0 1 .45 1 1 V20 c0 .55 -.45 1 -1 1 -9.39 0 -17 -7.61"
           "-17 -17 0 -.55 .45 -1 1 -1 h3.5 c.55 0 1 .45 1 1 0 1.25 .2 2.45 .57 3.57 .11 .35"
           ".03 .74 -.25 1.02 l-2.2 2.2 z")

# Самолётик Telegram (Bootstrap Icons "telegram", viewBox 16x16, центр (8,8))
TG_PLANE = ("M8.287 5.906q-1.168.486-4.666 2.01-.567.225-.595.442c-.03.243.275.339.69.47"
            "l.175.055c.408.133.958.288 1.243.294q.39.01.868-.32 3.269-2.206 3.374-2.23"
            "c.05-.012.12-.026.166.016s.042.12.037.141c-.03.129-1.227 1.241-1.846 1.817"
            "-.193.18-.33.307-.358.336a8 8 0 0 1-.188.186c-.38.366-.664.64.015 1.088"
            ".327.216.589.393.85.571.284.194.568.387.936.629q.14.092.27.187c.331.236"
            ".63.448.997.414.214-.02.435-.22.547-.82.265-1.417.786-4.486.906-5.751"
            "a1.4 1.4 0 0 0-.013-.315.34.34 0 0 0-.114-.217.53.53 0 0 0-.31-.093"
            "c-.3.005-.763.166-2.984 1.09")

# Моно-цвет Instagram (вектор; градиент Chrome растрирует в PDF, а моно-цвет остаётся вектором)
IG_SOLID = "#962FBF"


def svg_open(bw, bh, bg, serif, sans, font_css=None, bg_image=""):
    """<svg> + defs/style + фон. bw/bh — размер поля с вылетом (мм).
    Шрифты — встроенные @font-face (см. core/fonts); font_css="" — без <style>
    («кривые»: шрифтов в SVG нет).
    bg_image — data URI PNG (фон-текстура с фото): вместо сплошного rect."""
    css = _fonts.font_face_css() if font_css is None else font_css
    style = f'<defs><style>{css}</style></defs>' if css else ""
    xlink = ' xmlns:xlink="http://www.w3.org/1999/xlink"' if bg_image else ""
    if bg_image:
        bg_el = (f'<image x="0" y="0" width="{bw:g}" height="{bh:g}" '
                 f'preserveAspectRatio="none" href="{bg_image}"/>')
    else:
        bg_el = f'<rect x="0" y="0" width="{bw:g}" height="{bh:g}" fill="{bg}"/>'
    return (f'<svg xmlns="http://www.w3.org/2000/svg"'
            f'{xlink} '
            f'xmlns:inkscape="http://www.inkscape.org/namespaces/inkscape" '
            f'viewBox="0 0 {bw:g} {bh:g}" width="{bw:g}mm" height="{bh:g}mm">'
            f'{style}{bg_el}')


def die_line(tx0, ty0, tx1, ty1, r=3):
    """Линия реза (пунктир) + контрольные насечки по углам. Не печатается (в PDF их нет)."""
    m = []
    for (gx, gy, dx, dy) in [(tx0, ty0, -1, -1), (tx1, ty0, 1, -1),
                             (tx0, ty1, -1, 1), (tx1, ty1, 1, 1)]:
        m.append(f'<line x1="{gx:g}" y1="{gy:g}" x2="{gx + 10 * dx:.1f}" y2="{gy:g}" '
                 f'stroke="#9aa" stroke-width="0.15"/>')
        m.append(f'<line x1="{gx:g}" y1="{gy:g}" x2="{gx:g}" y2="{gy + 8 * dy:.1f}" '
                 f'stroke="#9aa" stroke-width="0.15"/>')
    return ('<g id="guides" inkscape:label="guides">'
            f'<rect x="{tx0:g}" y="{ty0:g}" width="{tx1 - tx0:g}" height="{ty1 - ty0:g}" '
            f'rx="{r:g}" fill="none" stroke="#8899aa" stroke-width="0.18" stroke-dasharray="1.2 0.9"/>'
            + "".join(m) + '</g>')


def text(x, y, s, fam, size, fill, anchor="start", ls=0, weight=400, length=0, op=1,
         style="normal"):
    """Одна строка текста. length (textLength) — принудительная ширина (mm).
    style — "normal" | "italic"; weight — число (переменные TTF закрывают ось wght)."""
    a = []
    if ls:
        a.append(f'letter-spacing="{ls:.3f}"')
    if style != "normal":
        a.append(f'font-style="{style}"')
    if op != 1:
        a.append(f'opacity="{op}"')
    tl = f' textLength="{length:g}" lengthAdjust="spacingAndGlyphs"' if length else ""
    return (f'<text x="{x:.3f}" y="{y:.3f}" font-family={quoteattr(fam)} font-size="{size:g}" '
            f'fill="{fill}" text-anchor="{anchor}" font-weight="{weight}"'
            f'{(" " + " ".join(a)) if a else ""}{tl}>{escape(s)}</text>')


def column(x, y0, items, lh, size, fill, fam, weight=400, style="normal"):
    """Колонка построчного списка (услуги). Топ-выравнивание, шаг lh."""
    return "".join(text(x, y0 + i * lh, t, fam, size, fill, "start",
                        weight=weight, style=style)
                   for i, t in enumerate(items))


def qr_group(qr, cx, cy, size_mm, fill, bg):
    """QR (path из build_qr) по центру (cx,cy) + светлый кружок под логотип.
    Возвращает (svg, r_кружка) — r для размещения иконки соцсети."""
    N = qr["N"]
    d = qr["d"]
    qs = size_mm / N
    tlx = cx - N * qs / 2
    tly = cy - N * qs / 2
    logo_r = 0.30 * size_mm / 2
    return (f'<path d="{d}" transform="translate({tlx:.4f} {tly:.4f}) scale({qs:.6f})" fill="{fill}"/>'
            f'<circle cx="{cx:.3f}" cy="{cy:.3f}" r="{logo_r:.3f}" fill="{bg}"/>', logo_r)


def ig_icon(cx, cy, r):
    s = r * 0.62
    sw = s * 0.21
    return (f'<g transform="translate({cx:.3f} {cy:.3f})">'
            f'<rect x="{-s:.3f}" y="{-s:.3f}" width="{2 * s:.3f}" height="{2 * s:.3f}" '
            f'rx="{0.42 * s:.3f}" fill="none" stroke="{IG_SOLID}" stroke-width="{sw:.3f}"/>'
            f'<circle r="{0.60 * s:.3f}" fill="none" stroke="{IG_SOLID}" stroke-width="{sw:.3f}"/>'
            f'<circle cx="{0.60 * s:.3f}" cy="{-0.60 * s:.3f}" r="{0.135 * s:.3f}" '
            f'fill="{IG_SOLID}"/></g>')


def tg_icon(cx, cy, r):
    s = r * 0.98
    sc = s / 8.0
    return (f'<g transform="translate({cx:.3f} {cy:.3f})">'
            f'<circle r="{s:.3f}" fill="#2AABEE"/>'
            f'<path d="{TG_PLANE}" fill="#FFFFFF" transform="scale({sc:.4f}) translate(-8 -8)"/></g>')


def phone_glyph(cx, cy, r, accent):
    sc = 1.32 * r / 24
    return (f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="{accent}"/>'
            f'<g transform="translate({cx - 12 * sc:.3f} {cy - 12 * sc:.3f}) scale({sc:.4f})">'
            f'<path d="{PHONE_D}" fill="#fff"/></g>')
