# -*- coding: utf-8 -*-
"""Offscreen-сценарии GUI (без ручных кликов):  python gui_tests.py

Покрыто: загрузка example, вырожденные случаи (нулевой логотип, URL QR за
лимитом segno, кавычки в имени шрифта), загрузка alpha/16-битных PNG,
трассировка логотипа, палитра, round-trip проекта (JSON), превью (PNG vs SVG,
стороны), ПОЛНЫЙ экспорт (SVG+PDF+ZIP+проверка QR), превью «как в PDF»
(адаптивный DPI + кнопка «Вектор»), форма (группа «Стиль текста»), раскладка:
apply_snaps (unit) + E2E-драги со снапом + reset + round-trip layout,
QR-рама: регрессия стирания старого места при драге (AA-гало QSvgRenderer),
i18n: 9 языков, смена языка, RTL, сохранение state,
флаер: формат-переключатель, форма, автораскладка, экспорт PDF+аудит+QR+CMYK.
Скриншоты — в test_shots/ (путь каждого — в лог).
Exit 0 — всё зелёное, 1 — есть FAIL.
"""
import base64
import glob
import os
import re
import sys
import tempfile
import zipfile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import cv2
import numpy as np
from PyQt6.QtCore import QByteArray, QEvent, QEventLoop, QPointF, QRectF, QTimer, Qt
from PyQt6.QtGui import QColor, QKeyEvent, QMouseEvent, QPainter, QPixmap
from PyQt6.QtSvg import QSvgRenderer
from PyQt6.QtWidgets import QApplication, QTabWidget

import config
import i18n
from core import card_model as cm
from core import fonts, logo_trace, pdf_export, verify
from gui.app import MainApp
from gui.export_worker import ExportWorker
from gui.layout_editor import apply_snaps
from templates import classic, curves

FAILS = []
SHOTS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "test_shots")


def check(name, cond, extra=""):
    tag = "PASS" if cond else "FAIL"
    line = f"  [{tag}] {name}"
    if extra and not cond:
        line += f"  <- {extra}"
    print(line)
    if not cond:
        FAILS.append(name)


def shot(widget, name):
    """Скриншот виджета в test_shots/; путь печатается в лог."""
    os.makedirs(SHOTS, exist_ok=True)
    path = os.path.join(SHOTS, name)
    widget.grab().save(path)
    print(f"  [shot] {path}")
    return path


def load_fallback_fonts():
    """Offscreen-платформа не подгружает системную БД шрифтов (0 шрифтов),
    и весь текст (виджеты, SVG) рендерится пиктограммами .notdef. Явно
    подгружаем Windows-фолбэки (Georgia/Arial/Times) — те же фолбэки, что
    пользователь видит в GUI на экране; скриншоты отражают реальное."""
    from PyQt6.QtGui import QFontDatabase
    d = r"C:\Windows\Fonts"
    for f in ("georgia.ttf", "georgiab.ttf", "georgiai.ttf", "georgiaz.ttf",
              "arial.ttf", "arialbd.ttf", "ariali.ttf", "arialbi.ttf",
              "times.ttf", "timesbd.ttf", "timesi.ttf", "timesbi.ttf"):
        p = os.path.join(d, f)
        if os.path.exists(p):
            QFontDatabase.addApplicationFont(p)


def cream_bbox(pm):
    """Bbox кремового фона карточки (#F4EEE6) в px — None, если не найдено."""
    img = pm.toImage()
    xs, ys = [], []
    for y in range(0, img.height(), 3):
        for x in range(0, img.width(), 3):
            c = img.pixelColor(x, y)
            if c.red() >= 240 and 232 <= c.green() <= 242 and 224 <= c.blue() <= 236:
                xs.append(x)
                ys.append(y)
    if not xs:
        return None
    return min(xs), min(ys), max(xs), max(ys)


def qme(t, pos):
    """Синтетическое QMouseEvent (PyQt6: localPos, windowPos, screenPos)."""
    g = QPointF(pos.x() + 500, pos.y() + 500)
    return QMouseEvent(t, pos, g, g, Qt.MouseButton.LeftButton,
                       Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)


def build_photo():
    """Синтетическое фото 2 карточек 960x560 (10 px/мм) на сером фоне.

    Front (светлая): URBAN DESIGN / INTERIOR DESIGNER / PREMIUM PROJECTS.
    Back (тёмная): JANE WATTS / MANAGER / +123 456789 / 123 Gemini City Street /
    youremail@email.com / www.yourwebsite.com + 2 реальных QR (segno) IG/TG.
    BGR numpy, как из cv2."""
    from PIL import Image, ImageDraw, ImageFont
    import segno

    def _font(px):
        return ImageFont.truetype(
            os.path.join(config.FONTS_DIR, "Montserrat[wght].ttf"), px)

    def _qr(url, px=100, quiet=2):
        qr = segno.make(url)
        n = len(qr.matrix)
        s = max(2, px // n)
        size, q = n * s, quiet * s
        img = np.full((size + 2 * q, size + 2 * q, 3), 255, np.uint8)
        dark = np.kron(np.array(qr.matrix, dtype=bool), np.ones((s, s), dtype=bool))
        img[q:q + size, q:q + size][dark] = (20, 20, 20)
        return img

    canvas = Image.new("RGB", (2220, 760), (120, 120, 120))
    d = ImageDraw.Draw(canvas)
    d.rectangle([100, 100, 1060, 660], fill=(244, 238, 230))   # front
    d.rectangle([1160, 100, 2120, 660], fill=(20, 20, 26))     # back
    d.text((580, 280), "URBAN DESIGN", font=_font(52), fill=(58, 50, 44), anchor="mm")
    d.text((580, 360), "INTERIOR DESIGNER", font=_font(30), fill=(58, 50, 44), anchor="mm")
    d.text((580, 420), "PREMIUM PROJECTS", font=_font(24), fill=(58, 50, 44), anchor="mm")
    d.text((1410, 300), "JANE WATTS", font=_font(45), fill=(240, 237, 232), anchor="mm")
    d.text((1340, 360), "MANAGER", font=_font(24), fill=(240, 237, 232), anchor="mm")
    d.text((1310, 430), "+123 456789", font=_font(24), fill=(240, 237, 232), anchor="mm")
    d.text((1360, 470), "123 Gemini City Street", font=_font(22),
           fill=(240, 237, 232), anchor="mm")
    d.text((1380, 510), "youremail@email.com", font=_font(22),
           fill=(240, 237, 232), anchor="mm")
    d.text((1400, 550), "www.yourwebsite.com", font=_font(20),
           fill=(240, 237, 232), anchor="mm")
    arr = cv2.cvtColor(np.array(canvas), cv2.COLOR_RGB2BGR)
    for url, cx, cy in (("https://instagram.com/yourusername", 1860, 400),
                        ("https://t.me/yourusername", 1980, 520)):
        qr = _qr(url)
        y0, x0 = cy - qr.shape[0] // 2, cx - qr.shape[1] // 2
        arr[y0:y0 + qr.shape[0], x0:x0 + qr.shape[1]] = qr
    return arr


def run_worker(worker, timeout_ms=180000):
    """Прогоняет ExportWorker в событийном цикле до done (или таймаут)."""
    res = {"ok": False, "kind": "", "path": ""}
    lines = []
    worker.log.connect(lines.append)
    worker.done.connect(lambda ok, kind, path: res.update(ok=ok, kind=kind, path=path))
    loop = QEventLoop()
    worker.done.connect(loop.quit)
    QTimer.singleShot(timeout_ms, loop.quit)
    if not worker.isRunning():  # _recognize() уже стартует воркер — без double-start
        worker.start()
    loop.exec()
    worker.wait(10000)
    return res, lines


def main():
    app = QApplication(sys.argv)
    load_fallback_fonts()
    fonts.register_qt_fonts()  # встроенные TTF (Playfair/Montserrat) для превью
    win = MainApp()
    tmp = tempfile.mkdtemp(prefix="vkv_test_")
    chrome = config.find_chrome()

    print("[1] Пример (обезличенный)")
    win.load_sample()
    card = win.current_card()
    check("имя-плейсхолдер", card.front.name == "Твоё имя", card.front.name)
    check("эмблема в векторе", len(card.front.logo_d) > 100, str(len(card.front.logo_d)))
    check("QR-заглушки", card.back.qr_ig.startswith("stub:")
          and card.back.qr_tg.startswith("stub:"),
          f"{card.back.qr_ig} / {card.back.qr_tg}")
    _cw = win.menuBar().cornerWidget(Qt.Corner.TopLeftCorner)
    check("лого: левый угол меню чистый (виджет не задан)", _cw is None,
          type(_cw).__name__ if _cw is not None else "None")
    check("лого: иконка окна задана", not win.windowIcon().isNull())
    check("кнопка исходника: две строки",
          win._image.b_open.text().count("\n") == 1, repr(win._image.b_open.text()))
    check("заголовок окна = бренд",
          win.windowTitle() == "Vector Business Cards", win.windowTitle())

    # Показываем окно (offscreen) один раз: вкладки/сплиттер/холсты получают
    # размеры — дальше используются геометрия формы и px-размеры редактора.
    tabs = win.findChild(QTabWidget)
    win.show()
    app.processEvents()
    tabs.setCurrentIndex(1)  # вкладка «Содержимое»: форма + превью
    app.processEvents()

    print("[2] Вырожденные случаи")
    c = win.current_card()
    c.front.logo_w = 0  # логотип есть, а размер viewBox — ноль (рука/баг)
    try:
        front = classic.build_front(c)
        okxml, err = verify.check_svg_xml(front)
        check("logo_w=0 + logo_d: build_front без крэша", okxml, err)
    except Exception as e:
        check("logo_w=0 + logo_d: build_front без крэша", False, repr(e))

    c = win.current_card()
    c.spec.serif = 'Playfair "Display", Georgia, serif'
    front = classic.build_front(c)
    okxml, err = verify.check_svg_xml(front)
    check("кавычки в имени шрифта -> валидный XML", okxml, err)

    win._content.e_qrtg.setText("https://example.com/" + "a" * 4000)
    try:
        win._refresh_preview()
        ok = win.statusBar().currentMessage().startswith("Ошибка сборки SVG")
        check("URL QR за лимитом segno: GUI не падает", ok,
              win.statusBar().currentMessage())
    except Exception as e:
        check("URL QR за лимитом segno: GUI не падает", False, repr(e))
    win.load_sample()

    print("[5] Загрузка растра (альфа / 16 бит)")
    bgra = np.zeros((40, 60, 4), np.uint8)
    bgra[:, :, 3] = 255
    bgra[39, 59] = (200, 150, 50, 255)  # угол: BGR
    p5 = os.path.join(tmp, "alpha.png")
    cv2.imwrite(p5, bgra)
    win._image._load_image(p5)
    px = win._image._item.pixmap().toImage().pixelColor(59, 39)
    check("альфа-PNG: пиксель угла RGB(50,150,200)",
          (px.red(), px.green(), px.blue()) == (50, 150, 200), str(px.getRgb()))

    p6 = os.path.join(tmp, "16bit.png")
    cv2.imwrite(p6, np.full((20, 30, 3), 300, np.uint16))
    win._image._load_image(p6)
    check("16-битный PNG -> 8 бит",
          win._image._img is not None and win._image._img.dtype == np.uint8,
          str(getattr(win._image._img, "dtype", None)))

    # Regression: cv2.imread не читает кириллические пути на Windows
    # (типично: «Скриншоты/макет.jpg») — «содержимое не подгрузилось».
    cyr_dir = os.path.join(tmp, "макет_из_картинки")
    os.makedirs(cyr_dir, exist_ok=True)
    p7 = os.path.join(cyr_dir, "визитка.png")
    _ok, buf = cv2.imencode(".png", np.full((60, 80, 3), 100, np.uint8))
    open(p7, "wb").write(buf.tobytes())  # imwrite на кириллице тоже не пишет
    win._image._load_image(p7)
    check("кириллический путь: изображение подгрузилось",
          win._image._img is not None and win._image._img.shape == (60, 80, 3),
          str(getattr(win._image._img, "shape", None)))
    check("кириллический путь: имя файла в статусе",
          "визитка.png" in win._image._status.text(),
          win._image._status.text())

    print("[7] Трассировка логотипа")
    src = np.full((200, 300, 3), 240, np.uint8)
    src[40:160, 60:240] = 50     # тёмный прямоугольник («чернило»)
    src[80:120, 120:160] = 240   # светлое отверстие
    try:
        res = logo_trace.trace_logo(src, (50, 30, 250, 170))
        check("трассировка: path не пуст", len(res["d"]) > 0)
        check("трассировка: внешний контур + отверстие", res["d"].count("M") >= 2,
              str(res["d"].count("M")))
        check("трассировка: размеры кропа", res["w"] > 0 and res["h"] > 0,
              f"{res['w']}x{res['h']}")
        win._content.set_logo(res["d"], res["w"], res["h"])
        front = classic.build_front(win.current_card())
        okxml, err = verify.check_svg_xml(front)
        check("логотип на карточке: SVG валиден, path на месте",
              okxml and res["d"][:30] in front, err)
    except Exception as e:
        check("трассировка синтетического логотипа", False, repr(e))
    win.load_sample()

    print("[8] Палитра")
    win._content.set_color("accent", "#123456")
    check("set_color: слот обновлён", win._content._colors["accent"] == "#123456",
          win._content._colors["accent"])
    win.load_sample()

    print("[9] Проект: save/load")
    c = win.current_card()
    pj = os.path.join(tmp, "proj.json")
    c.save(pj)
    c2 = cm.Card.load(pj)
    check("round-trip: поля совпадают", c.to_dict() == c2.to_dict())
    d = c.to_dict()
    d["back"]["services_left"] = "услуга 1\nуслуга 2"  # рукоправленный JSON
    c3 = cm.Card.from_dict(d)
    check("рукоправленный JSON: строка -> список услуг",
          c3.back.services_left == ["услуга 1", "услуга 2"], repr(c3.back.services_left))

    print("[10] Превью")
    prev = win._preview
    prev.set_both(classic.build_front(win.current_card(), guides=False),
                  classic.build_back(win.current_card(), guides=False))
    bb = cream_bbox(prev._canvas.grab())
    check("пропорции карточки в превью = 96:56 (aspect-fit, без растяжки)",
          bb is not None and abs((bb[2] - bb[0] + 1) / (bb[3] - bb[1] + 1) - 96 / 56) < 0.03,
          repr(bb))
    pngx = os.path.join(tmp, "prev.png")
    cv2.imwrite(pngx, np.zeros((100, 200, 3), np.uint8))
    prev.show_png(pngx, "front")
    check("show_png: PNG загружен и прикован к стороне",
          prev._png is not None and prev._png_side == "front")
    prev.set_both(classic.build_front(win.current_card(), guides=False),
                  classic.build_back(win.current_card(), guides=False))
    check("смена контента: старый PNG сброшен", prev._png is None)
    check("кнопки сторон checkable", prev._bf.isCheckable() and prev._bb.isCheckable())
    prev.show_side("back")
    check("переключение стороны", prev.current_side() == "back")
    prev.show_side("front")

    print("[14] Форма: группа «Стиль текста» (regression: строки вместо полей шрифтов)")
    cp = win._content
    check("e_serif/e_sans убраны из формы",
          not hasattr(cp, "e_serif") and not hasattr(cp, "e_sans"))
    want = {"name", "title", "slogan", "header", "services_left",
            "services_right", "role", "bname", "phone", "email", "address",
            "burl"}
    check("12 строк стиля (все текстовые блоки)", set(cp._st_size) == want,
          str(sorted(cp._st_size)))
    check("спинбоксы: 1.0–12.0 мм, шаг 0.05",
          all(abs(s.minimum() - 1.0) < 1e-9 and abs(s.maximum() - 12.0) < 1e-9
              and abs(s.singleStep() - 0.05) < 1e-9 for s in cp._st_size.values()))
    check("комбо: только встроенные семьи",
          all(set(c.itemText(i) for i in range(c.count())) == set(fonts.FONT_FAMILIES)
              for c in cp._st_font.values()))
    g1, g2 = cp._st_size["name"].geometry(), cp._st_size["title"].geometry()
    check("ряды не пересекаются (пересечения сетки нет)",
          g1.intersected(g2).isNull(), f"{g1} / {g2}")
    # функционально: изменение строки -> card.style
    base = win.current_card()  # карточка до правок (стиль пустой) — для сброса
    cp._st_size["name"].setValue(7.0)
    st = cp.card().style
    check("кегль 7.0 мм -> card.style", st.get("name", {}).get("size") == 7.0, repr(st))
    cp._st_bold["title"].setChecked(True)
    cp._st_italic["slogan"].setChecked(True)
    cp._st_font["phone"].setCurrentText("Playfair Display")
    st = cp.card().style
    check("B/I/шрифт -> card.style",
          st.get("title", {}).get("bold") is True
          and st.get("slogan", {}).get("italic") is True
          and st.get("phone", {}).get("font") == "Playfair Display", repr(st))
    cp.apply_card(base)
    check("дефолты: card.style пустой", cp.card().style == {}, repr(cp.card().style))
    shot(win, "tab2_style.png")

    print("[12] Полный экспорт classic (SVG с живым текстом + PDF + ZIP)")
    if not chrome:
        check("Chrome найден", False, "не найден — экспорт не проверен")
    else:
        before = set(glob.glob(os.path.join(config.OUT_ROOT, "*.zip")))
        # curves=False — классический путь (кривые — отдельный [20])
        wkr = ExportWorker(win.current_card(), do_pdf=True, do_zip=True, curves=False)
        res, lines = run_worker(wkr)
        check("экспорт завершён", res["ok"], res["path"])
        outdir = res["path"]
        need = {"front.svg", "back.svg", "front.pdf", "back.pdf", "both_sides.pdf"}
        have = set(os.listdir(outdir)) if os.path.isdir(outdir) else set()
        check("файлы на месте", need <= have, str(sorted(need - have)))
        if os.path.isdir(outdir):
            svg_txt = open(os.path.join(outdir, "front.svg"), encoding="utf-8").read()
            check("classic: SVG несёт живой текст", "<text" in svg_txt)
        zips = set(glob.glob(os.path.join(config.OUT_ROOT, "*.zip"))) - before
        if zips:
            z = max(zips, key=os.path.getmtime)
            names = set(zipfile.ZipFile(z).namelist())
            check("ZIP содержит все файлы", need <= names, str(sorted(need - names)))
        else:
            check("ZIP создан", False, "новых zip в out/ не появилось")
        check("проверка: оба QR декодированы", any("QR: OK" in l for l in lines),
              "\n".join(lines[-10:]))
        check("проверка: PDF векторные, с живым текстом",
              any("front.pdf: OK" in l for l in lines)
              and any("back.pdf: OK" in l for l in lines),
              "\n".join(lines[-10:]))

    print("[13] Превью «как в PDF» (адаптивный DPI + кнопка «Вектор»)")
    if chrome:
        prev = win._preview
        prev.show_side("back")
        win._preview_as_pdf()  # реальный код: DPI = точечная ширина холста
        res, _lines = run_worker(win._worker)
        check("рендер стороны: PNG готов",
              res["ok"] and os.path.isfile(res["path"]), res["path"])
        check("PNG прикован к стороне «back»",
              prev._png is not None and prev._png_side == "back")
        pm = QPixmap(res["path"])
        check("чёткость: ширина PNG ≈ ширина экрана (DPI под размер холста)",
              pm.width() >= 0.9 * prev.device_canvas_width(),
              f"pm={pm.width()} device={prev.device_canvas_width()}")
        shot(prev, "pdf_preview_sharp.png")
        prev.show_side("front")
        check("сменили сторону: PNG этой стороне не показывается",
              prev._png_side != prev._side)
        prev.show_side("back")
        check("кнопка «Вектор» активна, пока PNG показан", prev._bvec.isEnabled())
        prev._bvec.click()
        check("«Вектор»: PNG сброшен, кнопка неактивна",
              prev._png is None and not prev._bvec.isEnabled())

    print("[15] Раскладка: снап (unit) + драг (E2E) + reset + round-trip")
    # --- unit: apply_snaps (чистая функция, px) ---
    fld = QRectF(0, 0, 96, 56)
    nr, lines = apply_snaps(QRectF(45, 10, 4, 10), fld, [])
    check("unit: центр в 1 px от центра поля (ближе кромки, 3 px) -> прилип",
          abs(nr.center().x() - 48) < 0.001 and ("v", 48) in lines,
          f"nr={nr} lines={lines}")
    nr, lines = apply_snaps(QRectF(57, 10, 4, 10), fld, [])
    check("unit: 11 px от центра -> свободно, линий нет",
          nr == QRectF(57, 10, 4, 10) and lines == [], f"nr={nr} lines={lines}")
    nr, lines = apply_snaps(QRectF(30, 22, 8, 4), fld, [])
    check("unit: нижняя кромка (2 px) ближе, чем центр (4 px) -> прилип к ней",
          nr.top() == 24 and nr.bottom() == 28 and ("h", 28) in lines,
          f"nr={nr} lines={lines}")
    nr, lines = apply_snaps(QRectF(21.5, 40, 8, 4), fld, [QRectF(20, 30, 10, 10)])
    check("unit: левая кромка в 1.5 px от кромки соседа -> прилип",
          nr.left() == 20 and ("v", 20) in lines, f"nr={nr} lines={lines}")

    # --- E2E: мышь на реальном редакторе ---
    prev = win._preview
    prev.show_side("front")
    prev._blayout.setChecked(True)
    app.processEvents()
    ed = prev._editor
    fit, s = ed._fit()
    check("редактор активен, масштаб px/мм > 0", fit.width() > 100 and s > 0,
          f"fit={fit} s={s}")
    shot(ed, "editor_front.png")
    P, M, R = (QEvent.Type.MouseButtonPress, QEvent.Type.MouseMove,
               QEvent.Type.MouseButtonRelease)

    # (a) свободный ход: name +32 px — снапа нет, смещение = 32 px в мм
    c0 = ed._rects_px()["name"].center()
    ed.mousePressEvent(qme(P, c0))
    ed.mouseMoveEvent(qme(M, c0 + QPointF(32, 0)))
    check("E2E: свободный ход — линий снапа нет",
          ed._drag is not None and ed._drag["lines"] == [],
          f"lines={ed._drag and ed._drag['lines']}")
    ed.mouseReleaseEvent(qme(R, c0 + QPointF(32, 0)))
    lay = win.current_card().layout
    check("E2E: смещение name ≈ 32 px в мм",
          abs(lay["front"]["name"][0] - 32 / s) < 0.05 and lay["front"]["name"][1] == 0.0,
          f"{lay['front']['name']} (ожидало ~{32 / s:.2f}, 0)")

    # (b) снап к центру поля: title +3 px -> дотащили на место (автосброс)
    win._content.set_layout_offset("front", "name", None)  # чистое состояние
    c1 = ed._rects_px()["title"].center()
    ed.mousePressEvent(qme(P, c1))
    ed.mouseMoveEvent(qme(M, c1 + QPointF(3, 0)))
    check("E2E: во время драга видна линия снапа (v)",
          ed._drag is not None and any(k == "v" for k, _ in ed._drag["lines"]),
          f"lines={ed._drag and ed._drag['lines']}")
    shot(ed, "editor_drag_snap.png")
    ed.mouseReleaseEvent(qme(R, c1 + QPointF(3, 0)))
    check("E2E: дотащили на авто-место -> запись смещения удалена",
          "title" not in win.current_card().layout.get("front", {}),
          repr(win.current_card().layout))

    # (c) снап к левой кромке соседа: title влево к левой кромке slogan
    sl = classic.block_rects(win.current_card(), "front")["slogan"]["rect"][0]
    c2 = ed._rects_px()["title"].center()
    dist = (ed._rects_px()["title"].left() - fit.x()) / s - sl  # мм до кромки slogan
    d_px = dist * s + 2  # на 2 px недотянуть -> снап дотянет
    ed.mousePressEvent(qme(P, c2))
    ed.mouseMoveEvent(qme(M, c2 + QPointF(-d_px, 0)))
    check("E2E: линия снапа на левой кромке slogan",
          ed._drag is not None
          and any(k == "v" and abs(v - (fit.x() + sl * s)) < 0.5
                  for k, v in ed._drag["lines"]),
          f"lines={ed._drag and ed._drag['lines']}")
    ed.mouseReleaseEvent(qme(R, c2 + QPointF(-d_px, 0)))
    rr = classic.block_rects(win.current_card(), "front")
    check("E2E: левые кромки title и slogan совпали",
          abs(rr["title"]["rect"][0] - rr["slogan"]["rect"][0]) < 0.01,
          f"title={rr['title']['rect'][0]} slogan={rr['slogan']['rect'][0]}")

    # (d) снап к горизонтальному центру поля: name вверх
    c3 = ed._rects_px()["name"].center()
    d_mm = (c3.y() - fit.y()) / s - 28  # от центра блока до центра поля, мм
    ed.mousePressEvent(qme(P, c3))
    ed.mouseMoveEvent(qme(M, c3 + QPointF(0, -(d_mm * s + 1))))
    check("E2E: линия снапа на гориз. центре поля",
          ed._drag is not None
          and any(k == "h" and abs(v - (fit.y() + 28 * s)) < 0.5
                  for k, v in ed._drag["lines"]),
          f"lines={ed._drag and ed._drag['lines']}")
    ed.mouseReleaseEvent(qme(R, c3 + QPointF(0, -(d_mm * s + 1))))
    rn = win.current_card().layout["front"]["name"]
    check("E2E: center name на гориз. центре поля (dy ≈ -{:.2f})".format(d_mm),
          abs(rn[1] + d_mm) < 0.05, f"dy={rn[1]} (ожидало ~{-d_mm:.2f})")

    # (e) «Сбросить»
    check("«Сбросить» активна, пока есть смещения", prev._breset.isEnabled())
    prev._breset.click()
    check("сброс: layout пуст, кнопка неактивна",
          win.current_card().layout == {} and not prev._breset.isEnabled(),
          repr(win.current_card().layout))

    # (f) round-trip layout через JSON
    win._content.set_layout_offset("front", "name", [1.25, -2.5])
    pj2 = os.path.join(tmp, "proj_layout.json")
    win.current_card().save(pj2)
    c2 = cm.Card.load(pj2)
    check("round-trip: layout пережил save/load",
          c2.layout == {"front": {"name": [1.25, -2.5]}}, repr(c2.layout))
    d = c2.to_dict()
    d["layout"] = {"front": {"logo": [1, 2, 3], "x": "junk"}, "weird": 7,
                   "back": {"phone": [0.5, -1]}}
    check("мусорный layout в JSON: валидация отбросила",
          cm.Card.from_dict(d).layout == {"back": {"phone": [0.5, -1]}})

    prev.show_side("back")
    app.processEvents()
    shot(ed, "editor_back.png")
    prev.show_side("front")
    prev._blayout.setChecked(False)
    win._content.reset_layout("front")

    print("[16] QR-рама: стирание старого места при драге (regression)")
    # --- контроль (детерминированная геометрия): QSvgRenderer при DPR 1.5
    # расплёскивает AA-покрываемость QR-модулей ~1-2 device-px ЗА rect блока;
    # точный fillRect(orig) их не закрывает, fillRect(orig±2) + clip — закрывает.
    # (При DPR 1.0 гало нет — баг виден только на экранах с масштабированием.)
    prev.show_side("back")
    prev._blayout.setChecked(True)
    app.processEvents()
    ed = prev._editor
    card = win.current_card()
    bgc = QColor(card.palette.bg)
    qmm = classic.block_rects(card, "back")["qr_ig"]["rect"]
    DPR_T = 1.5
    cf, cs = QRectF(6, 56.8333, 628, 366.3333), 628 / 96
    W, H = int(628 + 12), int(366.3333 + 12)
    pm = QPixmap(int(W * DPR_T), int(H * DPR_T))
    pm.setDevicePixelRatio(DPR_T)
    pp = QPainter(pm)
    pp.setRenderHint(QPainter.RenderHint.Antialiasing)
    QSvgRenderer(QByteArray(classic.build_back(card, guides=False)
                            .encode("utf-8"))).render(pp, cf)
    pp.end()
    qr = QRectF(cf.x() + qmm[0] * cs, cf.y() + qmm[1] * cs, qmm[2] * cs,
                qmm[3] * cs)  # logical; кольцо меряем в device px
    qrd = QRectF(qr.x() * DPR_T, qr.y() * DPR_T, qr.width() * DPR_T,
                 qr.height() * DPR_T)

    def ring_nonbg(img, rect, off, tol=36):
        """Пиксели, отличающиеся от фона карточки в кольце `off` px за rect."""
        n = 0
        for y in range(max(0, int(rect.top()) - off - 1),
                       min(img.height(), int(rect.bottom()) + off + 2)):
            for x in range(max(0, int(rect.left()) - off - 1),
                           min(img.width(), int(rect.right()) + off + 2)):
                if rect.contains(QPointF(x + 0.5, y + 0.5)):
                    continue
                c = img.pixelColor(x, y)
                if (abs(c.red() - bgc.red()) + abs(c.green() - bgc.green())
                        + abs(c.blue() - bgc.blue())) > tol:
                    n += 1
        return n

    check("контроль: при DPR 1.5 растеризация даёт гало за rect (>20 px)",
          ring_nonbg(pm.toImage(), qrd, 3) > 20, str(ring_nonbg(pm.toImage(), qrd, 3)))

    pm_exact = pm.copy()
    pp = QPainter(pm_exact); pp.fillRect(qr, bgc); pp.end()  # старый код
    check("контроль: точный fillRect(orig) гало НЕ закрывает",
          ring_nonbg(pm_exact.toImage(), qrd, 3) > 20,
          str(ring_nonbg(pm_exact.toImage(), qrd, 3)))

    pm_pad = pm.copy()
    pp = QPainter(pm_pad)
    pp.save(); pp.setClipRect(cf)
    pp.fillRect(qr.adjusted(-2, -2, 2, 2), bgc); pp.restore(); pp.end()  # фикс
    check("контроль: fillRect(orig±2) + clip -> кольцо чистое",
          ring_nonbg(pm_pad.toImage(), qrd, 3) == 0,
          str(ring_nonbg(pm_pad.toImage(), qrd, 3)))

    # --- E2E: драг QR блоком — вокруг старой позиции после release чисто ---
    old = QRectF(ed._rects_px()["qr_ig"])
    c0 = old.center()
    dvec = QPointF(-(old.width() + 15), -(old.height() + 15))  # новая позиция
    ed.mousePressEvent(qme(P, c0))
    ed.mouseMoveEvent(qme(M, c0 + dvec))
    check("E2E: QR-драг активен", ed._drag is not None)
    shot(ed, "editor_qr_drag.png")
    ed.mouseReleaseEvent(qme(R, c0 + dvec))
    app.processEvents()
    res = ring_nonbg(ed.grab().toImage(), old, 3)
    check("E2E: кольцо 3 px вокруг старой позиции QR — чистое", res <= 1,
          f"{res} px")
    off = win.current_card().layout.get("back", {}).get("qr_ig")
    check("E2E: смещение QR закоммичено",
          off is not None and off[0] < -10 and off[1] < -10, repr(off))
    shot(ed, "editor_qr_moved.png")
    win._content.set_layout_offset("back", "qr_ig", None)
    app.processEvents()

    print("[17] Стиль на блок: кегль/шрифт/B/I в SVG + textLength + JSON")

    def _textel(svg, s):
        m = re.search(r"<text[^>]*>" + re.escape(s) + r"</text>", svg)
        return m.group(0) if m else ""

    card = win.current_card()
    check("префакт: стиль пуст", card.style == {}, repr(card.style))
    front0 = classic.build_front(card, guides=False)
    el = _textel(front0, card.front.name)
    check("дефолт name: кегль 6, weight 500, без font-style",
          'font-size="6"' in el and 'font-weight="500"' in el
          and "font-style" not in el, el)

    card.style = {
        "name": {"size": 7.0, "bold": True},
        "slogan": {"italic": True},
        "services_left": {"size": 3.0},
        "header": {"font": "Montserrat", "italic": True},
    }
    front = classic.build_front(card, guides=False)
    back = classic.build_back(card, guides=False)
    el = _textel(front, card.front.name)
    check("name: кегль 7", 'font-size="7"' in el, el)
    check("name: bold -> font-weight 700", 'font-weight="700"' in el, el)
    check("name: textLength 31.5*7/6=36.75", 'textLength="36.75"' in el, el)
    el = _textel(front, card.front.slogan)
    check("slogan: italic -> font-style", 'font-style="italic"' in el, el)
    check("slogan: weight по дефолту 400", 'font-weight="400"' in el, el)
    el = _textel(back, card.back.services_left[0])
    check("услуги: кегль 3", 'font-size="3"' in el, el)
    check("услуги: семья Montserrat", 'font-family="Montserrat"' in el, el)
    el = _textel(back, card.back.header)
    check("header: семья Montserrat (из стиля)", 'font-family="Montserrat"' in el, el)
    check("header: italic", 'font-style="italic"' in el, el)
    # превью пересобрано со стилем (без ошибок сборки)
    win.load_card(card)
    app.processEvents()

    # JSON: round-trip / старый формат / мусор
    c2 = cm.Card.from_dict(card.to_dict())
    check("JSON round-trip: style сохранён", c2.style == card.style, repr(c2.style))
    d_old = dict(card.to_dict()); d_old.pop("style")
    check("старый JSON без \"style\": {}", cm.Card.from_dict(d_old).style == {},
          repr(cm.Card.from_dict(d_old).style))
    d_junk = dict(card.to_dict())
    d_junk["style"] = {"bogus": {"size": 2.0}, "name": {"size": 99.0, "font": "Arial"},
                       "title": {"bold": "yes"}}
    check("мусор: чужие id/кегли/семьи/bool отброшены",
          cm.Card.from_dict(d_junk).style == {},
          repr(cm.Card.from_dict(d_junk).style))
    win.load_card(card)
    app.processEvents()

    print("[18] Офлайн: внешние ссылки в SVG/HTML отсутствуют, шрифты встроены")
    sp0 = win.current_card().spec
    f_cls = classic.build_front(win.current_card())
    b_cls = classic.build_back(win.current_card())
    f_cur = curves.build_front_curves(win.current_card())
    html_pdf = pdf_export.wrap_html(f_cur, sp0.field_w, sp0.field_h)
    for _name, _s in (("classic front", f_cls), ("classic back", b_cls),
                      ("curves front", f_cur), ("HTML для PDF", html_pdf)):
        _bad = [p for p in ("fonts.googleapis", "fonts.gstatic", "url('http",
                            'url("http', "<link") if p in _s]
        check(f"офлайн: {_name} — без внешних ссылок", not _bad, ", ".join(_bad))
    _nqt = fonts.register_qt_fonts()
    check("офлайн: вшитые TTF зарегистрированы в Qt (4 шт.)", _nqt >= 4, str(_nqt))

    print("[19] Undo/redo раскладки (Ctrl+Z / Ctrl+Y) и undo «Сбросить»")
    cp = win._content
    # фокус вне текстовых полей — иначе Ctrl+Z идёт в undo текста (и это правильно)
    win._preview._breset.setFocus()
    app.processEvents()

    def ctrl(key_):
        for t in (QEvent.Type.KeyPress, QEvent.Type.KeyRelease):
            QApplication.sendEvent(win, QKeyEvent(t, key_, Qt.KeyboardModifier.ControlModifier))
        app.processEvents()

    check("префакт: история пуста", not cp.has_undo() and not cp.has_redo())
    check("меню: «Отменить» неактивна", not win.a_undo.isEnabled())
    cp.set_layout_offset("front", "name", [4.0, 0.0])
    check("смещение: записано в layout",
          cp.card().layout == {"front": {"name": [4.0, 0.0]}}, repr(cp.card().layout))
    check("меню: «Отменить» активна",
          win.a_undo.isEnabled() and not win.a_redo.isEnabled())
    ctrl(Qt.Key.Key_Z)
    check("Ctrl+Z: layout откатился", cp.card().layout == {}, repr(cp.card().layout))
    _rf = win._preview._renderers.get("front")
    check("Ctrl+Z: превью на месте (рендерер front валиден)",
          _rf is not None and _rf.isValid())
    check("меню: «Повторить» активна",
          win.a_redo.isEnabled() and not win.a_undo.isEnabled())
    ctrl(Qt.Key.Key_Y)
    check("Ctrl+Y: смещение вернулось",
          cp.card().layout == {"front": {"name": [4.0, 0.0]}}, repr(cp.card().layout))
    cp.set_layout_offset("back", "bname", [3.0, 2.0])
    win._preview.show_side("back")
    win._preview._breset.click()
    app.processEvents()
    check("«Сбросить»: back очищен", not cp.card().layout.get("back"),
          repr(cp.card().layout))
    ctrl(Qt.Key.Key_Z)
    check("Ctrl+Z после «Сбросить»: смещение восстановлено",
          cp.card().layout.get("back") == {"bname": [3.0, 2.0]}, repr(cp.card().layout))
    win.load_sample()  # история к последующим сценариям — чистая
    app.processEvents()
    check("load_sample: история очищена", not cp.has_undo() and not cp.has_redo())

    print("[20] Кривые: экспорт SVG без <text>, PDF 0 шрифтов / 0 текста / 0 растров")
    if not chrome:
        check("Chrome найден", False, "не найден — кривые не проверены")
    else:
        wkr = ExportWorker(win.current_card(), do_pdf=True, do_zip=False, curves=True)
        res, lines = run_worker(wkr)
        check("кривые: экспорт завершён", res["ok"], res["path"])
        outdir = res["path"]
        if os.path.isdir(outdir):
            fs = open(os.path.join(outdir, "front.svg"), encoding="utf-8").read()
            bs = open(os.path.join(outdir, "back.svg"), encoding="utf-8").read()
            check("кривые: в экспортных SVG нет <text>",
                  "<text" not in fs and "<text" not in bs,
                  f"front={fs.count('<text')} back={bs.count('<text')}")
            check("кривые: без @font-face / вшитых шрифтов",
                  "@font-face" not in fs and "data:font" not in fs
                  and "@font-face" not in bs)
            check("кривые: SVG — только path/rect/circle/line",
                  set(re.findall(r"<(text|image|use)\b", fs + bs)) == set(),
                  str(re.findall(r"<(text|image|use)\b", fs + bs)[:5]))
            fpng = os.path.join(outdir, "_front_check.png")
            verify.render_pdf_png(os.path.join(outdir, "front.pdf"), fpng, dpi=100)
            ink = (np.abs(cv2.imread(fpng).astype(int)
                   - np.array([230, 238, 244])).sum(axis=2) > 60).mean()
            check("кривые: контент нарисован (покрываемость чернил > 2%)",
                  ink > 0.02, f"{ink:.3f}")
        audit_lines = [l for l in lines if ".pdf:" in l]
        check("кривые: front.pdf OK (шрифты=0, текст=0)",
              any("front.pdf: OK" in l and "шрифты=0" in l and "текст=0" in l
                  for l in audit_lines), "\n".join(audit_lines))
        check("кривые: back.pdf OK",
              any("back.pdf: OK" in l and "шрифты=0" in l and "текст=0" in l
                  for l in audit_lines), "\n".join(audit_lines))
        check("кривые: both.pdf OK (2 стр.)",
              any("both.pdf: OK" in l and "стр=2" in l for l in audit_lines),
              "\n".join(audit_lines))
        check("кривые: QR декодируются", any("QR: OK" in l for l in lines),
              "\n".join(lines[-6:]))

    print("[21] i18n: 9 языков, смена языка, RTL, сохранение state")
    ru_keys = set(i18n._STR["ru"])
    check("полнота ключей: 9 локалей = ru",
          len(ru_keys) == 144 and all(set(d) == ru_keys for d in i18n._STR.values()),
          str({c: len(d) for c, d in i18n._STR.items()}))
    check("ru по умолчанию", i18n.current() == "ru")
    check("ru: кнопка «Открыть макет из картинки» в 2 строки",
          win._image.b_open.text().count("\n") == 1, repr(win._image.b_open.text()))

    def lang_idx(code):
        return next(i for i, (c, _n) in enumerate(i18n.LANGS) if c == code)

    win.cb_lang.setCurrentIndex(lang_idx("en"))
    app.processEvents()
    check("en: язык сменился", i18n.current() == "en")
    check("en: вкладка", win._tabs.tabText(0) == "Source", win._tabs.tabText(0))
    check("en: меню", win._m_file.title() == "File", win._m_file.title())
    check("en: кнопка исходника",
          win._image.b_open.text() == "Open layout\nfrom image",
          repr(win._image.b_open.text()))
    check("en: группа «Стиль текста»", win._content.g_st.title() == "Text style",
          win._content.g_st.title())
    check("заголовок окна = бренд (не переводится)",
          win.windowTitle() == "Vector Business Cards", win.windowTitle())

    # state не сбрасывается retranslate: режимная кнопка и слот-комбо
    win._image.b_pipe.setChecked(True)
    win._image.c_slot.setCurrentIndex(2)

    win.cb_lang.setCurrentIndex(lang_idx("ar"))
    app.processEvents()
    check("ar: RTL-направление",
          win.layoutDirection() == Qt.LayoutDirection.RightToLeft)
    check("ar: вкладка на арабском",
          win._tabs.tabText(0) == "المصدر", win._tabs.tabText(0))

    win.cb_lang.setCurrentIndex(0)  # обратно в ru
    app.processEvents()
    check("ru: обратно LTR",
          win.layoutDirection() == Qt.LayoutDirection.LeftToRight)

    for code, tab0 in (("zh", "原始图"), ("ja", "元画像"), ("ko", "원본")):
        win.cb_lang.setCurrentIndex(lang_idx(code))
        app.processEvents()
        check(f"{code}: вкладка «{tab0}» на родном языке",
              win._tabs.tabText(0) == tab0, win._tabs.tabText(0))
    win.cb_lang.setCurrentIndex(0)  # ru — для последующих сценариев
    app.processEvents()

    check("state: пипетка остаётся активной после смен языка",
          win._image.b_pipe.isChecked())
    check("state: слот-комбо (currentData)",
          win._image.c_slot.currentData() == "name",
          repr(win._image.c_slot.currentData()))

    print("[22] Тема: переключатель светлый/тёмный, ширина комбо языков")
    def _probe():
        """Красный канал иконки в точке (7,10): луна — тёмная (<100),
        солнце — светлая (>200). cacheKey не подходит: он уникален
        на объект, а не на содержимое пикмапа."""
        img = win.b_theme.icon().pixmap(20, 20).toImage()
        d = img.devicePixelRatioF() or 1.0
        return img.pixelColor(int(7 * d), int(10 * d)).red()
    check("переключатель: checkable, по умолчанию светлый, иконка — луна",
          win.b_theme.isCheckable() and not win.b_theme.isChecked()
          and win.b_theme.icon() is not None and _probe() < 100)
    check("светлый: QSS приложения пуст", app.styleSheet() == "")
    hint = win.cb_lang.sizeHint().width()
    check("комбо языков: мин. ширина = 120% от sizeHint",
          abs(win.cb_lang.minimumWidth() - int(hint * 1.2)) <= 1,
          f"min={win.cb_lang.minimumWidth()} hint={hint}")
    win.b_theme.click()
    app.processEvents()
    check("тёмный: QSS применён", len(app.styleSheet()) > 100)
    check("тёмный: холст превью с тёмным фоном",
          "#2A2D31" in win._preview._canvas.styleSheet(),
          win._preview._canvas.styleSheet())
    check("тёмный: иконка переключателя — солнце", _probe() > 200)
    win.b_theme.click()
    app.processEvents()
    check("обратно в светлый: QSS сброшен, иконка — луна",
          app.styleSheet() == "" and _probe() < 100)

    print("[23] Распознавание: core на синтетике (2 карточки) + GUI-путь (рамка)")
    from core import card_parse as cp
    tess = config.find_tesseract()
    check("tesseract найден (бандл/PATH)", bool(tess), str(tess))
    if tess:
        img2 = build_photo()
        quads2 = cp.detect_card_rects(img2)
        check("detect_card_rects: 2 квада", len(quads2) == 2, str(len(quads2)))
        card2, rep2 = cp.parse_card(img2, quads=quads2, tesseract=tess,
                                    log=lambda m: None)
        check("sides = [front, back]", rep2["sides"] == ["front", "back"],
              str(rep2["sides"]))
        fn = card2.front.name.upper()
        check("front.name URBAN DESIGN", "URBAN" in fn and "DESIGN" in fn,
              card2.front.name)
        check("front.title INTERIOR", "INTERIOR" in card2.front.title.upper(),
              card2.front.title)
        check("front.slogan PREMIUM", "PREMIUM" in card2.front.slogan.upper(),
              card2.front.slogan)
        check("back.name JANE", "JANE" in card2.back.name.upper(), card2.back.name)
        check("back.role MANAGER", "MANAGER" in card2.back.role.upper(),
              card2.back.role)
        check("back.phone 123456789",
              "123456789" in re.sub(r"\D", "", card2.back.phone), card2.back.phone)
        check("back.email", "@" in card2.back.email and len(card2.back.email) >= 10,
              card2.back.email)
        check("back.address Gemini", "gemini" in card2.back.address.lower(),
              card2.back.address)
        check("qr_ig декод", card2.back.qr_ig == "https://instagram.com/yourusername",
              card2.back.qr_ig)
        check("qr_tg декод", card2.back.qr_tg == "https://t.me/yourusername",
              card2.back.qr_tg)
        # v1.2.2: сайт размещается в блоке burl (ранее — unplaced «сайт: …»).
        # Точное сравнение нельзя: OCR 20-пиксельной синтетики даёт
        # 'www yourwebsite.com' — показываем как прочитано, без «исправления»
        check("back.url — сайт",
              "yourwebsite" in (card2.back.url or "").lower(),
              repr(card2.back.url))
        check("сайт не в unplaced",
              not any("yourwebsite" in u for u in rep2["unplaced"]),
              str(rep2["unplaced"]))
        check("front.bg_image пустой (плоский фон)", card2.front.bg_image == "",
              str(len(card2.front.bg_image)))
        check("back.bg_image пустой (плоский фон)", card2.back.bg_image == "",
              str(len(card2.back.bg_image)))
        # review-фикс: имя с оборота — бид "bname" в шаблоне; общая запись
        # "name" затирает кегль лицевой (52 px > 45 px у синтетики)
        check("стиль: name(лицо) > bname(оборот), без коллизии",
              card2.style.get("name", {}).get("size", 0)
              > card2.style.get("bname", {}).get("size", 0),
              repr(card2.style))
        bg = tuple(int(card2.palette.bg[i:i + 2], 16) for i in (1, 3, 5))
        check("palette.bg ~ фон front (Δ<=24/канал)",
              all(abs(a - b) <= 24 for a, b in zip(bg, (244, 238, 230))),
              card2.palette.bg)
        offs2 = [o for s in card2.layout.values() for o in s.values()]
        check("layout: все |off| < 20 мм",
              len(offs2) > 0 and all(max(abs(dx), abs(dy)) < 20
                                     for dx, dy in offs2), str(offs2))
        for side, svg in (("front", classic.build_front(card2)),
                          ("back", classic.build_back(card2))):
            okxml, err = verify.check_svg_xml(svg)
            check(f"SVG {side} (после parse)", okxml, err)
        try:
            cp.parse_card(img2, tesseract=None)
            check("TesseractMissing без tesseract", False)
        except cp.TesseractMissing:
            check("TesseractMissing без tesseract", True)

        # --- GUI-путь: ручная рамка на back + «Распознать карточку» -> форма ---
        from unittest.mock import patch
        from PyQt6.QtWidgets import QMessageBox as _QMB
        png2 = os.path.join(tmp, "photo2.png")
        cv2.imwrite(png2, img2)
        win._image.b_card.setChecked(True)  # снимает пипетку из [21]
        win._image._load_image(png2)
        check("GUI: картинка загружена", win._image._img is not None)
        h2, w2 = win._image._img.shape[:2]
        win._image.finish_card_rect(QPointF(w2 * 0.52, h2 * 0.1),
                                    QPointF(w2 * 0.97, h2 * 0.9))
        check("GUI: 1 ручная рамка", len(win._image._card_rects) == 1,
              str(win._image._card_rects))
        check("GUI: card_quads 4x2", win._image.card_quads()[0].shape == (4, 2))
        captured = []

        def _mb(*a, **k):  # QMessageBox: модалка блокировала бы offscreen-тест
            captured.append(a[2] if len(a) > 2 else "")
            return _QMB.StandardButton.Ok

        with patch.object(_QMB, "information", _mb), \
                patch.object(_QMB, "warning", _mb):
            win._recognize()
            check("GUI: воркер запущен",
                  win._parse_worker is not None and win._parse_worker.isRunning())
            res2, _lines2 = run_worker(win._parse_worker, timeout_ms=120000)
        check("GUI: ok=True", res2["ok"], str(res2.get("path"))[:80])
        check("GUI: Card", isinstance(res2["kind"], cm.Card))
        check("GUI: диалог parse_done",
              any("Распознано" in c for c in captured), str(captured)[:120])
        check("GUI: email в форме",
              win._content.e_bemail.text() == "youremail@email.com",
              win._content.e_bemail.text())
        check("GUI: phone в форме",
              "123456789" in re.sub(r"\D", "", win._content.e_bphone.text()),
              win._content.e_bphone.text())
        win._image.b_card.setChecked(False)
        win._image.b_rect.setChecked(True)
        win._image._card_rects = []
    else:
        print("  tesseract не установлен — секция [23] пропущена")

    print("[24] Регрессия на реальных фото (headless; skip без каталога)")
    TDIR24 = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                          "визитки для тестов распознавания и парсинга данных")
    photos24 = [p for p in glob.glob(os.path.join(TDIR24, "*"))
                if p.lower().endswith((".jpg", ".jpeg", ".png"))]
    if not photos24:
        print("  каталог с фото не найден — секция [24] пропущена")
    else:
        from core import card_parse as cp
        tess24 = config.find_tesseract()
        if not tess24:
            print("  tesseract не установлен — секция [24] пропущена")
        else:
            def _pick24(sub):
                for p in photos24:
                    if sub in os.path.basename(p).lower():
                        return p
                return None

            def _has24(hay, *needles):
                hay = (hay or "").lower()
                return any(n.lower() in hay for n in needles)

            parsed24 = []
            for tag, sub in (("img1", "photo"), ("v1", "версия 1"),
                             ("v2", "версия 2")):
                p = _pick24(sub)
                if not p:
                    print(f"  ! фото {tag} («{sub}») не найдено — пропускаю")
                    continue
                img24 = cp.load_image(p)
                if img24 is None:
                    print(f"  ! фото {tag} не загрузилось — пропускаю")
                    continue
                card24, rep24 = cp.parse_card(img24, tesseract=tess24,
                                              log=lambda m: None)
                parsed24.append((tag, card24, rep24))

            MB24 = 4 * 1024 * 1024  # v1.2.2: фон в 2x (1920x1120) — PNG крупнее
            for tag, card24, rep24 in parsed24:  # общие: SVG + размер bg_image
                for side, svg in (("front", classic.build_front(card24)),
                                  ("back", classic.build_back(card24))):
                    okxml, err = verify.check_svg_xml(svg)
                    check(f"{tag}: SVG {side} валиден", okxml, err)
                for side in ("front", "back"):
                    check(f"{tag}: {side}.bg_image < 4МБ",
                          len(getattr(card24, side).bg_image) < MB24,
                          str(len(getattr(card24, side).bg_image)))

            # v1.2.2: фон с фото — 2x (1920x1120, 508 DPI) для исходников
            # >=15 px/мм (v1/v2), 1x (960x560) для низкого разрешения (img1)
            def _bg_shape(b64):
                raw = base64.b64decode(b64.split(",", 1)[1])
                im = cv2.imdecode(np.frombuffer(raw, np.uint8), cv2.IMREAD_COLOR)
                return im.shape[:2] if im is not None else None

            for tag, card24, rep24 in parsed24:
                if tag == "v2" and card24.front.bg_image:
                    check("v2: front.bg 2x (1920x1120)",
                          _bg_shape(card24.front.bg_image) == (1120, 1920),
                          repr(_bg_shape(card24.front.bg_image)))
                if tag == "img1" and card24.front.bg_image:
                    check("img1: front.bg 1x (960x560) — низкий исходник",
                          _bg_shape(card24.front.bg_image) == (560, 960),
                          repr(_bg_shape(card24.front.bg_image)))

            for tag, card24, rep24 in parsed24:  # img1: градиент + контакты
                if tag != "img1":
                    continue
                check("img1: name+title — INTERIOR/URBAN",
                      _has24(card24.front.name + " " + card24.front.title,
                             "interior", "urban"),
                      card24.front.name + " | " + card24.front.title)
                check("img1: back.role — MANAGER",
                      _has24(card24.back.role, "manager"), card24.back.role)
                check("img1: back.name — JANE/YANE",
                      _has24(card24.back.name, "jane", "yane"), card24.back.name)
                check("img1: back.phone 123456789",
                      "123456789" in re.sub(r"\D", "", card24.back.phone),
                      card24.back.phone)
                check("img1: back.email", "@" in card24.back.email,
                      card24.back.email)
                # v1.2.2: сайт из unplaced — в поле back.url (бид burl)
                check("img1: back.url — www",
                      "www" in (card24.back.url or "").lower(),
                      repr(card24.back.url))
                check("img1: front.bg_image != '' (градиент)",
                      card24.front.bg_image != "", "пусто")

            # Ожидания по реальным фото — PII, в репозиторий не кладётся:
            # expected_regression.json лежит рядом с фото (папка в .gitignore).
            # Нет фикстура — контентные проверки v1/v2 пропускаются.
            import json as _json
            xp = os.path.join(TDIR24, "expected_regression.json")
            exp24 = _json.load(open(xp, encoding="utf-8")) if os.path.exists(xp) else {}
            if not exp24 and any(t in ("v1", "v2") for t, _c, _r in parsed24):
                print("  фикстур expected_regression.json нет — v1/v2 контентные "
                      "проверки пропущены")

            for tag, card24, rep24 in parsed24:  # v1: крем, flat, услуги чистые
                if tag != "v1" or "v1" not in exp24:
                    continue
                e = exp24["v1"]
                check("v1: front.name (фикстур)",
                      _has24(card24.front.name, *e["front_name_any"]),
                      card24.front.name)
                check("v1: front.title (фикстур)",
                      _has24(card24.front.title, *e["front_title_any"]),
                      card24.front.title)
                check("v1: front.slogan (фикстур)",
                      _has24(card24.front.slogan, *e["front_slogan_any"]),
                      card24.front.slogan)
                check("v1: back.name (фикстур)",
                      _has24(card24.back.name, *e["back_name_any"]),
                      card24.back.name)
                check("v1: back.role != name",
                      card24.back.role.lower() != card24.back.name.lower(),
                      card24.back.role + " | " + card24.back.name)
                svc24 = " ".join(card24.back.services_left
                                 + card24.back.services_right).lower()
                check("v1: услуги без имени/роли",
                      all(f not in svc24 for f in e["services_forbid"]), svc24)
                check("v1: back.phone (фикстур) без '@'",
                      e["back_phone_sub"] in card24.back.phone
                      and not card24.back.phone.lstrip().startswith("@"),
                      card24.back.phone)
                check("v1: back.header (фикстур)",
                      _has24(card24.back.header, *e["back_header_any"]),
                      card24.back.header)
                check("v1: front.bg_image == '' (плоский крем)",
                      card24.front.bg_image == "",
                      str(len(card24.front.bg_image)))

            for tag, card24, rep24 in parsed24:  # v2: дерево + цветные QR
                if tag != "v2" or "v2" not in exp24:
                    continue
                e = exp24["v2"]
                check("v2: back.name (фикстур) без '='",
                      _has24(card24.back.name, *e["back_name_any"])
                      and "=" not in card24.back.name, card24.back.name)
                check("v2: back.role (фикстур)",
                      _has24(card24.back.role, *e["back_role_any"]),
                      card24.back.role)
                check("v2: front.bg_image != '' (дерево)",
                      card24.front.bg_image != "", "пусто")
                nqr24 = sum(1 for u in (card24.back.qr_ig, card24.back.qr_tg)
                            if u and not u.startswith("stub:"))
                if nqr24 >= 2:
                    check("v2: QR — instagram",
                          "instagram" in card24.back.qr_ig.lower(),
                          card24.back.qr_ig)
                    check("v2: QR — telegram",
                          "t.me" in card24.back.qr_tg.lower(),
                          card24.back.qr_tg)
                else:
                    print(f"  [warn] v2: QR декодировано {nqr24}/2 — "
                          f"{card24.back.qr_ig!r} / {card24.back.qr_tg!r}")

    print("[25] Флаер: формат, форма, автораскладка, экспорт (PDF+аудит+QR+CMYK)")
    from core import flyer_model as fm
    from gui.flyer_pane import FlyerPane
    win.new_flyer()
    f0 = win.current_card()
    check("новый флаер: тип Flyer", isinstance(f0, fm.Flyer), type(f0).__name__)
    check("новый флаер: форма FlyerPane активна",
          isinstance(win._pane(), FlyerPane) and win._panes.currentIndex() == 1)
    check("новый флаер: редактор раскладки скрыт",
          not win._preview._blayout.isVisibleTo(win._preview))
    win.load_sample()
    fs = win.current_card()
    check("сэмпл флаера загружен", fs.back.brand and fs.front.hero, repr(fs.front.hero))
    check("форма: бренд в поле", win._flyer.e_brand.text() == fs.back.brand,
          win._flyer.e_brand.text())
    check("форма: прайс строками", fs.back.price_rows and "\t" in fs.back.price_rows[0],
          repr(fs.back.price_rows[:2]))
    check("QR-заглушки флаера", fs.back.qr_ig.startswith("stub:")
          and fs.back.qr_tg.startswith("stub:"))
    # round-trip формы: flyer() == сэмпл по ключевым полям
    fb = win._flyer.flyer()
    check("форма->модель: round-trip",
          fb.back.brand == fs.back.brand and fb.front.hero == fs.front.hero
          and fb.back.price_rows == fs.back.price_rows
          and fb.spec.trim_w == fs.spec.trim_w and fb.palette.sale == fs.palette.sale)
    # undo/redo раскладки у флаера нет
    check("раскладки нет: has_undo False", not win._flyer.has_undo())
    tabs.setCurrentIndex(1)
    app.processEvents()
    shot(win._preview, "flyer_preview.png")
    tabs.setCurrentIndex(2)
    app.processEvents()
    shot(win._flyer, "flyer_form.png")

    if chrome:
        wkr = ExportWorker(win.current_card(), do_pdf=True, do_zip=False,
                           curves=True, do_cmyk=True)
        res, lines = run_worker(wkr)
        check("флаер: экспорт завершён", res["ok"], str(res["path"]))
        audit_lines = [l for l in lines if ".pdf:" in l]
        check("флаер: front.pdf OK (кривые, ≤3 растра)",
              any("front.pdf: OK" in l for l in audit_lines), "\n".join(audit_lines))
        check("флаер: back.pdf OK", any("back.pdf: OK" in l for l in audit_lines),
              "\n".join(audit_lines))
        check("флаер: both.pdf OK (2 стр.)",
              any("both.pdf: OK" in l and "стр=2" in l for l in audit_lines),
              "\n".join(audit_lines))
        check("флаер: QR (заглушки нерабочие) — проверка зелёная",
              any("QR: OK" in l for l in lines), "\n".join(lines[-6:]))
        outd = res["path"]
        if config.find_gs():
            check("флаер: CMYK-файл создан",
                  os.path.isfile(os.path.join(outd, "both_sides_cmyk.pdf")), outd)
        else:
            check("флаер: без Ghostscript — подсказка в логе",
                  any("Ghostscript" in l for l in lines), "\n".join(lines[-6:]))
    else:
        print("  Chrome не найден — экспорт флаера пропущен")

    # возврат к визитке: классический путь не затронут
    win.new_card()
    check("назад к визитке: тип Card", isinstance(win.current_card(), cm.Card))
    check("назад к визитке: редактор раскладки виден",
          win._preview._blayout.isVisibleTo(win._preview))

    win.close()
    print()
    if FAILS:
        print(f"== gui_tests: FAIL ({len(FAILS)}): {', '.join(FAILS)} ==")
        return 1
    print("== gui_tests: PASS — все сценарии зелёные ==")
    return 0


if __name__ == "__main__":
    sys.exit(main())
