# -*- coding: utf-8 -*-
"""Встроенные шрифты (OFL): Playfair Display + Montserrat, переменные wght 400..900.

Приложение полностью офлайн: шрифты лежат в fonts/ и идут в бандле,
никаких сетевых запросов.
- SVG/HTML для PDF: @font-face + data: URI (base64) — шрифт вшит в файл.
- Превью Qt: QFontDatabase.addApplicationFont — QSvgRenderer резолвит
  font-family по имени (Qt сам @font-face из <style> SVG не читает).
Лицензия: SIL OFL (fonts/OFL.txt).
"""
import base64
import os

import config

FONT_FILES = {
    ("Playfair Display", "normal"): "PlayfairDisplay[wght].ttf",
    ("Playfair Display", "italic"): "PlayfairDisplay-Italic[wght].ttf",
    ("Montserrat", "normal"): "Montserrat[wght].ttf",
    ("Montserrat", "italic"): "Montserrat-Italic[wght].ttf",
}

# Доступные для выбора — только встроенные: детерминизм офлайна и «в кривые».
FONT_FAMILIES = ["Playfair Display", "Montserrat"]

_uris = {}


def font_data_uri(family, style="normal"):
    """data: URI (base64) TTF семейства/стиля."""
    key = (family, style)
    if key not in _uris:
        with open(os.path.join(config.FONTS_DIR, FONT_FILES[key]), "rb") as f:
            _uris[key] = "data:font/ttf;base64," + base64.b64encode(f.read()).decode("ascii")
    return _uris[key]


def font_face_css():
    """@font-face для 2 семейств × normal/italic (переменные, wght 400 900)."""
    out = []
    for fam in FONT_FAMILIES:
        for style in ("normal", "italic"):
            out.append(f"@font-face{{font-family:'{fam}';font-style:{style};"
                       f"font-weight:400 900;"
                       f"src:url({font_data_uri(fam, style)}) format('truetype');}}")
    return "".join(out)


def register_qt_fonts():
    """Регистрирует 4 TTF в Qt (для превью через QSvgRenderer). Число успешных."""
    from PyQt6.QtGui import QFontDatabase
    n = 0
    for fname in FONT_FILES.values():
        path = os.path.join(config.FONTS_DIR, fname)
        if os.path.exists(path) and QFontDatabase.addApplicationFont(path) >= 0:
            n += 1
    return n
