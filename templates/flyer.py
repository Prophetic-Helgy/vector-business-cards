# -*- coding: utf-8 -*-
"""Флаер (по умолчанию A6): обе стороны — print-ready SVG, весь текст в кривые.

Механика (та же, что отработана на A6-буклете):
- фото на всё поле — cover-crop под поле с вылетом, 300 dpi, ночные градиенты
  читабельности ЗАПЕЧЕНЫ в пиксели (Chrome растрирует SVG-градиенты/фильтры —
  векторных полутоновых накладок в PDF не бывает);
- купон-«матовое стекло» — кроп-под-плашку + гауссово размытие + подмешивка
  светлого tint + скругление альфа-маской (PNG data URI; доля фото share —
  сохраняемая «прозрачность»);
- набор: автоподгонка кегля шагом 0.25 мм под ширину полосы, жадный перенос
  слов; метрики — templates.curves.text_width (единая математика с _glyph_path);
- лицевая: контент автоцентрируется по вертикали (поля сверху/снизу от реза
  равны; фон на сдвиг не реагирует — он от края до края);
- оборот: лёгкий блюр фона + затенение, логотип/бренд, прайс в 2 колонки,
  телефон + 2 QR на белой плашке: QR ТОЛЬКО чёрным по белому — обязательное
  условие сканирования.

Цвета — только из FlyerPalette (модель core/flyer_model). Нет фото — фолбэк
сплошной тёмный фон (генератор не падает).

build_front(flyer, guides) -> str SVG.
build_back(flyer, guides)  -> (str SVG, centers) — centers = [(cx, cy, size)…]
для verify.decode_qr_regions (порядок: IG, TG).
"""
import base64

import cv2
import numpy as np

from core import qr_vec, svglib as S
from templates import curves

SERIF, SANS = "Playfair Display", "Montserrat"

MARGIN = 12.0            # мм контент-поля от реза (с учётом вылета)
FALL_FRONT = "#2A2830"   # фолбэк-фон лицевой без фото (нейтрально-тёмный)
FALL_BACK = "#232127"    # фолбэк-фон оборота
QR_SIZE = 11.5           # мм сторона QR (для вёрстки и декода)
PRICE_TOP = 47.4         # мм первый базлайн прайса


# ---------- метрики/текст в кривые ----------

def text_w(s, fam, size, wght=400, style="normal", ls=0.0):
    return curves.text_width(s, fam, size, wght, style, ls)


def fit_size(s, fam, wght, max_w, size, style="normal", ls=0.0, floor=2.2):
    """Кегль, при котором строка влезает в max_w (шаг 0.25 мм)."""
    while size > floor and text_w(s, fam, size, wght, style, ls) > max_w:
        size -= 0.25
    return round(size, 2)


def wrap(s, fam, wght, max_w, size, style="normal"):
    """Жадный перенос на строки <= max_w."""
    words, lines, cur = s.split(), [], ""
    for wd in words:
        t = (cur + " " + wd).strip()
        if text_w(t, fam, size, wght, style) <= max_w or not cur:
            cur = t
        else:
            lines.append(cur)
            cur = wd
    if cur:
        lines.append(cur)
    return lines


def T(s, x, y, fam, size, fill, wght=400, anchor="middle", ls=0.0,
      style="normal", op=1.0):
    """Строка текста в кривые: <path> без шрифтов (как templates/curves)."""
    if not s:
        return ""
    d = curves._glyph_path(s, x, y, fam, size, wght, style, anchor, ls)
    if not d:
        return ""
    return (f'<path d="{d}" fill="{fill}" fill-rule="nonzero"'
            + (f' opacity="{op:g}"' if op != 1 else "") + "/>")


def multiline(lines, x, y0, lh, fam, size, fill, wght=400, anchor="middle",
              op=1.0, style="normal"):
    return "".join(T(t, x, y0 + i * lh, fam, size, fill, wght, anchor,
                     style=style, op=op) for i, t in enumerate(lines))


# ---------- фото: data URI -> пиксели -> data URI ----------

def _bgr(uri):
    """base64 data URI -> BGR ndarray (или None). np.fromfile-совместимый путь:
    декод из памяти, кириллические имена не мешают."""
    if not uri or "," not in uri:
        return None
    try:
        raw = base64.b64decode(uri.split(",", 1)[1])
        return cv2.imdecode(np.frombuffer(raw, dtype=np.uint8), cv2.IMREAD_COLOR)
    except Exception:
        return None


def _bake_band(im, y0_mm, y1_mm, h_mm, op0, op1, color=(22, 24, 36)):
    """Ночная полоса-градиент, запечённая в пиксели (Chrome растровит
    SVG linearGradient — векторные накладки в PDF невозможны)."""
    hp = im.shape[0]
    y0, y1 = max(int(y0_mm * hp / h_mm), 0), min(int(y1_mm * hp / h_mm), hp)
    if y1 <= y0:
        return
    op = np.linspace(op0, op1, y1 - y0)[:, None, None].astype(np.float32)
    col = np.array(color, np.float32)[None, None, :]
    im[y0:y1] = (im[y0:y1] * (1 - op) + col * op).astype(np.uint8)


def _prep(im, w_mm, h_mm, dpi=300, bias=0.5, night=None, blur=0.0):
    """cover-crop под rect (bias — кроп по вертикали 0..1), ресайз под dpi,
    блюр (sigma px), ночные полосы (mm-координаты y0,y1 + opacity кром op0,op1)."""
    h, w = im.shape[:2]
    ar_t, ar_s = w_mm / h_mm, w / h
    if ar_s > ar_t:                       # шире цели — режем бока
        cw = max(int(h * ar_t), 1)
        im = im[:, (w - cw) // 2:(w - cw) // 2 + cw]
    else:                                 # выше цели — режем верх/низ
        ch = max(int(w / ar_t), 1)
        y0 = int((h - ch) * max(0.0, min(1.0, bias)))
        im = im[y0:y0 + ch]
    tw, th = int(w_mm / 25.4 * dpi), int(h_mm / 25.4 * dpi)
    if im.shape[1] > tw or im.shape[0] > th:
        im = cv2.resize(im, (tw, th), interpolation=cv2.INTER_AREA)
    if blur > 0:
        im = cv2.GaussianBlur(im, (0, 0), blur)
    for (y0, y1, o0, o1) in (night or ()):
        _bake_band(im, y0, y1, h_mm, o0, o1)
    return im


def _jpg_uri(im, quality=88):
    ok, buf = cv2.imencode(".jpg", im, [int(cv2.IMWRITE_JPEG_QUALITY), quality])
    if not ok:
        return ""
    return "data:image/jpeg;base64," + base64.b64encode(buf.tobytes()).decode("ascii")


def _glass_uri(base, x_mm, y_mm, w_mm, h_mm, dpi=300, sigma=16.0,
               tint=(238, 240, 242), share=0.45, r_mm=3.4):
    """«Матовое стекло»: кроп того же подготовленного поля под плашку, сильное
    гауссово размытие, смесь со светлым tint (share — доля фото, сохраняемая
    прозрачность), скругление альфа-маской. PNG data URI ('' при сбое)."""
    try:
        s = dpi / 25.4
        x0, y0 = max(int(round(x_mm * s)), 0), max(int(round(y_mm * s)), 0)
        w0, h0 = int(round(w_mm * s)), int(round(h_mm * s))
        hI, wI = base.shape[:2]
        crop = base[y0:min(y0 + h0, hI), x0:min(x0 + w0, wI)].astype(np.float32)
        hh, ww = crop.shape[:2]
        mix = cv2.GaussianBlur(crop, (0, 0), sigma) * share \
            + np.array(tint, np.float32) * (1.0 - share)
        rgba = cv2.cvtColor(mix.astype(np.uint8), cv2.COLOR_BGR2BGRA)
        r = int(r_mm * s)
        mask = np.zeros((hh, ww), np.uint8)
        cv2.rectangle(mask, (r, 0), (ww - 1 - r, hh - 1), 250, -1)
        cv2.rectangle(mask, (0, r), (ww - 1, hh - 1 - r), 250, -1)
        for cx, cy in ((r, r), (ww - 1 - r, r), (r, hh - 1 - r), (ww - 1 - r, hh - 1 - r)):
            cv2.circle(mask, (cx, cy), r, 250, -1)
        rgba[:, :, 3] = mask
        ok, buf = cv2.imencode(".png", rgba)
        if not ok:
            return ""
        return "data:image/png;base64," + base64.b64encode(buf.tobytes()).decode("ascii")
    except Exception:
        return ""


def img_el(uri, x, y, w, h):
    return (f'<image x="{x:g}" y="{y:g}" width="{w:g}" height="{h:g}" '
            f'preserveAspectRatio="none" href="{uri}"/>')


def rrect(x, y, w, h, r, fill, op=1.0, stroke="", sw=0.0, dash=""):
    a = [f'x="{x:g}" y="{y:g}" width="{w:g}" height="{h:g}" rx="{r:g}"']
    a.append(f'fill="{fill}"' if fill else 'fill="none"')
    if op != 1:
        a.append(f'opacity="{op:g}"')
    if stroke:
        a.append(f'stroke="{stroke}" stroke-width="{sw:g}"')
        if dash:
            a.append(f'stroke-dasharray="{dash}"')
    return f'<rect {" ".join(a)}/>'


# ---------- декор ----------

def logo_el(cx, cy, h_mm, back, pal):
    """Логотип оборота: трассированный path из «Исходника»; фолбэк — монограмма
    из инициалов бренда в круге."""
    if back.logo_d and back.logo_w and back.logo_h:
        s = h_mm / back.logo_h
        return (f'<path transform="translate({cx - back.logo_w * s / 2:.3f} '
                f'{cy - back.logo_h * s / 2:.3f}) scale({s:.6f})" '
                f'fill-rule="evenodd" d="{back.logo_d}" fill="{pal.gold}"/>')
    ini = "".join(w[0].upper() for w in (back.brand or "").split()[:2]) or "AB"
    r = 0.5 * h_mm + 1.1
    return (f'<circle cx="{cx:g}" cy="{cy:g}" r="{r:.2f}" fill="none" '
            f'stroke="{pal.accent}" stroke-width="0.35"/>'
            + T(ini, cx, cy + h_mm * 0.30, SERIF, h_mm * 0.62, pal.gold, 500,
                "middle", style="italic"))


def qr_block(url, cx, cy, size, icon, pal):
    """QR (кривые) + белый кружок под иконку + иконка. (svg, центр для декода)."""
    q = qr_vec.build_qr(url)
    g, r = S.qr_group(q, cx, cy, size, pal.qr, "#FFFFFF")
    ir = r * 0.52
    if icon == "phone":
        ic = S.phone_glyph(cx, cy, ir, pal.accent)
    elif icon == "ig":
        ic = S.ig_icon(cx, cy, ir)
    else:
        ic = S.tg_icon(cx, cy, ir)
    return g + ic, (cx, cy, size)


# ---------- лицевая ----------

def build_front(flyer, guides=True):
    fr, pal = flyer.front, flyer.palette
    sp = flyer.spec
    FW, FH = sp.field_w, sp.field_h
    CX = sp.cx
    BAND = FW - 2 * MARGIN
    trim0, trim1 = sp.bleed, FH - sp.bleed          # границы реза по Y

    # вся геометрия — ДО вывода (матовому стеклу нужна позиция плашки с учётом
    # финального сдвига dy)
    base = _prep(_bgr(fr.photo), FW, FH, bias=0.5,
                 night=[(0, 66, 0.86, 0), (88, FH, 0, 0.9)]) if fr.photo else None

    hl = [ln.strip() for ln in (fr.hero or "").splitlines() if ln.strip()]
    if len(hl) >= 2:
        hz = [fit_size(hl[0], SANS, 800, BAND - 11, 9.4, ls=0.55),
              fit_size(hl[1], SANS, 800, BAND - 5, 12.8, ls=0.6)]
        hy = [23.5, 23.5 + hz[0] + 1.6]
    elif len(hl) == 1:
        hz = [fit_size(hl[0], SANS, 800, BAND - 5, 12.8, ls=0.6)]
        hy = [30.0]
    else:
        hz, hy = [], []

    sub = []
    sub_size = 3.35
    if fr.sub:
        words = [w for e in fr.sub for w in str(e).split()]
        sub_size = fit_size(max(words, key=len), SANS, 400, BAND, 3.35) if words else 3.35
        for e in fr.sub:                             # строки пользователя — отдельные
            if str(e).strip():
                sub.extend(wrap(str(e), SANS, 400, BAND, sub_size))
    SUBLH = max(sub_size * 1.34, 3.6)
    sub_y0 = (hy[-1] + hz[-1] * 0.75 + 4.2) if hy else trim0 + 12.0

    # купон: «матовое стекло» + пунктирный «билет» вокруг sale-строк; адрес —
    # под пунктиром; плашка считается ДО отрисовки
    c_y = max(56.5, (sub_y0 + max(len(sub) - 1, 0) * SUBLH + 6.4) if sub else 56.5)
    rows, ticket_h = [], 0.0
    if fr.sale1 or fr.sale2:
        z1 = fit_size(fr.sale1 or " ", SANS, 800, BAND - 10, 8.6)
        z2 = fit_size(fr.sale2 or " ", SANS, 800, BAND - 10, 6.4)
        y1 = c_y + 12.2
        y2 = y1 + z1 + 2.4
        rows.append(T(fr.sale1, CX, y1, SANS, z1, pal.sale, 800))
        rows.append(T(fr.sale2, CX, y2, SANS, z2, pal.sale, 800))
        ticket_h = y2 + 2.6
    last = ticket_h or c_y + 8.0
    ay = last + 7.6
    a_sz1 = fit_size(fr.addr1 or " ", SANS, 600, BAND - 10, 4.5)
    a_sz2 = fit_size(fr.addr2 or " ", SERIF, 500, BAND - 10, 4.5, style="italic")
    yc = ay + a_sz1 * 0.78 + 2.4
    c_h = (max(yc if fr.addr2 else 0.0, ay if fr.addr1 else 0.0,
               last + 2.0) + 4.6) - c_y
    has_plate = bool(fr.sale1 or fr.sale2 or fr.addr1 or fr.addr2)

    # нижняя панель: lead + буллеты. Весь список — ОДНИМ кеглем, перенос длинных
    # строк; интерлиньяж ужимается, чтобы низ остался в пределах реза
    bullets = [wrap(b, SANS, 400, BAND - 8, 2.98) or [b] for b in fr.bullets if b.strip()]
    BSZ, LAST = 2.98, trim1 - 2.6                    # нижняя базовая линия — в резе
    head_y = c_y + (c_h if has_plate else 0.0) + 10.4 if (fr.lead or bullets) else 0.0
    lead, gap = BSZ * 1.5, 0.55
    sc = 1.0
    if bullets:
        span = (sum(len(bl) for bl in bullets) - 1) * lead + (len(bullets) - 1) * gap
        sc = max(0.4, min(1.0, (LAST - head_y - 6.4) / max(span, 0.001)))
        y = head_y + 6.4
        for bl in bullets:                           # «прогон» до последней базовой
            y += len(bl) * lead * sc + gap * sc
        bot_list = y - gap * sc                      # последняя базовая буллетов
    else:
        bot_list = 0.0

    # весь контент сдвигаем так, чтобы поля сверху/снизу (от реза) были равны;
    # фон на это не реагирует (он на всё поле с вылетами)
    top = (hy[0] - hz[0] * 0.72) if hy else (c_y if has_plate else trim0 + 12.0)
    bot = max(bot_list + BSZ * 0.25 if bullets else 0.0,
              (c_y + c_h) if has_plate else 0.0,
              (sub_y0 + max(len(sub) - 1, 0) * SUBLH) if sub else 0.0,
              (hy[-1] + hz[-1] * 0.28) if hy else 0.0)
    dy = (FH - bot - top) / 2.0

    # ---------- вывод ----------
    p = [S.svg_open(FW, FH, FALL_FRONT, SERIF, SANS, font_css="")]
    p.append(img_el(_jpg_uri(base), 0, 0, FW, FH) if base is not None
           else rrect(0, 0, FW, FH, 0, FALL_FRONT))
    p.append(f'<g transform="translate(0 {dy:.3f})">')

    for i, ln in enumerate(hl[:2]):
        p.append(T(ln, CX, hy[i], SANS, hz[i], pal.gold, 800,
                   ls=0.55 if len(hl) >= 2 else 0.6))
    p.append(multiline(sub, CX, sub_y0, SUBLH, SANS, sub_size, pal.bg, 400, op=0.94))

    if has_plate:
        gl = _glass_uri(base, MARGIN, c_y + dy, BAND, c_h) if base is not None else ""
        p.append(img_el(gl, MARGIN, c_y, BAND, c_h) if gl else
                 rrect(MARGIN, c_y, BAND, c_h, 3.4, pal.bg, op=0.97))
        if ticket_h:
            p.append(rrect(MARGIN + 1.6, c_y + 1.6, BAND - 3.2, ticket_h - c_y - 1.6,
                           2.2, "", stroke=pal.accent, sw=0.26, dash="1.8 1.3"))
        p.extend(rows)
        p.append(T(fr.addr1, CX, ay, SANS, a_sz1, pal.ink, 600))
        p.append(T(fr.addr2, CX, yc, SERIF, a_sz2, pal.accent, 500, style="italic"))

    if fr.lead or bullets:
        p.append(T(fr.lead, MARGIN + 2.6, head_y, SANS,
                   fit_size(fr.lead or " ", SANS, 800, BAND - 20, 6.6, ls=0.35),
                   pal.gold, 800, "start", ls=0.35))
        y = head_y + 6.4
        for bl in bullets:
            p.append(f'<circle cx="{MARGIN + 3.4:g}" cy="{y - 1.05:g}" r="0.55" '
                     f'fill="{pal.gold}"/>')
            for ln in bl:
                p.append(T(ln, MARGIN + 6.2, y, SANS, BSZ, pal.bg, 400, "start",
                           op=0.96))
                y += lead * sc
            y += gap * sc
    p.append('</g>')
    if guides:
        p.append(S.die_line(sp.bleed, sp.bleed, FW - sp.bleed, FH - sp.bleed, 0))
    p.append('</svg>')
    return "".join(p)


# ---------- оборот ----------

def _price_rows(x, y0, items, max_w, pal, ps, plh):
    """Строки «зона⇥цена»: имя 400 + цена 600 в строке; перенос имени при
    нехватке места. Возвращает (svg, y после блока)."""
    out, y = [], y0
    for name, val in items:
        pw = text_w(val, SANS, ps, 600) if val else 0.0
        lines = wrap(name, SANS, 400, max_w - pw - 1.4, ps) or [name]
        for i, ln in enumerate(lines):
            if i == 0:
                out.append(f'<circle cx="{x + 0.8:.2f}" cy="{y - 0.82:.2f}" '
                           f'r="0.4" fill="{pal.gold}" opacity="0.85"/>')
            out.append(T(ln, x + 2.2, y, SANS, ps, pal.bg, 400, "start", op=0.97))
            if i == len(lines) - 1 and val:
                out.append(T(val, x + 2.2 + text_w(ln, SANS, ps, 400) + 1.3, y,
                             SANS, ps, pal.bg, 600, "start"))
            y += plh
    return "".join(out), y


def _split_rows(rows):
    """«зона⇥цена» -> [(name, value)]; столбцы — пополам (левый длиннее на 1)."""
    items = []
    for r in rows:
        parts = str(r).split("\t")
        name = parts[0].strip()
        val = parts[1].strip() if len(parts) > 1 else ""
        if name or val:
            items.append((name, val))
    n = (len(items) + 1) // 2
    return items[:n], items[n:]


def build_back(flyer, guides=True):
    bk, pal = flyer.back, flyer.palette
    sp = flyer.spec
    FW, FH = sp.field_w, sp.field_h
    CX, trim1 = sp.cx, FH - sp.bleed
    BAND = FW - 2 * MARGIN

    p = [S.svg_open(FW, FH, FALL_BACK, SERIF, SANS, font_css="")]
    im = _bgr(bk.photo)
    uri = _jpg_uri(_prep(im, FW, FH, bias=0.55, blur=4.5,
                         night=[(0, FH, 0.56, 0.76)])) if im is not None else ""
    p.append(img_el(uri, 0, 0, FW, FH) if uri
           else rrect(0, 0, FW, FH, 0, FALL_BACK))

    # шапка: логотип по центру между верхним обрезом и верхом имени (равные
    # отступы), имя, заголовок прайса (трекинг), подпись
    bh = 17.4
    name_y = 30.6
    p.append(logo_el(CX, (name_y - 1.1) / 2.0, bh, bk, pal))
    p.append(T(bk.brand, CX, name_y, SERIF,
               fit_size(bk.brand or " ", SERIF, 500, BAND, 6.8), pal.bg, 500))
    p.append(T(bk.price_header, CX, name_y + 6.2, SANS,
               fit_size(bk.price_header or " ", SANS, 700, BAND, 5.6, ls=1.1),
               pal.bg, 700, ls=1.1))
    p.append(T(bk.price_sub, CX, name_y + 10.4, SANS,
               fit_size(bk.price_sub or " ", SANS, 400, BAND, 3.0, ls=0.9),
               pal.bg, 400, ls=0.9, op=0.75))

    # прайс: 2 колонки, авто-сжатие кегля, чтобы влез до контактов
    left, right = _split_rows(bk.price_rows)
    lx, rx, cw = MARGIN, CX + 2.0, (FW - 2 * MARGIN - 4.0) / 2
    ps, plh = 2.45, 3.15
    for _ in range(6):
        yl = yr = PRICE_TOP
        for col, x in ((left, lx), (right, rx)):
            for name, val in col:
                yl_ = len(wrap(name, SANS, 400, cw - text_w(val, SANS, ps, 600) - 1.4, ps) or [name])
                if x == lx:
                    yl += yl_ * plh
                else:
                    yr += yl_ * plh
        if max(yl, yr) <= 112.0 or ps <= 1.95:
            break
        ps -= 0.1
        plh = round(ps * 1.286, 2)
    y = PRICE_TOP
    g, y = _price_rows(lx, y, left, cw, pal, ps, plh)
    p.append(g)
    yr = PRICE_TOP
    g, yr = _price_rows(rx, yr, right, cw, pal, ps, plh)
    p.append(g)

    # телефон + 2 QR на белой плашке — якорь к низу (подпись QR ~143.8, дисклеймер
    # 149.7); короткий прайс не тянет блок в центр страницы
    yy = max(y, yr)
    py = min(max(yy + 7.0, 96.0), 121.0)
    tsz = fit_size(bk.phone or " ", SANS, 600, BAND - 12, 5.6)
    tw = text_w(bk.phone or " ", SANS, tsz, 600)
    gr = 2.0
    x0 = CX - (gr * 2 + 1.8 + tw) / 2
    p.append(S.phone_glyph(x0 + gr, py - tsz * 0.32, gr, pal.gold))
    p.append(T(bk.phone, x0 + gr * 2 + 1.8, py, SANS, tsz, pal.bg, 600, "start"))

    centers = []
    if bk.qr_ig or bk.qr_tg:
        cy_q = py + 11.6
        p.append(rrect(CX - 33.0, cy_q - QR_SIZE / 2 - 2.4, 66.0, QR_SIZE + 4.8,
                       2.6, "#FFFFFF", op=0.96))
        for url, icon, xq, lbl in ((bk.qr_ig, "ig", CX - 16.5, "Instagram"),
                                   (bk.qr_tg, "tg", CX + 16.5, "Telegram")):
            if url:
                g, c = qr_block(url, xq, cy_q, QR_SIZE, icon, pal)
                p.append(g)
                centers.append(c)
                p.append(T(lbl, xq, cy_q + QR_SIZE / 2 + 5.4, SANS, 2.1, pal.bg, 500))
    if bk.note:
        p.append(T(bk.note, CX, trim1 - 2.3, SANS,
                   fit_size(bk.note, SANS, 400, BAND, 1.75, floor=1.3),
                   pal.accent, 400))
    if guides:
        p.append(S.die_line(sp.bleed, sp.bleed, FW - sp.bleed, FH - sp.bleed, 0))
    p.append('</svg>')
    return "".join(p), centers
