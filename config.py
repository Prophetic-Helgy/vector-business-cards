# -*- coding: utf-8 -*-
"""Постоянные настройки программы. Пути относительны от папки программы.

Frozen (PyInstaller): read-only-ресурсы (samples/) — из бандля (_MEIPASS),
writable-каталог out/ — рядом с exe (бандль при запуске распаковывается
во временную папку и чистится).
"""
import os
import sys

if getattr(sys, "frozen", False):  # запущено как .exe (PyInstaller)
    APP_ROOT = os.path.dirname(os.path.abspath(sys.executable))  # writable
    BUNDLE_ROOT = getattr(sys, "_MEIPASS", APP_ROOT)             # read-only
else:
    APP_ROOT = os.path.dirname(os.path.abspath(__file__))
    BUNDLE_ROOT = APP_ROOT

CORE_DIR = os.path.join(BUNDLE_ROOT, "core")
TEMPLATES_DIR = os.path.join(BUNDLE_ROOT, "templates")
GUI_DIR = os.path.join(BUNDLE_ROOT, "gui")
SAMPLES_DIR = os.path.join(BUNDLE_ROOT, "samples")
FONTS_DIR = os.path.join(BUNDLE_ROOT, "fonts")
OUT_ROOT = os.path.join(APP_ROOT, "out")

# Лого приложения (иконка окна: тайтл-бар + панель задач)
LOGO_PATH = os.path.join(BUNDLE_ROOT, "лого.jpg")

# Нейтральная векторная эмблема (заглушка логотипа в обезличенном примере)
SAMPLE_LOGO_SVG = os.path.join(SAMPLES_DIR, "placeholder_logo.svg")
SAMPLE_CARD_JSON = os.path.join(SAMPLES_DIR, "sample_card.json")

# --- Chrome / Edge (для headless print-to-PDF). Путь можно переопределить в GUI. ---
CHROME_CANDIDATES = [
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files\Google\Chrome SxS\Application\chrome.exe",
    os.environ.get("PROGRAMFILES", "") + r"\Google\Chrome\Application\chrome.exe",
    # Edge — тот же headless print-to-PDF; спасает машины без Chrome.
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    os.environ.get("PROGRAMFILES(X86)", "") + r"\Microsoft\Edge\Application\msedge.exe",
    os.environ.get("PROGRAMFILES", "") + r"\Microsoft\Edge\Application\msedge.exe",
]


def find_chrome():
    """Возвращает путь к chrome.exe/msedge.exe, либо None."""
    for p in CHROME_CANDIDATES:
        if p and os.path.exists(p):
            return p
    return None


# --- Tesseract (OCR: авто-разбор макета, v1.2). Бандл: tesseract/ рядом с приложением. ---
TESSERACT_CANDIDATES = [
    os.path.join(BUNDLE_ROOT, "tesseract", "tesseract.exe"),
    os.environ.get("PROGRAMFILES", "") + r"\Tesseract-OCR\tesseract.exe",
    os.environ.get("PROGRAMFILES(X86)", "") + r"\Tesseract-OCR\tesseract.exe",
]


def find_tesseract():
    """Возвращает путь к tesseract.exe (бандл -> winget -> PATH), либо None."""
    for p in TESSERACT_CANDIDATES:
        if p and os.path.exists(p):
            return p
    import shutil
    return shutil.which("tesseract")


def ensure_out(sub=""):
    d = os.path.join(OUT_ROOT, sub) if sub else OUT_ROOT
    os.makedirs(d, exist_ok=True)
    return d
