# -*- coding: utf-8 -*-
"""Авто-разбор макета визитки с картинки (v1.2), без Qt.

Фото/PNG с 1–2 сторонами карточки -> Card (поля, QR, палитра, раскладка
«как на картинке»). Логотип НЕ трассируется (остаётся ручным) — декор
front-макета в векторе дал бы мусор.

Конвейер: detect_card_rects (контур, aspect 9:5±30%, фолбэк — вся картинка)
-> warp_card (перспектива в плоское 960x560 px = 10 px/мм) ->
decode_qrs (cv2.QRCodeDetector) + ocr_lines (tesseract, psm 11) ->
map_front/map_back (regex + размер/позиция) -> palette_from (kmeans k=3) ->
_style_size/_layout_off (geometria строк -> card.style/card.layout).

Все пороги — константы вверху. Ошибки: TesseractMissing / NoCardFound
(остальное пробрасывается; GUI ловит Exception и показывает str).
"""
import base64
import difflib
import re

import cv2
import numpy as np

from core.card_model import Card, CardSpec, FrontContent, BackContent, Palette

# --- константы (итерации эвристик правят здесь) ---
PX_PER_MM = 10                # 96x56 мм -> 960x560 px
CARD_W, CARD_H = 960, 560
MIN_CONF = 30                 # tesseract conf слова (0–100)
OCR_LANG = "eng+rus"
MAX_SVC_PER_COL = 8           # 9-я услуга влево наезжала на role (проверено)
ASPECT = 9 / 5                # канон 96:56 = 12:7, допускаем 9:5 ±30%
LINE_Y_TOL = 0.6              # слово в строке: |dy центра| <= 0.6 * h строки
GAP_X_FACTOR = 2.5            # x-зазор слов > 2.5*h — новая строка (2 колонки)
GAP_X_MIN = 8.0               # ...или >= 8 мм безусловно (колонки услуг)
LAYOUT_MIN, LAYOUT_MAX = 0.4, 20.0  # мм: вне диапазона смещение не пишем
MID_X = 48.0                  # центр поля: услуги слева/справа

RE_EMAIL = re.compile(r"^[\w.+-]+@[\w-]+(?:\.[\w-]+)+$")
RE_HANDLE = re.compile(r"^@[\w.]+$")
RE_URL_BARE = re.compile(r"^[a-z0-9-]+(?:\.[a-z0-9-]+)*\.[a-z]{2,}$", re.I)
RE_ADDR = re.compile(r"^\s*\d{1,3}\s+\S")  # адрес: число 0-999 + >=3 слова
RE_RUN_ALPHA = re.compile(r"[A-Za-zА-Яа-яЁё]{2}")  # мусор-фильтр: ран букв
RE_RUN_DIGIT = re.compile(r"\d{2}")
RE_PHONE = re.compile(r"\+?\d[\d\s\-()]{6,17}\d")  # телефон в строке (>=7 цифр)
RE_URL_FIND = re.compile(r"\b(?:www[\w-]*(?:\.[a-z0-9-]+)+|https?://\S+)", re.I)

CONFUSABLES = {"a": "а", "b": "в", "c": "с", "e": "е", "h": "н",
               "k": "к", "m": "м", "o": "о", "p": "р", "t": "т", "x": "х"}
ROLE_WORDS = frozenset("""
    manager director doctor stylist designer owner specialist consultant
    dentist therapist
    врач косметолог стилист дизайнер директор специалист администратор
    терапевт стоматолог мастер
""".split())
ROLE_FUZZY = 0.78            # порог SequenceMatcher для роли
NAME_H_TIE = 0.15            # front: |dh|/max < 15% -> title/слоган по Y
NAME_X_TOL = 15.0            # мм: name/role — в одной вертикали


class TesseractMissing(Exception):
    """tesseract.exe не найден (ни бандл, ни winget, ни PATH)."""


class NoCardFound(Exception):
    """Рамки карточек не найдены — нужен ручной режим «Рамки карточек»."""


def _digits(s):
    return re.sub(r"\D", "", s)


def _is_phone(s):
    d = _digits(s)
    return 7 <= len(d) <= 15 and len(d) / max(len(s), 1) >= 0.5


def _is_url(s):
    s2 = s.lower()
    return s2.startswith(("http://", "https://", "www.")) or bool(RE_URL_BARE.match(s2))


def _is_address(s):
    return bool(RE_ADDR.match(s)) and len(s.split()) >= 3


# ---------- загрузка и рамки ----------

def load_image(path):
    """cv2.imread не читает пути с кириллицей на Windows — читаем байты
    через np.fromfile и декодируем в памяти (паттерн image_pane._load_image)."""
    try:
        data = np.fromfile(path, dtype=np.uint8)
        img = cv2.imdecode(data, cv2.IMREAD_COLOR)
    except OSError:
        img = None
    return img


def _order_points(pts):
    """4 точки -> (tl, tr, br, bl). s = x+y, d = y-x (np.diff по (x, y))."""
    s = pts.sum(axis=1)
    d = np.diff(pts, axis=1).ravel()  # y - x
    return np.array([pts[np.argmin(s)], pts[np.argmin(d)],
                     pts[np.argmax(s)], pts[np.argmax(d)]], dtype=np.int32)


def _same_card(q, kept, w, h):
    """Квад — та же карточка, что уже в kept (вложенный контур одного кольца)?"""
    x, y, cw, ch = cv2.boundingRect(np.asarray(q, dtype=np.int32))
    for k in kept:
        kx, ky, kw, kh = cv2.boundingRect(np.asarray(k, dtype=np.int32))
        if (abs(x + cw / 2 - (kx + kw / 2)) <= 0.03 * w
                and abs(y + ch / 2 - (ky + kh / 2)) <= 0.03 * h):
            return True
    return False


def detect_card_rects(img):
    """1–2 квада карточек (4x2 int32, порядок tl,tr,br,bl) или [].

    Canny -> dilate -> контуры -> approxPolyDP(4) -> area >= 2% и aspect 9:5±30%,
    дедупликация вложенных контуров одной карточки по центру bbox.
    Фолбэк: aspect всей картинки в 9:5±30% -> вся картинка = одна карточка."""
    h, w = img.shape[:2]
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    edges = cv2.dilate(cv2.Canny(gray, 60, 140), np.ones((3, 3), np.uint8))
    cnts, _ = cv2.findContours(edges, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
    lo, hi = ASPECT * 0.8, ASPECT * 1.3
    quads = []
    for c in sorted(cnts, key=cv2.contourArea, reverse=True):
        if cv2.contourArea(c) < 0.02 * w * h:
            break
        approx = cv2.approxPolyDP(c, 0.02 * cv2.arcLength(c, True), True)
        if len(approx) == 4:
            x, y, cw, ch = cv2.boundingRect(approx)
            if ch > 0 and lo <= cw / ch <= hi:
                q = _order_points(approx.reshape(4, 2).astype(np.int32))
                if not _same_card(q, quads, w, h):
                    quads.append(q)
        if len(quads) == 2:
            break
    if not quads and h > 0 and lo <= w / h <= hi:
        quads = [np.array([[0, 0], [w - 1, 0], [w - 1, h - 1], [0, h - 1]], dtype=np.int32)]
    return quads


def warp_card(img, quad, pxmm=10):
    """Перспектива квада в плоское pxmm px/мм (по умолчанию 10: 960x560 px)."""
    w, h = CARD_W * pxmm // 10, CARD_H * pxmm // 10
    dst = np.float32([[0, 0], [w - 1, 0], [w - 1, h - 1], [0, h - 1]])
    M = cv2.getPerspectiveTransform(np.asarray(quad, dtype=np.float32), dst)
    return cv2.warpPerspective(img, M, (w, h))


# ---------- QR ----------

def _qr_entry(s, p, scale=1):
    p = np.asarray(p, dtype=np.float64).reshape(-1, 2) / scale
    x0, y0 = int(p[:, 0].min()), int(p[:, 1].min())
    x1, y1 = int(p[:, 0].max()), int(p[:, 1].max())
    return {"url": s.strip(),
            "x_mm": (x0 + x1) / 2 / PX_PER_MM,
            "y_mm": (y0 + y1) / 2 / PX_PER_MM,
            "x0": x0, "y0": y0, "x1": x1, "y1": y1}


def _same_qr(a, b):
    return abs(a["x_mm"] - b["x_mm"]) < 5 and abs(a["y_mm"] - b["y_mm"]) < 5


def decode_qrs(warped):
    """Все декодируемые QR: [{"url","x_mm","y_mm","x0","y0","x1","y1"}].

    x_mm/y_mm — центр; x0..y1 — bbox в px (для маскировки перед OCR).
    8 вариантов: gray/Otsu/адаптивный/¬Otsu × 1x/2x (INTER_NEAREST) —
    цветной QR (тёмные модули на текстурном фоне) часто требует другого
    порога, а размытый — upscale. На каждом: detectAndDecodeMulti +
    итеративный одиночный detect с маскировкой найденных (bbox засветить).
    Дедуп — центр <5 мм."""
    det = cv2.QRCodeDetector()
    g = cv2.cvtColor(warped, cv2.COLOR_BGR2GRAY)
    up = lambda im: cv2.resize(im, None, fx=2, fy=2,
                               interpolation=cv2.INTER_NEAREST)
    otsu = cv2.threshold(g, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)[1]
    adapt = cv2.adaptiveThreshold(g, 255, cv2.ADAPTIVE_THRESH_MEAN_C,
                                  cv2.THRESH_BINARY, 51, 10)
    variants = [(g, 1), (up(g), 2), (otsu, 1), (up(otsu), 2),
                (adapt, 1), (up(adapt), 2),
                (cv2.bitwise_not(otsu), 1), (up(cv2.bitwise_not(otsu)), 2)]
    out = []

    def add(s, p, scale):
        q = _qr_entry(s, p, scale)
        if not any(_same_qr(q, o) for o in out):
            out.append(q)

    def mask_qrs(mask, scale):
        for q in out:
            m = scale
            mask[max(0, int(q["y0"] * m) - 4):int(q["y1"] * m) + 4,
                 max(0, int(q["x0"] * m) - 4):int(q["x1"] * m) + 4] = 255
        return mask

    for gray, scale in variants:
        try:
            _ok, data, pts, _st = det.detectAndDecodeMulti(gray)
        except cv2.error:
            continue
        if pts is not None:
            for s, p in zip(data, pts):
                if s:
                    add(s, p, scale)
    for gray, scale in variants:
        mask = mask_qrs(gray.copy(), scale)
        for _ in range(6):
            try:
                s, p, _st = det.detectAndDecode(mask)
            except cv2.error:
                break
            if p is None or not s:
                break
            q = _qr_entry(s, p, scale)
            if any(_same_qr(q, o) for o in out):
                break  # уже найден (маска не сработала) — зацикливание
            out.append(q)
            mask_qrs(mask, scale)
    return out


def classify_qr(url):
    u = url.lower()
    if "instagram" in u or "instagr.am" in u:
        return "qr_ig"
    if "t.me" in u or "telegram" in u:
        return "qr_tg"
    return "other"


# ---------- OCR ----------

def _ocr_variants(warped, qrs):
    """4 премо-варианта для tesseract (всё «тёмный текст на светлом»):
    V0 — BGR + инверсия тёмных (как раньше); V1 — gray + denoise;
    V2 — Otsu; V3 — адаптивный порог (бинарные шумят — conf от 40).
    QR bbox маскируются белым (QR ломают сегментацию)."""
    gray = cv2.cvtColor(warped, cv2.COLOR_BGR2GRAY)
    den = cv2.fastNlMeansDenoising(gray, None, h=6)
    if float(den.mean()) < 127:
        den = 255 - den
    v2 = cv2.threshold(den, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)[1]
    v3 = cv2.adaptiveThreshold(den, 255, cv2.ADAPTIVE_THRESH_MEAN_C,
                               cv2.THRESH_BINARY, 51, 10)
    v0 = warped.copy()
    if float(cv2.medianBlur(gray, 5).mean()) < 127:  # тёмная карточка
        v0 = cv2.bitwise_not(v0)
    base = [(v0, MIN_CONF), (den, MIN_CONF), (v2, 40), (v3, 40)]
    if not qrs:  # без QR — как есть
        return base
    out = []  # белым по bbox + 8 px (фон всех вариантов светлый)
    for img, mc in base:
        m = img.copy()
        for q in qrs:
            cv2.rectangle(m, (q["x0"] - 8, q["y0"] - 8),
                          (q["x1"] + 8, q["y1"] + 8), 255, -1)
        out.append((m, mc))
    return out


def _word_score(w):
    """Качество слова: conf + 20*доля букв − 15 за каждый лишний токен
    (бинарные варианты сливают строку в одно «слово» — 'YANE WATTS',
    'UW' внутри заголовка — и должны проигрывать чистой сегментации)."""
    s = w["text"].replace(" ", "")
    if not s:
        return w["conf"]
    return (w["conf"] + 20 * sum(ch.isalpha() for ch in s) / len(s)
            - 15 * max(0, len(w["text"].split()) - 1))


def _overlap(a, b):
    """Одно и то же место: близки центр и размер (по большему из слов)."""
    return (abs(a["cx"] - b["cx"])
            <= max(0.8, 0.5 * (a["x1"] - a["x0"]), 0.5 * (b["x1"] - b["x0"]))
            and abs(a["cy"] - b["cy"])
            <= max(0.8, 0.5 * a["h"], 0.5 * b["h"]))


def _merge_word(kept, w, add=True):
    """Слово в union: дубль (одно место) — тот, что лучше.
    -> 'won' (w лучше) | 'lost' | 'added' (новое место; добавлено, если add)."""
    for k in kept:
        if _overlap(k, w):
            if _word_score(w) > _word_score(k):
                k.update(w)
                return "won"
            return "lost"
    if add:
        kept.append(dict(w))
    return "added"


def _ocr_words(img, min_conf):
    """image_to_data --psm 11 -> слова с conf >= min_conf (координаты в мм)."""
    import pytesseract
    data = pytesseract.image_to_data(img, lang=OCR_LANG, config="--psm 11",
                                     output_type=pytesseract.Output.DICT)
    words = []
    for i, t in enumerate(data["text"]):
        t = (t or "").strip()
        try:
            conf = int(data["conf"][i])
        except (TypeError, ValueError):
            continue
        if not t or conf < min_conf:
            continue
        words.append({"cx": (data["left"][i] + data["width"][i] / 2) / PX_PER_MM,
                      "cy": (data["top"][i] + data["height"][i] / 2) / PX_PER_MM,
                      "x0": data["left"][i] / PX_PER_MM, "x1": (data["left"][i] + data["width"][i]) / PX_PER_MM,
                      "h": data["height"][i] / PX_PER_MM, "conf": conf, "text": t})
    return words


def ocr_lines(warped, tesseract, qrs=None):
    """Слова tesseract (4 премо-варианта, union) -> строки.

    [{"text","x_mm","y_mm","w_mm","h_mm","conf"}], x/y — центр строки.
    qrs — результаты decode_qrs: их bbox маскируются (QR ломают сегментацию)."""
    import pytesseract
    pytesseract.pytesseract.tesseract_cmd = tesseract
    per = [_ocr_words(img, min_conf)
           for img, min_conf in _ocr_variants(warped, qrs)]
    kept = []
    for w in per[0]:  # V0 — базовая сегментация, доверяем
        _merge_word(kept, w)
    cands = []  # слова V1..V3, не выигравшие уточнение
    for words in per[1:]:
        for w in words:
            if _merge_word(kept, w, add=False) != "won":
                cands.append(w)
    # новое место (V0 не видел) — только подтверждённое 2+ вариантами:
    # одиночные чтения V1..V3 — чаще фантом-шум ('YUCTKN', 'UW'),
    # а реальные спасения ('WATTS', 'Gemini') видят 2-3 варианта
    for i, w in enumerate(cands):
        if any(j != i and _overlap(w, u) for j, u in enumerate(cands)):
            _merge_word(kept, w)
    lines = _words_to_lines(kept)
    for ln in lines:
        ln["x_mm"], ln["y_mm"] = ln.pop("cx"), ln.pop("cy")
        ln["w_mm"] = ln["x1"] - ln["x0"]
        ln["h_mm"] = ln.pop("h")
    return lines


def _words_to_lines(words):
    """y-кластеры слов + внутри кластера x-сегментация: зазор до следующего
    слова > max(2.5*h, GAP_X_MIN мм) — отдельная строка (две колонки услуг
    раньше сливались в одну: 'ПИЛИНГИ бИОРеВИТЗЛИЗЭЦИЯ')."""
    words = sorted(words, key=lambda w: (w["cy"], w["cx"]))
    clusters = []
    for w in words:
        for cl in clusters:
            if abs(w["cy"] - cl["cy"]) <= LINE_Y_TOL * cl["h"]:
                xs = cl["_xs"]
                xs.append((w["x0"], w["x1"], w["text"]))
                n = len(xs)
                cl["cy"] += (w["cy"] - cl["cy"]) / n
                cl["h"] = max(cl["h"], w["h"])
                cl["conf"] = max(cl["conf"], w["conf"])
                break
        else:
            clusters.append({"cy": w["cy"], "h": w["h"], "conf": w["conf"],
                             "_xs": [(w["x0"], w["x1"], w["text"])]})
    lines = []
    for cl in clusters:
        xs = sorted(cl["_xs"])
        gap = max(GAP_X_FACTOR * cl["h"], GAP_X_MIN)
        segs, cur = [], []
        for a, b, t in xs:
            if cur and a - cur[-1][1] > gap:
                segs.append(cur)
                cur = []
            cur.append((a, b, t))
        segs.append(cur)
        # «123 City, Street»: сегмент из чистых цифр + текст справа рядом —
        # это одна строка (адрес), а не колонки. Замер: разрыв 10 мм,
        # колонки услуг — от 9.2 мм, но там цифры нет.
        merged = [segs[0]]
        for seg in segs[1:]:
            prev = merged[-1]
            if (len(prev) == 1 and prev[0][2].isdigit() and len(prev[0][2]) <= 4
                    and seg[0][0] - prev[-1][1] <= 15.0
                    and RE_RUN_ALPHA.search(seg[0][2])):
                merged[-1] = prev + seg
                continue
            merged.append(seg)
        segs = merged
        for seg in segs:
            ln = {"cy": cl["cy"], "h": cl["h"], "conf": cl["conf"]}
            ln["text"] = " ".join(t for _a, _b, t in seg)
            ln["x0"], ln["x1"] = seg[0][0], seg[-1][1]
            ln["cx"] = (ln["x0"] + ln["x1"]) / 2
            lines.append(ln)
    return lines


def _is_garbage(ln):
    """Мусор с логотипа/иконок: нет рана >=2 букв И нет рана >=2 цифр
    ('|= ] —Э [', '\\ 7', '@', '= [a]'), одиночный крошечный токен ('yt')
    или короткая строка (w<8 мм) с символами ('GN"' — фантом с кавычкой)."""
    t = ln["text"]
    if not RE_RUN_ALPHA.search(t) and not RE_RUN_DIGIT.search(t):
        return True
    if (len(t.split()) == 1 and ln.get("w_mm", 0) < 5.0
            and len(t.replace(" ", "")) <= 2):
        return True
    if ln.get("w_mm", 0) < 8.0 and re.search(r"[^\w\s]", t):
        return True
    return False


def _norm_confusables(s):
    """Латиница -> кириллица по визуально-похожим (KOCMETOAOT -> косметаот)."""
    return "".join(CONFUSABLES.get(ch, ch) for ch in s.lower())


def _role_score(text):
    """Фаззи-совпадение строки со словарём ролей (0, если >1 токена)."""
    toks = text.split()
    if len(toks) != 1:
        return 0.0
    return max((difflib.SequenceMatcher(None, cand, w).ratio()
                for cand in (toks[0].lower(), _norm_confusables(toks[0]))
                for w in ROLE_WORDS), default=0.0)


# ---------- маппинг строк на поля ----------

def map_front(lines):
    """Лицевая без regex: name = max h; из остатка title/slogan — два
    крупнейших, но при |dh|/max < 15% title=верхняя, slogan=нижняя
    (у front-подзаголовков кегли почти равные, а порядок по Y — верный).
    Мусор (логотип/иконки) отфильтрован.
    -> (fields, unplaced, placed: {bid: line})."""
    fields, unplaced, placed = {}, [], {}
    for key in ("name", "title", "slogan"):
        fields[key] = ""
    lines = [l for l in lines if not _is_garbage(l)]
    if not lines:
        return fields, unplaced, placed
    i = max(range(len(lines)), key=lambda i: lines[i]["h_mm"])
    fields["name"], placed["name"] = lines[i]["text"], lines[i]
    rest = sorted((l for j, l in enumerate(lines) if j != i),
                  key=lambda l: -l["h_mm"])
    title_ln = slogan_ln = None
    if len(rest) >= 2:
        a, b = rest[0], rest[1]
        if abs(a["h_mm"] - b["h_mm"]) / max(a["h_mm"], b["h_mm"]) < NAME_H_TIE:
            if a["y_mm"] > b["y_mm"]:
                a, b = b, a
        title_ln, slogan_ln = a, b
    elif len(rest) == 1:
        title_ln = rest[0]
    if title_ln:
        fields["title"], placed["title"] = title_ln["text"], title_ln
    if slogan_ln:
        fields["slogan"], placed["slogan"] = slogan_ln["text"], slogan_ln
    for l in rest:
        if l is not title_ln and l is not slogan_ln:
            unplaced.append(l["text"])
    return fields, unplaced, placed


def _x_close(a, b):
    """x-близость по краям bbox (широкое имя центром уезжает от роли):
    интервалы перекрываются либо разрыв между ними < NAME_X_TOL."""
    if a["x1"] >= b["x0"] and b["x1"] >= a["x0"]:
        return True
    return min(abs(a["x0"] - b["x1"]), abs(b["x0"] - a["x1"])) < NAME_X_TOL


def map_back(lines, qrs):
    """Оборот: мусор-фильтр -> regex (email/phone/url/handle/address,
    phone/url — search по строке: иконка '@' не пачкает телефон) ->
    role (строка-однослов из словаря, фаззи) -> name (вертикальный сосед
    роли / пара с ratio>=1.5) -> header (верхняя широкая в верхнем квартале,
    ПОСЛЕ имени: иначе 'YANE WATTS' крадёт заголовок) -> услуги по x<48 мм
    (<=MAX_SVC_PER_COL, перелив -> unplaced).
    -> (fields, unplaced, placed: {bid: line})."""
    fields = {"header": "", "role": "", "name": "", "phone": "", "email": "",
              "address": "", "url": ""}
    unplaced, placed = [], {}
    rest = []
    for l in lines:
        if _is_garbage(l):
            continue
        t = l["text"]
        if RE_EMAIL.match(t) and not fields["email"]:
            fields["email"], placed["email"] = t, l
        else:
            m = RE_PHONE.search(t)
            if m and len(_digits(m.group())) >= 7 and not fields["phone"]:
                fields["phone"], placed["phone"] = m.group().strip(), l
            elif RE_HANDLE.match(t):
                unplaced.append(f"ник: {t}")
            elif _is_url(t):
                if fields["url"]:
                    unplaced.append(f"сайт: {t}")  # второй сайт — некуда
                else:
                    fields["url"], placed["url"] = t, l
            else:
                # tesseract иногда читает 'www.yourwebsite.com' как
                # 'www yourwebsite.com' — ищем и без пробелов
                m = RE_URL_FIND.search(t) or RE_URL_FIND.search(t.replace(" ", ""))
                if m:
                    if fields["url"]:
                        unplaced.append(f"сайт: {m.group()}")  # второй сайт
                    else:
                        # только матчинг: '© @ www…' -> 'www…'
                        fields["url"], placed["url"] = m.group().strip(), l
                elif _is_address(t) and not fields["address"]:
                    fields["address"], placed["address"] = t, l
                else:
                    rest.append(l)
    # role — строка-однослов со словарём (фаззи >= ROLE_FUZZY), лучшая по счёту
    role_ln, role_score = None, 0.0
    for l in rest:
        s = _role_score(l["text"])
        if s > role_score:
            role_ln, role_score = l, s
    if role_ln is not None and role_score >= ROLE_FUZZY:
        fields["role"], placed["role"] = role_ln["text"], role_ln
        rest.remove(role_ln)
    # name — вертикальный сосед роли (Дy < 2.2*max h, x-близко по краям bbox)
    name_ln = None
    if role_ln:
        cands = [l for l in rest
                 if abs(l["y_mm"] - role_ln["y_mm"])
                 < 2.2 * max(l["h_mm"], role_ln["h_mm"])
                 and _x_close(l, role_ln)]
        if cands:
            name_ln = min(cands, key=lambda l: abs(l["y_mm"] - role_ln["y_mm"]))
    if name_ln is None:
        # пара по высоте: крупнее >= 1.5x, вертикально близко
        best = None
        for i, a in enumerate(rest):
            for b in rest[i + 1:]:
                if a["h_mm"] < 1.5 * b["h_mm"]:
                    continue
                if (abs(a["y_mm"] - b["y_mm"]) < 2.2 * max(a["h_mm"], b["h_mm"])
                        and _x_close(a, b)):
                    if best is None or a["h_mm"] > best[0]["h_mm"]:
                        best = (a, b)
        if best:
            name_ln = best[0]
            if not role_ln:
                role_ln = best[1]
                fields["role"], placed["role"] = role_ln["text"], role_ln
    if name_ln is None and rest:
        name_ln = max(rest, key=lambda l: l["h_mm"])
    if name_ln:
        fields["name"], placed["name"] = name_ln["text"], name_ln
        rest.remove(name_ln)
    # header — верхняя широкая строка в верхнем квартале (после имени/роли)
    hc = [l for l in rest if l["y_mm"] < 0.25 * CARD_H / PX_PER_MM and l["w_mm"] > 40]
    if hc:
        header_ln = min(hc, key=lambda l: l["y_mm"])
        fields["header"], placed["header"] = header_ln["text"], header_ln
        rest.remove(header_ln)
    # услуги — по стороне от центра поля
    left, right = [], []
    for l in rest:
        (left if l["x_mm"] < MID_X else right).append(l)
    for key, col in (("services_left", left), ("services_right", right)):
        col.sort(key=lambda l: l["y_mm"])
        if col:
            fields[key] = [l["text"] for l in col[:MAX_SVC_PER_COL]]
            placed[key] = col[len(col) // 2]  # медиана колонки — для layout
            for l in col[MAX_SVC_PER_COL:]:
                unplaced.append(f"услуга: {l['text']}")
    return fields, unplaced, placed


# ---------- палитра и стиль ----------

def _hex(bgr):
    b, g, r = (max(0, min(255, int(round(c)))) for c in bgr)
    return f"#{r:02X}{g:02X}{b:02X}"


def _ink_median(src, line):
    """Медиана «чернил» в bbox строки: пиксели, чья luminance отличается
    от фона карты (кольцо 6%) >40. None, если bbox пуст или пикселей <20."""
    h, w = src.shape[:2]
    m = max(int(0.06 * h), 4)
    ring = np.concatenate([src[:m].reshape(-1, 3), src[-m:].reshape(-1, 3),
                           src[:, :m].reshape(-1, 3), src[:, -m:].reshape(-1, 3)]
                          ).astype(np.float32)
    bg_lum = float(ring.mean(axis=0).mean())
    x0 = int(max(0, (line["x_mm"] - line["w_mm"] / 2) * PX_PER_MM))
    x1 = int(min(w, (line["x_mm"] + line["w_mm"] / 2) * PX_PER_MM))
    y0 = int(max(0, (line["y_mm"] - line["h_mm"] / 2) * PX_PER_MM))
    y1 = int(min(h, (line["y_mm"] + line["h_mm"] / 2) * PX_PER_MM))
    if x1 <= x0 or y1 <= y0:
        return None
    patch = src[y0:y1, x0:x1].reshape(-1, 3).astype(np.float32)
    mask = np.abs(patch.mean(axis=1) - bg_lum) > 40
    if int(mask.sum()) < 20:
        return None
    return np.median(patch[mask], axis=0)


def palette_from(warped, lines, name_ln=None, acc_ln=None, acc_src=None):
    """kmeans k=3: bg — доминирование по краю (кольцо 6%), ink — пиксели
    bbox строк OCR (luminance-guard против bg), accent — третий кластер.
    name/accent уточняются медианой «чернил» в bbox строки имени /
    role-header (kmeans даёт «серый» вместо «коричневого»); строка и
    картинка — одной стороны (acc_src — warped оборота для role/header).
    BGR->RGB."""
    h, w = warped.shape[:2]
    m = max(int(0.06 * h), 4)
    ring = np.concatenate([warped[:m].reshape(-1, 3), warped[-m:].reshape(-1, 3),
                           warped[:, :m].reshape(-1, 3), warped[:, -m:].reshape(-1, 3)]
                          ).astype(np.float32)
    bg_bgr = ring.mean(axis=0)
    bg_lum = bg_bgr.mean()
    px = [ring[::10]]  # подвыборка фона: bg-цвет обязан быть в выборке
    for ln in lines:
        x0, x1 = int((ln["x_mm"] - ln["w_mm"] / 2) * PX_PER_MM), int((ln["x_mm"] + ln["w_mm"] / 2) * PX_PER_MM)
        y0, y1 = int((ln["y_mm"] - ln["h_mm"] / 2) * PX_PER_MM), int((ln["y_mm"] + ln["h_mm"] / 2) * PX_PER_MM)
        x0, y0, x1, y1 = max(0, x0), max(0, y0), min(w, x1), min(h, y1)
        if x1 > x0 and y1 > y0:
            patch = warped[y0:y1, x0:x1].reshape(-1, 3).astype(np.float32)
            mask = np.abs(patch.mean(axis=1) - bg_lum) > 40  # ink, а не фон
            if mask.any():
                px.append(patch[mask])
    px = np.vstack(px).astype(np.float32)
    crit = (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 10, 1.0)
    _, labels, centers = cv2.kmeans(px, 3, None, crit, 3, cv2.KMEANS_PP_CENTERS)
    centers = centers.reshape(-1, 3)
    bg_i = int(np.argmin(np.linalg.norm(centers - bg_bgr, axis=1)))
    rest = [i for i in range(3) if i != bg_i]
    d = [np.linalg.norm(centers[i] - centers[bg_i]) for i in rest]
    ink_i = rest[int(np.argmax(d))]
    acc_i = rest[1 - rest.index(ink_i)]
    ink_hex, acc_hex = _hex(centers[ink_i]), _hex(centers[acc_i])
    name_hex = ink_hex
    if name_ln is not None:  # медиана чернил имени (строка из этого warped)
        med = _ink_median(warped, name_ln)
        if med is not None:
            name_hex = _hex(med)
    if acc_ln is not None:   # медиана чернил role/header (со своей стороны)
        med = _ink_median(acc_src if acc_src is not None else warped, acc_ln)
        if med is not None:
            acc_hex = _hex(med)
    return Palette(bg=_hex(centers[bg_i]), ink=ink_hex,
                   accent=acc_hex, name=name_hex, qr=ink_hex)


def _style_size(line):
    """Кегль блока из высоты строки OCR (h px/мм / 1.25), clamp 1.5–12.0."""
    return round(min(12.0, max(1.5, line["h_mm"] / 1.25)), 2)


def _layout_off(card, side, placed):
    """Смещения блоков: центр строки OCR vs центр rect из классического
    шаблона; пишется только 0.4 < |d| < 20 мм (меньше — шум, больше — мусор)."""
    from templates import classic
    geom = classic.block_rects(card, side)  # card.layout на этот момент пуст
    out = {}
    for bid, ln in placed.items():
        r = geom.get(bid)
        if r is None:
            continue
        x, y, bw, bh = r["rect"]
        dx = ln["x_mm"] - (x + bw / 2)
        dy = ln["y_mm"] - (y + bh / 2)
        dx = round(dx, 2) if LAYOUT_MIN < abs(dx) < LAYOUT_MAX else 0.0
        dy = round(dy, 2) if LAYOUT_MIN < abs(dy) < LAYOUT_MAX else 0.0
        if dx or dy:
            out[bid] = [dx, dy]
    return out


# ---------- фон с фото ----------

def extract_bg(warped, lines, qrs, pxmm=10):
    """Фон стороны без текста/QR/логотипа -> (flat, png_b64).

    warped — pxmm px/мм (по умолчанию 10: 960x560; для исходников >=15 px/мм
    parse_card передаёт 20: 1920x1120). Все пиксельные размеры ядер/падов
    масштабируются k = pxmm/10; пороги flatness — по значениям пикселей и
    масштабно-инвариантны.

    mask = bbox всех строк (включая мусор) pad 6 px/10px/мм ∪ bbox QR ∪
    компоненты «чернил» (absdiff(gray, blur(51k)) > 25, open (2k+1)^2, площадь
    0.3–20% поля — крупное не трогаем: текстура дерева остаётся) ->
    dilate (4k+1)^2 -> inpaint TELEA r=7k. Плоский фон (unmasked-пиксели
    оригинала, sample >=5% поля: p90−p10 < 6.5 и std < 20 по каждому каналу —
    см. код) -> flat=True, png_b64="" (векторный rect, 0 растра); иначе PNG
    w x h base64 в масштабе pxmm."""
    h, w = warped.shape[:2]
    k = pxmm / 10.0
    mask = np.zeros((h, w), np.uint8)
    for l in lines:
        x0 = int(max(0, (l["x_mm"] - l["w_mm"] / 2) * pxmm)) - int(6 * k)
        y0 = int(max(0, (l["y_mm"] - l["h_mm"] / 2) * pxmm)) - int(6 * k)
        x1 = int(min(w, (l["x_mm"] + l["w_mm"] / 2) * pxmm)) + int(6 * k)
        y1 = int(min(h, (l["y_mm"] + l["h_mm"] / 2) * pxmm)) + int(6 * k)
        mask[max(0, y0):y1, max(0, x0):x1] = 1
    for q in qrs:
        cv2.rectangle(mask, (int(q["x0"] * k) - int(4 * k),
                             int(q["y0"] * k) - int(4 * k)),
                      (int(q["x1"] * k) + int(4 * k),
                       int(q["y1"] * k) + int(4 * k)), 1, -1)
    gray = cv2.cvtColor(warped, cv2.COLOR_BGR2GRAY)
    kk = int(51 * k)
    if kk % 2 == 0:
        kk += 1
    diff = cv2.absdiff(gray, cv2.GaussianBlur(gray, (kk, kk), 0))
    _, ink = cv2.threshold(diff, 25, 255, cv2.THRESH_BINARY)
    ink = cv2.morphologyEx(ink, cv2.MORPH_OPEN, np.ones((int(2 * k) + 1,) * 2, np.uint8))
    n, labels, stats, _ = cv2.connectedComponentsWithStats(ink, 8)
    area = h * w
    for i in range(1, n):
        if 0.003 * area < stats[i, cv2.CC_STAT_AREA] < 0.20 * area:
            mask[labels == i] = 1
    mask = cv2.dilate(mask, np.ones((int(4 * k) + 1,) * 2, np.uint8))
    flat = True
    unmask = mask == 0
    if unmask.sum() < 0.05 * area:  # sample <5% — не гадаем, считаем текстурой
        flat = False
    else:
        # «видимая текстура» = робустный разброс центральных 80% фона (p90-p10):
        # дерево/мрамор/градиент дают >6 уровней; плоский фон — <6, даже с
        # световым градиентом фото (тот живёт в хвосте распределения и не
        # влияет на p90-p10). std — только страховка от дикого выброса.
        spread = 0.0
        std_max = 0.0
        for ch in range(3):
            col = warped[:, :, ch][unmask].astype(np.float32)
            p10, p90 = np.percentile(col, [10, 90])
            spread = max(spread, float(p90 - p10))
            std_max = max(std_max, float(col.std()))
        if spread >= 6.5 or std_max >= 20.0:
            flat = False
    if flat:
        return True, ""
    bg = cv2.inpaint(warped, mask, int(7 * k), cv2.INPAINT_TELEA)
    ok, buf = cv2.imencode(".png", bg)
    if not ok:
        return True, ""  # сбой энкода — фолбэк на плоский цвет
    return False, base64.b64encode(buf.tobytes()).decode("ascii")


# ---------- оркестрация ----------

def parse_card(img, quads=None, tesseract=None, log=print):
    """img (BGR numpy) -> (Card, report).

    report = {"placed": [строк], "unplaced": [строк],
              "qrs": {"qr_ig": url|None, "qr_tg": url|None}, "sides": [...]}.
    log — функция(строка) (в GUI — self.log.emit)."""
    if img is None:
        raise NoCardFound("картинка не загружена")
    if not tesseract:
        raise TesseractMissing("tesseract не найден")
    if quads is None:
        quads = detect_card_rects(img)
    if not quads:
        raise NoCardFound("рамки карточек не найдены")
    quads = quads[:2]
    cards = []
    for q in quads:
        warped = warp_card(img, q)
        qrs = decode_qrs(warped)
        lines = ocr_lines(warped, tesseract, qrs)
        # v1.2.2: исходник >=15 px/мм — фон извлекаем в 2x (1920x1120, 508 DPI):
        # иначе 960x560 (254 DPI) на экранах 125–150% превью мазнится
        qw = cv2.boundingRect(np.asarray(q, np.int32))[2]
        if qw / 96.0 >= 15:
            _flat, png_b64 = extract_bg(warp_card(img, q, pxmm=20), lines, qrs, pxmm=20)
        else:
            _flat, png_b64 = extract_bg(warped, lines, qrs)
        cards.append({"w": warped, "qrs": qrs, "lines": lines,
                      "bg_b64": ("data:image/png;base64," + png_b64) if png_b64 else "",
                      "x": float(np.asarray(q)[:, 0].mean())})

    def _is_back(c):
        """Оборот: декодируемый QR (ig/tg) или контакт (email/телефон)."""
        return (any(classify_qr(q["url"]) != "other" for q in c["qrs"])
                or any(RE_EMAIL.match(l["text"]) or _is_phone(l["text"]) for l in c["lines"]))

    if len(cards) == 1:
        pairs = [("back" if _is_back(cards[0]) else "front", cards[0])]
    else:
        b0, b1 = _is_back(cards[0]), _is_back(cards[1])
        if b0 and not b1:
            pairs = [("back", cards[0]), ("front", cards[1])]
        elif b1 and not b0:
            pairs = [("front", cards[0]), ("back", cards[1])]
        else:  # оба/ни один с контактами — по позиции: левая = front
            lo, hi = (0, 1) if cards[0]["x"] <= cards[1]["x"] else (1, 0)
            pairs = [("front", cards[lo]), ("back", cards[hi])]
    pairs.sort(key=lambda p: p[1]["x"])  # в отчёте — по позиции слева направо
    sides = [s for s, _ in pairs]
    by_side = dict(pairs)
    log(f"сторон: {len(cards)} ({', '.join(sides)})")

    f_fields, f_unplaced, f_placed = {}, [], {}
    b_fields, b_unplaced, b_placed = {}, [], {}
    for side, c in pairs:
        log(f"{side}: строк OCR: {len(c['lines'])}, QR: {len(c['qrs'])}")
        if side == "front":
            f_fields, f_unplaced, f_placed = map_front(c["lines"])
        else:
            b_fields, b_unplaced, b_placed = map_back(c["lines"], c["qrs"])
    # QR: из всех сторон в слоты оборота (ig/tg), прочее -> unplaced
    q_report = {"qr_ig": None, "qr_tg": None}
    for c in cards:
        for q in c["qrs"]:
            cls = classify_qr(q["url"])
            if cls in ("qr_ig", "qr_tg") and q_report[cls] is None:
                q_report[cls] = q["url"]
            else:
                b_unplaced.append(f"QR: {q['url']}")

    pal_side = "front" if "front" in by_side else "back"
    pal_src = by_side[pal_side]
    src_placed = f_placed if pal_side == "front" else b_placed
    acc_ln = b_placed.get("role") or b_placed.get("header")
    pal = palette_from(pal_src["w"], pal_src["lines"],
                       name_ln=src_placed.get("name"), acc_ln=acc_ln,
                       acc_src=by_side.get("back", {}).get("w"))
    spec = CardSpec()
    fr = FrontContent(logo_d="", logo_w=0, logo_h=0,  # логотип — ручной (v1)
                      name=f_fields.get("name", ""),
                      title=f_fields.get("title", ""),
                      slogan=f_fields.get("slogan", ""),
                      bg_image=by_side.get("front", {}).get("bg_b64", ""))
    bk = BackContent(header=b_fields.get("header", ""),
                     services_left=b_fields.get("services_left", []),
                     services_right=b_fields.get("services_right", []),
                     role=b_fields.get("role", ""),
                     name=b_fields.get("name", ""),
                     phone=b_fields.get("phone", ""),
                     email=b_fields.get("email", ""),
                     address=b_fields.get("address", ""),
                     url=b_fields.get("url", ""),
                     qr_ig=q_report["qr_ig"] or "stub:instagram",
                     qr_tg=q_report["qr_tg"] or "stub:telegram",
                     bg_image=by_side.get("back", {}).get("bg_b64", ""))
    card = Card(spec=spec, palette=pal, front=fr, back=bk)

    # стиль + раскладка: считаем ДО записи в card.layout (block_rects чистые)
    offs = {}
    for side, placed in (("front", f_placed), ("back", b_placed)):
        if side == "back":  # имена блоков на обороте в шаблоне — "bname"/"burl"
            placed = {("bname" if k == "name"
                       else "burl" if k == "url" else k): v
                      for k, v in placed.items()}
        for bid, st in ((bid, {"size": _style_size(ln)}) for bid, ln in placed.items()
                        if bid not in ("services_left", "services_right")):
            card.style.setdefault(bid, {}).update(st)
        offs[side] = _layout_off(card, side, placed)
    for side, off in offs.items():
        if off:
            card.layout.setdefault(side, {}).update(off)

    placed_report = []
    for side, fld in (("front", f_fields), ("back", b_fields)):
        for bid in ("name", "title", "slogan", "header", "role", "phone",
                    "email", "address", "url"):
            if fld.get(bid):
                placed_report.append(f"{side}.{bid}: {fld[bid]}")
        for bid in ("services_left", "services_right"):
            if fld.get(bid):
                placed_report.append(f"{side}.{bid}: {len(fld[bid])} строк")
    report = {"placed": placed_report, "unplaced": f_unplaced + b_unplaced,
              "qrs": q_report, "sides": sides}
    return card, report
