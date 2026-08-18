# -*- coding: utf-8 -*-
"""Темы светлая/тёмная: QSS приложения, стили холстов, иконка переключателя.

LIGHT_QSS = "" — системная светлая тема (по умолчанию).
DARK_QSS — нейтральная серо-синяя тёмная палитра: все элементы окна
(меню, вкладки, формы, кнопки, слайдеры, скроллбары, статус-бар).
Саму карточку (превью/редактор) и палитровые кнопки не трогаем: это
продукт, а не UI. Исключение — CANVAS_*: фон холста за карточкой,
а не цвет карты. Инлайн-стили холстов имеют приоритет над QSS.
"""
LIGHT_QSS = ""

DARK_QSS = """
QWidget { background:#212428; color:#E6E8EB; }
QMenuBar { background:#1B1D21; }
QMenuBar::item { background:transparent; padding:4px 10px; }
QMenuBar::item:selected { background:#3C424A; }
QMenu { background:#2A2E34; border:1px solid #3C4148; }
QMenu::item { padding:4px 28px 4px 12px; }
QMenu::item:selected { background:#3D5A80; }
QMenu::separator { height:1px; background:#3C4148; margin:4px 8px; }
QTabWidget::pane { border:1px solid #3C4148; }
QTabBar::tab { background:#1B1D21; border:1px solid #3C4148; padding:6px 16px; }
QTabBar::tab:selected { background:#212428; }
QTabBar::tab:!selected { color:#9AA0A8; }
QGroupBox { border:1px solid #3C4148; border-radius:4px; margin-top:12px;
            padding-top:8px; }
QGroupBox::title { subcontrol-origin:margin; left:10px; padding:0 4px; }
QPushButton { background:#2A2E34; border:1px solid #3C4148; border-radius:3px;
              padding:4px 12px; }
QPushButton:hover { background:#3C424A; }
QPushButton:pressed { background:#33383F; }
QPushButton:checked { background:#3D5A80; border-color:#4A6FA5; }
QPushButton:disabled { color:#6B7178; background:#24272C; border-color:#33373D; }
QLineEdit, QPlainTextEdit, QTextEdit, QSpinBox, QDoubleSpinBox {
    background:#1B1D21; border:1px solid #3C4148; border-radius:3px;
    padding:2px 4px; selection-background-color:#3D5A80; }
QComboBox { background:#2A2E34; border:1px solid #3C4148; border-radius:3px;
            padding:2px 8px; }
QComboBox:hover { background:#3C424A; }
QComboBox::drop-down { border:0; width:18px; }
QComboBox QAbstractItemView { background:#2A2E34; border:1px solid #3C4148;
    selection-background-color:#3D5A80; }
QSlider::groove:horizontal { height:4px; background:#3C4148; border-radius:2px; }
QSlider::sub-page:horizontal { background:#3D5A80; border-radius:2px; }
QSlider::handle:horizontal { background:#E6E8EB; width:12px; height:12px;
                             margin:-5px 0; border-radius:6px; }
QScrollBar:horizontal, QScrollBar:vertical { background:transparent; border:0; }
QScrollBar::handle:horizontal { background:#3C4148; min-width:24px; border-radius:6px; }
QScrollBar::handle:vertical { background:#3C4148; min-height:24px; border-radius:6px; }
QScrollBar::add-line, QScrollBar::sub-line { width:0; height:0; }
QScrollBar::add-page, QScrollBar::sub-page { background:transparent; }
QStatusBar { background:#1B1D21; }
QToolTip { background:#2A2E34; color:#E6E8EB; border:1px solid #3C4148; }
QCheckBox { spacing:6px; }
QCheckBox::indicator { width:14px; height:14px; border:1px solid #3C4148;
                       border-radius:3px; background:#1B1D21; }
QCheckBox::indicator:checked { background:#3D5A80; border-color:#4A6FA5; }
"""

# Холсты превью и редактора раскладки (инлайн-стили, приоритет над QSS).
CANVAS_LIGHT = "background:#e9e6e1; border:1px solid #ccc;"
CANVAS_DARK = "background:#2A2D31; border:1px solid #3C4148;"


def toggle_icon(dark):
    """Иконка переключателя темы (20×20, рисованная QPainter):
    луна — при светлой (переключаешь на тёмную), солнце — при тёмной.
    Не глиф, а рисунок: символы ☾/☀ зависят от шрифтов ОС и в некоторых
    средах (offscreen, упрощённые фонт-сеты) рендерятся пустым квадратом."""
    import math
    from PyQt6.QtCore import QPointF, QRectF, Qt
    from PyQt6.QtGui import (QColor, QIcon, QPainter, QPen, QPixmap)
    s, dpr = 20, 2
    pm = QPixmap(s * dpr, s * dpr)
    pm.setDevicePixelRatio(dpr)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    col = QColor("#E6E8EB") if dark else QColor("#3C4148")
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(col)
    if not dark:
        # Луна: круг минус сдвинутый круг
        p.drawEllipse(QRectF(3.5, 3.5, 13, 13))
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Clear)
        p.drawEllipse(QRectF(8.0, 3.0, 13, 13))
    else:
        # Солнце: диск + 8 лучей
        p.drawEllipse(QRectF(6.8, 6.8, 6.4, 6.4))
        pen = QPen(col, 1.6)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(pen)
        for i in range(8):
            a = i * math.pi / 4
            ca, sa = math.cos(a), math.sin(a)
            p.drawLine(QPointF(10 + 5.3 * ca, 10 + 5.3 * sa),
                       QPointF(10 + 7.3 * ca, 10 + 7.3 * sa))
    p.end()
    return QIcon(pm)
