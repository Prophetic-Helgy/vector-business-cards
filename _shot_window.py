# -*- coding: utf-8 -*-
"""Offscreen-скриншоты для кампании: окно (ru, en, тёмная тема) +
front/back обезличенного примера (QSvgRenderer, офлайн)."""
import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PyQt6.QtCore import QByteArray, QRectF
from PyQt6.QtGui import QPainter, QPixmap
from PyQt6.QtSvg import QSvgRenderer
from PyQt6.QtWidgets import QApplication

import i18n
from core import fonts
from gui.app import MainApp
from templates import classic

app = QApplication([])
fonts.register_qt_fonts()
win = MainApp()
win.load_sample()
win.resize(1180, 760)
win.show()
for _ in range(10):
    app.processEvents()


def grab(name):
    pm = win.grab()
    pm.save(f"test_shots/{name}")
    print("saved", name, pm.size())


win._tabs.setCurrentIndex(1)  # вкладка «Содержимое»: форма + превью карточки
app.processEvents()
grab("app_window_ru.png")
en_idx = next(i for i, (c, _n) in enumerate(i18n.LANGS) if c == "en")
win.cb_lang.setCurrentIndex(en_idx)
app.processEvents()
grab("app_window_en.png")
win.cb_lang.setCurrentIndex(0)
app.processEvents()
# Тёмная тема: окно в тёмном стиле (язык — ru), потом обратно в светлый.
win.b_theme.click()
app.processEvents()
grab("app_window_dark.png")
win.b_theme.click()
app.processEvents()

card = win._content.card()
W, H = 1920, 1120  # 96×56 мм — пропорция 12:7
for side in ("front", "back"):
    svg = classic.build_front(card) if side == "front" else classic.build_back(card)
    r = QSvgRenderer(QByteArray(svg.encode("utf-8")))
    pm = QPixmap(W, H)
    pm.fill(0xE9E6E1)
    p = QPainter(pm)
    # render(p) без rect тянет SVG на весь девайс — рисуем в явный
    # aspect-fit-rect (как _Canvas в приложении).
    ds = r.defaultSize()
    s = min(W / ds.width(), H / ds.height())
    s = min(s, classic.PREVIEW_PXMM_CAP * classic.CW / ds.width())  # см. classic
    fw, fh = ds.width() * s, ds.height() * s
    r.render(p, QRectF((W - fw) / 2, (H - fh) / 2, fw, fh))
    p.end()
    pm.save(f"test_shots/{side}_anonymized.png")
    print("saved", f"{side}_anonymized.png", pm.size())
