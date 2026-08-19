# -*- coding: utf-8 -*-
"""Шаблон «классическая» двухсторонняя визитка.

Макет спроектирован в канонических 96x56 мм (1 юнит = 1mm) и масштабируется
группой scale(field_w/96, field_h/56) под фактический размер из CardSpec.
Линии реза рисуются в реальных координатах (вне группы) — для SVG-исходника.

Единственный источник геометрии: _front_geom/_back_geom возвращают по каждому
блоку rect (топ-лево, мм, без смещений) + описатель отрисовки. build_front/back
собирают SVG из тех же описателей, добавляя смещения из card.layout
(ручное расположение из редактора раскладки). block_rects(card, side) отдаёт
те же rect С учётом смещений — для редактора.

Цвета (решение по карточке): подзаголовок и слоган на лицевой — акцентные,
как заголовок на обороте (palette.accent); имя — palette.name; услуги/телефон — ink.
"""
from core import svglib as S
from core import qr_vec

CW, CH = 96.0, 56.0          # каноническое поле (мм)
CX = CW / 2                   # центр X

# QSvgRenderer «роняет» глифы при большом масштабе трансформации (замер в Qt:
# при 12 px/мм в строках 2.7–2.85 мм выпадают отдельные глифы, при 10 — чисто).
# Верхний масштаб превью и редактора раскладки: 10 px/мм — дальше карта
# меньше (поля фона холста), но текст всегда цел.
PREVIEW_PXMM_CAP = 10.0

# --- лицевая: вертикальные позиции (мм) ---
MONO_Y, MONO_W = 7.6, 25.5
NAME_Y, NAME_SZ, NAME_LEN = 37.2, 6.0, 31.5
TITLE_Y, TITLE_SZ, TITLE_LEN = 41.4, 2.85, 53.6
SLOGAN_Y, SLOGAN_SZ, SLOGAN_LEN = 46.2, 2.7, 75.5

# --- оборот ---
HEADER_Y, HEADER_SZ, HEADER_LEN = 7.4, 2.9, 80.5
SVC_TOP, SVC_LH, SVC_SZ = 11.6, 2.95, 2.5
LCOL_X, RCOL_X = 7.8, 53.7
ROLE_Y, ROLE_SZ = 37.4, 3.7
BNAME_Y, BNAME_SZ, BNAME_LEN = 42.1, 4.5, 25.3
PHONE_GLYPH_Y, PHONE_GLYPH_R = 44.9, 1.6
PHONE_X, PHONE_Y, PHONE_SZ = 12.4, 45.8, 2.9
EMAIL_Y, EMAIL_SZ = 49.0, 2.75
ADDRESS_Y, ADDRESS_SZ = 52.2, 2.75
QR_IG_X, QR_TG_X, QR_Y, QR_SZ = 62.65, 74.75, 45.88, 10.0

# Дефолт стиля текстовых блоков: (кегль мм, семья, базовый weight).
# Пользовательский стиль — card.style (см. card_model._clean_style);
# textLength блоков с фикс. шириной масштабируется пропорционально кеглю.
STYLE_BLOCKS = {
    "name": (NAME_SZ, "Playfair Display", 500),
    "title": (TITLE_SZ, "Playfair Display", 400),
    "slogan": (SLOGAN_SZ, "Playfair Display", 400),
    "header": (HEADER_SZ, "Playfair Display", 500),
    "services_left": (SVC_SZ, "Montserrat", 400),
    "services_right": (SVC_SZ, "Montserrat", 400),
    "role": (ROLE_SZ, "Playfair Display", 500),
    "bname": (BNAME_SZ, "Playfair Display", 500),
    "phone": (PHONE_SZ, "Montserrat", 500),
    "email": (EMAIL_SZ, "Montserrat", 400),
    "address": (ADDRESS_SZ, "Montserrat", 400),
    "burl": (ADDRESS_SZ, "Montserrat", 400),
}


def style_of(card, bid):
    """Стиль блока: (кегль мм, семья, bold, italic) — card.style с дефолтами."""
    size0, fam0, _w0 = STYLE_BLOCKS[bid]
    st = (getattr(card, "style", None) or {}).get(bid) or {}
    return (float(st.get("size", size0)), st.get("font", fam0),
            bool(st.get("bold", False)), bool(st.get("italic", False)))


def _scale_group(card):
    sx = card.spec.field_w / CW
    sy = card.spec.field_h / CH
    return f'<g transform="scale({sx:.6f} {sy:.6f})">'


# ---------- геометрия блоков (канонические мм, БЕЗ смещений) ----------

def _text_w(s, size, ls=0.0):
    """Оценка ширины текста без textLength (hit-area редактора, не печать)."""
    return len(s) * (size * 0.6 + ls) if s else 0.0


def _text_rect(x, y, s, size, anchor, length=0, ls=0.0):
    """Rect строки (топ-лево): по textLength или оценке ширины, по базлайну."""
    w = length if length > 0 else _text_w(s, size, ls)
    if anchor == "middle":
        x0 = x - w / 2
    elif anchor == "end":
        x0 = x - w
    else:
        x0 = x
    return (x0, y - size, w, size * 1.2)


def _front_geom(card):
    pal, fr = card.palette, card.front
    g = {}
    if fr.logo_d and fr.logo_w > 0:
        s = MONO_W / fr.logo_w
        g["logo"] = {"rect": (CX - MONO_W / 2, MONO_Y, MONO_W, fr.logo_h * s),
                     "desc": ("logo", fr.logo_d, s, CX - MONO_W / 2, MONO_Y, pal.accent)}
    size, fam, bold, ital = style_of(card, "name")
    size0, _f0, w0 = STYLE_BLOCKS["name"]
    ln = NAME_LEN * size / size0
    g["name"] = {"rect": _text_rect(CX, NAME_Y, fr.name, size, "middle", ln),
                 "desc": ("text", CX, NAME_Y, fr.name, fam, size, pal.name,
                          "middle", 0, 700 if bold else w0, ln, 1,
                          "italic" if ital else "normal")}
    size, fam, bold, ital = style_of(card, "title")
    size0, _f0, w0 = STYLE_BLOCKS["title"]
    ln = TITLE_LEN * size / size0
    g["title"] = {"rect": _text_rect(CX, TITLE_Y, fr.title, size, "middle", ln),
                  "desc": ("text", CX, TITLE_Y, fr.title, fam, size, pal.accent,
                           "middle", 0, 700 if bold else w0, ln, 1,
                           "italic" if ital else "normal")}
    size, fam, bold, ital = style_of(card, "slogan")
    size0, _f0, w0 = STYLE_BLOCKS["slogan"]
    ln = SLOGAN_LEN * size / size0
    g["slogan"] = {"rect": _text_rect(CX, SLOGAN_Y, fr.slogan, size, "middle", ln),
                   "desc": ("text", CX, SLOGAN_Y, fr.slogan, fam, size, pal.accent,
                            "middle", 0, 700 if bold else w0, ln, 0.9,
                            "italic" if ital else "normal")}
    return g


def _back_geom(card):
    pal, bk = card.palette, card.back
    g = {}
    size, fam, bold, ital = style_of(card, "header")
    size0, _f0, w0 = STYLE_BLOCKS["header"]
    ln = HEADER_LEN * size / size0
    g["header"] = {"rect": _text_rect(CX, HEADER_Y, bk.header, size, "middle", ln),
                   "desc": ("text", CX, HEADER_Y, bk.header, fam, size, pal.accent,
                            "middle", 0, 700 if bold else w0, ln, 1,
                            "italic" if ital else "normal")}
    for key, x in (("services_left", LCOL_X), ("services_right", RCOL_X)):
        items = getattr(bk, key)
        if items:
            size, fam, bold, ital = style_of(card, key)
            _s0, _f0, w0 = STYLE_BLOCKS[key]
            w = max(_text_w(t, size) for t in items)
            h = (len(items) - 1) * SVC_LH + size * 1.3
            g[key] = {"rect": (x, SVC_TOP - size, w, h),
                      "desc": ("column", x, SVC_TOP, list(items), SVC_LH, size,
                               pal.ink, fam, 700 if bold else w0,
                               "italic" if ital else "normal")}
    size, fam, bold, ital = style_of(card, "role")
    _s0, _f0, w0 = STYLE_BLOCKS["role"]
    g["role"] = {"rect": _text_rect(LCOL_X, ROLE_Y, bk.role, size, "start",
                                    ls=0.28),
                 "desc": ("text", LCOL_X, ROLE_Y, bk.role, fam, size, pal.accent,
                          "start", 0.28, 700 if bold else w0, 0, 1,
                          "italic" if ital else "normal")}
    size, fam, bold, ital = style_of(card, "bname")
    size0, _f0, w0 = STYLE_BLOCKS["bname"]
    ln = BNAME_LEN * size / size0
    g["bname"] = {"rect": _text_rect(LCOL_X, BNAME_Y, bk.name, size, "start", ln),
                  "desc": ("text", LCOL_X, BNAME_Y, bk.name, fam, size, pal.name,
                           "start", 0, 700 if bold else w0, ln, 1,
                           "italic" if ital else "normal")}
    # телефон: глиф (размер фиксированный) + текст — одним блоком
    size, fam, bold, ital = style_of(card, "phone")
    _s0, _f0, w0 = STYLE_BLOCKS["phone"]
    gx, gy, gr = LCOL_X + 1.1, PHONE_GLYPH_Y, PHONE_GLYPH_R
    x0 = min(gx - gr, PHONE_X)
    y0 = min(gy - gr, PHONE_Y - size)
    x1 = max(gx + gr, PHONE_X + _text_w(bk.phone, size))
    y1 = max(gy + gr, PHONE_Y + 0.25 * size)
    g["phone"] = {"rect": (x0, y0, x1 - x0, y1 - y0),
                  "desc": ("phone", gx, gy, gr, pal.accent,
                           PHONE_X, PHONE_Y, bk.phone, fam, size,
                           pal.ink, 700 if bold else w0,
                           "italic" if ital else "normal")}
    # email/address (v1.2): блок рисуется только при непустом тексте
    for bid, y, txt in (("email", EMAIL_Y, bk.email), ("address", ADDRESS_Y, bk.address)):
        if not txt:
            continue
        size, fam, bold, ital = style_of(card, bid)
        _s0, _f0, w0 = STYLE_BLOCKS[bid]
        g[bid] = {"rect": _text_rect(LCOL_X, y, txt, size, "start"),
                  "desc": ("text", LCOL_X, y, txt, fam, size, pal.ink,
                           "start", 0, 700 if bold else w0, 0, 1,
                           "italic" if ital else "normal")}
    # сайт (v1.2.2): строка адреса, конец правого поля; при переполнении
    # строки адрес и сайт сжимаются textLength пропорционально (зазор 2 мм)
    if bk.url:
        size, fam, bold, ital = style_of(card, "burl")
        _s0, _f0, w0 = STYLE_BLOCKS["burl"]
        urx = CW - LCOL_X
        asize = style_of(card, "address")[0] if bk.address else size
        aw0 = _text_w(bk.address, asize) if bk.address else 0.0
        uw0 = _text_w(bk.url, size)
        alen = ulen = 0.0
        if aw0 + uw0 + 2.0 > urx - LCOL_X:
            scale = (urx - LCOL_X - 2.0) / max(aw0 + uw0, 0.001)
            alen, ulen = aw0 * scale, uw0 * scale
        g["burl"] = {"rect": _text_rect(urx, ADDRESS_Y, bk.url, size, "end", ulen),
                     "desc": ("text", urx, ADDRESS_Y, bk.url, fam, size, pal.ink,
                              "end", 0, 700 if bold else w0, ulen, 1,
                              "italic" if ital else "normal")}
        if alen > 0 and "address" in g:
            d = list(g["address"]["desc"])
            d[11] = alen  # textLength: desc = (.., ls, weight, length, op, style)
            g["address"]["desc"] = tuple(d)
            x, y, _w, h = g["address"]["rect"]
            g["address"]["rect"] = (x, y, alen, h)
    if bk.qr_ig:
        g["qr_ig"] = {"rect": (QR_IG_X - QR_SZ / 2, QR_Y - QR_SZ / 2, QR_SZ, QR_SZ),
                      "desc": ("qr", bk.qr_ig, QR_IG_X, QR_Y, QR_SZ,
                               pal.qr, pal.bg, "ig")}
    if bk.qr_tg:
        g["qr_tg"] = {"rect": (QR_TG_X - QR_SZ / 2, QR_Y - QR_SZ / 2, QR_SZ, QR_SZ),
                      "desc": ("qr", bk.qr_tg, QR_TG_X, QR_Y, QR_SZ,
                               pal.qr, pal.bg, "tg")}
    return g


def block_rects(card, side):
    """Rect всех блоков стороны С смещениями из card.layout (канонические мм)."""
    geom = _front_geom(card) if side == "front" else _back_geom(card)
    off = (getattr(card, "layout", None) or {}).get(side, {})
    out = {}
    for bid, b in geom.items():
        dx, dy = off.get(bid, (0.0, 0.0))
        x, y, w, h = b["rect"]
        out[bid] = {"rect": (x + dx, y + dy, w, h), "desc": b["desc"]}
    return out


# ---------- отрисовка описателей (сдвиг dx/dy — канонические мм) ----------

def _svg_of(card, desc, dx, dy):
    """fam — уже реальное имя семьи (из стиля), weight/style — из стиля блока."""
    k = desc[0]
    if k == "text":
        _, x, y, s, fam, size, fill, anchor, ls, weight, length, op, style = desc
        return S.text(x + dx, y + dy, s, fam, size, fill, anchor,
                      ls=ls, weight=weight, length=length, op=op, style=style)
    if k == "column":
        _, x, y0, items, lh, size, fill, fam, weight, style = desc
        return S.column(x + dx, y0 + dy, items, lh, size, fill, fam,
                        weight=weight, style=style)
    if k == "logo":
        _, d, s, tx, ty, fill = desc
        return (f'<g transform="translate({tx + dx:.3f} {ty + dy:.3f}) scale({s:.6f})">'
                f'<path d="{d}" fill="{fill}" fill-rule="evenodd"/></g>')
    if k == "qr":
        _, url, cx, cy, size_mm, fill, bg, icon = desc
        qr = qr_vec.build_qr(url)
        gp, lr = S.qr_group(qr, cx + dx, cy + dy, size_mm, fill, bg)
        return gp + (S.ig_icon if icon == "ig" else S.tg_icon)(cx + dx, cy + dy, lr)
    if k == "phone":
        _, gx, gy, gr, accent, tx, ty, s, fam, tsz, ink, weight, style = desc
        return (S.phone_glyph(gx + dx, gy + dy, gr, accent)
                + S.text(tx + dx, ty + dy, s, fam, tsz, ink, "start",
                         weight=weight, style=style))
    raise ValueError(f"неизвестный описатель блока: {k!r}")


def _side_svg(card, side, guides):
    sp, pal = card.spec, card.palette
    bw, bh = sp.field_w, sp.field_h
    off = (card.layout or {}).get(side, {})
    bg_img = card.front.bg_image if side == "front" else card.back.bg_image
    p = [S.svg_open(bw, bh, pal.bg, sp.serif_family, sp.sans_family, bg_image=bg_img),
         _scale_group(card)]
    geom = _front_geom(card) if side == "front" else _back_geom(card)
    for bid, b in geom.items():
        dx, dy = off.get(bid, (0.0, 0.0))
        p.append(_svg_of(card, b["desc"], dx, dy))
    p.append('</g>')
    if guides:
        p.append(S.die_line(sp.bleed, sp.bleed, bw - sp.bleed, bh - sp.bleed, sp.corner_r))
    p.append('</svg>')
    return "".join(p)


def build_front(card, guides=True):
    return _side_svg(card, "front", guides)


def build_back(card, guides=True):
    return _side_svg(card, "back", guides)
