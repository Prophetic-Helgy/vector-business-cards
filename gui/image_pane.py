# -*- coding: utf-8 -*-
"""Вкладка «Исходник»: загрузка PNG, выделение области логотипа (rect) или
пипетка цвета, трассировка логотипа в вектор (logo_trace); ручной режим
«Рамки карточек» (до 2 рамок) + сигнал «Распознать карточку».
Сигналы: logo_traced(d, w, h), color_picked(hex), recognize_requested()."""
import os

import cv2
import numpy as np
from PyQt6.QtCore import QRectF, Qt, pyqtSignal
from PyQt6.QtGui import QImage, QPainter, QPen, QPixmap, QColor
from PyQt6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
                             QSlider, QGraphicsScene, QGraphicsView,
                             QGraphicsPixmapItem, QGraphicsRectItem, QFileDialog,
                             QMessageBox, QButtonGroup, QComboBox)

import i18n
from core import logo_trace
from gui.content_pane import PALETTE_LABELS


class _ImageView(QGraphicsView):
    def __init__(self, pane):
        super().__init__()
        self.pane = pane
        self._drag = None

    def mousePressEvent(self, e):
        if e.button() != Qt.MouseButton.LeftButton:
            super().mousePressEvent(e)
            return
        sc = self.mapToScene(e.position().toPoint())
        if self.pane.mode in ("rect", "card"):  # card — та же резинка
            self._drag = sc
            self.pane._update_rubber(sc, sc)
        elif self.pane.mode == "pipette":
            self.pane.pick_color(sc.x(), sc.y())

    def mouseMoveEvent(self, e):
        if self._drag is not None:
            self.pane._update_rubber(self._drag, self.mapToScene(e.position().toPoint()))
        else:
            super().mouseMoveEvent(e)

    def mouseReleaseEvent(self, e):
        if self._drag is not None:
            end = self.mapToScene(e.position().toPoint())
            if self.pane.mode == "card":
                self.pane.finish_card_rect(self._drag, end)
            else:
                self.pane.finish_rect(self._drag, end)
            self._drag = None
        else:
            super().mouseReleaseEvent(e)


class ImagePane(QWidget):
    logo_traced = pyqtSignal(str, int, int)
    color_picked = pyqtSignal(str, str)  # hex, key_слота_палитры
    recognize_requested = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._img = None
        self._rect = None
        self._card_rects = []  # [(x0, y0, x1, y1)] — ручной режим «Рамки карточек»
        self._card_items = []  # зелёные QGraphicsRectItem рамок
        self.mode = "rect"

        top = QHBoxLayout()
        self.b_open = QPushButton(i18n.tr("img.open"))  # \n -> две строки
        self.b_open.setMinimumWidth(112)
        self.b_open.clicked.connect(self.open_image)
        self.m_grp = QButtonGroup(self)
        self.b_rect = QPushButton(i18n.tr("img.rect"))
        self.b_rect.setCheckable(True)
        self.b_rect.setChecked(True)
        self.b_pipe = QPushButton(i18n.tr("img.pipette"))
        self.b_pipe.setCheckable(True)
        self.b_card = QPushButton(i18n.tr("img.card_mode"))
        self.b_card.setCheckable(True)
        for i, b in enumerate((self.b_rect, self.b_pipe, self.b_card)):
            self.m_grp.addButton(b, i)
        self.b_rect.toggled.connect(lambda on: self._set_mode("rect" if on else None))
        self.b_pipe.toggled.connect(lambda on: self._set_mode("pipette" if on else None))
        self.b_card.toggled.connect(lambda on: self._set_mode("card" if on else None))
        self.b_trace = QPushButton(i18n.tr("img.trace"))
        self.b_trace.clicked.connect(self.trace)
        self.b_recognize = QPushButton(i18n.tr("img.recognize"))
        self.b_recognize.setMinimumWidth(112)
        self.b_recognize.clicked.connect(self.recognize_requested.emit)
        top.addWidget(self.b_open)
        top.addWidget(self.b_rect)
        top.addWidget(self.b_pipe)
        self.l_slot = QLabel(i18n.tr("img.slot"))
        top.addWidget(self.l_slot)
        self.c_slot = QComboBox()
        for k, _lab in PALETTE_LABELS:
            self.c_slot.addItem(i18n.tr(f"pal.{k}"), k)
        top.addWidget(self.c_slot)
        top.addStretch(1)
        top.addWidget(self.b_trace)
        top.addWidget(self.b_recognize)

        row2 = QHBoxLayout()
        self.l_thresh = QLabel(i18n.tr("img.threshold"))
        row2.addWidget(self.l_thresh)
        self.s_thresh = QSlider(Qt.Orientation.Horizontal)
        self.s_thresh.setRange(0, 255)
        self.s_thresh.setValue(190)
        self.s_thresh_v = QLabel("190")
        self.s_thresh.valueChanged.connect(lambda v: self.s_thresh_v.setText(str(v)))
        row2.addWidget(self.s_thresh, 1)
        row2.addWidget(self.s_thresh_v)
        self.l_smooth = QLabel(i18n.tr("img.smooth"))
        row2.addWidget(self.l_smooth)
        self.s_eps = QSlider(Qt.Orientation.Horizontal)
        self.s_eps.setRange(5, 100)
        self.s_eps.setValue(16)
        self.s_eps_v = QLabel("1.6")
        self.s_eps.valueChanged.connect(lambda v: self.s_eps_v.setText(f"{v/10:.1f}"))
        row2.addWidget(self.s_eps, 1)
        row2.addWidget(self.s_eps_v)

        self._scene = QGraphicsScene(self)
        self._item = QGraphicsPixmapItem()
        self._scene.addItem(self._item)
        self._rubber = QGraphicsRectItem()
        self._rubber.setPen(QPen(QColor("#B98A6E"), 2))
        self._rubber.setBrush(QColor(185, 138, 110, 60))
        self._rubber.hide()
        self._scene.addItem(self._rubber)
        self._view = _ImageView(self)
        self._view.setScene(self._scene)
        self._view.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        self._view.setMinimumHeight(320)

        self._status = QLabel(i18n.tr("img.status_idle"))

        lay = QVBoxLayout(self)
        lay.addLayout(top)
        lay.addLayout(row2)
        lay.addWidget(self._view, 1)
        lay.addWidget(self._status)

    def _set_mode(self, m):
        if m:
            self.mode = m

    # --- i18n ---
    def retranslate(self):
        """Смена языка: подписи кнопок/меток и пункты слота. State (режим,
        текущий слот) — не сбрасывается: меняем только текст."""
        self.b_open.setText(i18n.tr("img.open"))
        self.b_rect.setText(i18n.tr("img.rect"))
        self.b_pipe.setText(i18n.tr("img.pipette"))
        self.b_card.setText(i18n.tr("img.card_mode"))
        self.b_trace.setText(i18n.tr("img.trace"))
        self.b_recognize.setText(i18n.tr("img.recognize"))
        self.l_slot.setText(i18n.tr("img.slot"))
        for i, (k, _lkey) in enumerate(PALETTE_LABELS):
            self.c_slot.setItemText(i, i18n.tr(f"pal.{k}"))
        self.l_thresh.setText(i18n.tr("img.threshold"))
        self.l_smooth.setText(i18n.tr("img.smooth"))
        if self._img is None:  # строку статуса живого вычисления не трогаем
            self._status.setText(i18n.tr("img.status_idle"))

    # --- загрузка ---
    def open_image(self):
        path, _ = QFileDialog.getOpenFileName(self, i18n.tr("tab.source"), "",
                                              i18n.tr("img.filter"))
        if path:
            self._load_image(path)

    def _load_image(self, path):
        # cv2.imread не читает пути с кириллицей на Windows (fopen внутри OpenCV)
        # — «макет из папки Скриншоты» молча ронялся. Читаем байты через
        # np.fromfile (юникод-безопасно) и декодируем в памяти.
        try:
            data = np.fromfile(path, dtype=np.uint8)
            img = cv2.imdecode(data, cv2.IMREAD_UNCHANGED)
        except OSError:
            img = None
        if img is None:
            QMessageBox.warning(self, i18n.tr("dlg.error"),
                                i18n.tr("img.open_fail", path=path))
            return
        if img.dtype != np.uint8:  # 16-битные и прочие источники -> 8 бит
            img = cv2.convertScaleAbs(img)
        if img.ndim == 2:
            self._img = cv2.cvtColor(img, cv2.COLOR_GRAY2BGR)
        else:
            self._img = img
        ch = self._img.shape[2]
        rgb = cv2.cvtColor(self._img, cv2.COLOR_BGRA2RGB if ch == 4 else cv2.COLOR_BGR2RGB)
        h, w = rgb.shape[:2]
        self._rgbref = rgb  # держим буфер, пока жив QImage
        qimg = QImage(rgb.data, w, h, 3 * w, QImage.Format.Format_RGB888)
        self._item.setPixmap(QPixmap.fromImage(qimg))
        self._scene.setSceneRect(0, 0, w, h)
        self._view.fitInView(self._scene.sceneRect(), Qt.AspectRatioMode.KeepAspectRatio)
        self._rect = None
        self._clear_card_rects()
        self._rubber.hide()
        self._status.setText(f"{os.path.basename(path)}  {w}x{h} px")

    def _clear_card_rects(self):
        self._card_rects = []
        for it in self._card_items:
            self._scene.removeItem(it)
        self._card_items = []

    # --- выделение ---
    def _update_rubber(self, a, b):
        self._rubber.setRect(QRectF(a, b).normalized())
        self._rubber.show()

    def finish_rect(self, a, b):
        r = QRectF(a, b).normalized()
        if r.width() < 5 or r.height() < 5:
            self._rubber.hide()
            self._rect = None
            self._status.setText(i18n.tr("img.status_small"))
            return
        x0, y0 = max(0, int(r.left())), max(0, int(r.top()))
        x1, y1 = min(self._img.shape[1], int(r.right())), min(self._img.shape[0], int(r.bottom()))
        self._rect = (x0, y0, x1, y1)
        self._status.setText(i18n.tr("img.status_sel", w=x1 - x0, h=y1 - y0))

    def finish_card_rect(self, a, b):
        """Рамка карточки: до 2 шт (третья начинает заново), мин 40x25 px."""
        r = QRectF(a, b).normalized()
        if r.width() < 40 or r.height() < 25:
            self._rubber.hide()
            return
        x0, y0 = max(0, int(r.left())), max(0, int(r.top()))
        x1, y1 = min(self._img.shape[1], int(r.right())), min(self._img.shape[0], int(r.bottom()))
        if len(self._card_rects) >= 2:
            self._clear_card_rects()
        self._card_rects.append((x0, y0, x1, y1))
        it = QGraphicsRectItem(x0, y0, x1 - x0, y1 - y0)
        it.setPen(QPen(QColor("#2E7D32"), 2))
        self._scene.addItem(it)
        self._card_items.append(it)
        self._rubber.hide()
        self._status.setText(i18n.tr("img.status_card_draw", w=x1 - x0, h=y1 - y0,
                                     n=len(self._card_rects)))

    def card_quads(self):
        """Нарисованные рамки -> [4x2 int32] (tl,tr,br,bl) или None — авто-поиск."""
        if not self._card_rects:
            return None
        return [np.array([[x0, y0], [x1, y0], [x1, y1], [x0, y1]], dtype=np.int32)
                for x0, y0, x1, y1 in self._card_rects]

    def set_status(self, text):
        self._status.setText(text)

    def pick_color(self, x, y):
        if self._img is None:
            return
        xi, yi = int(x), int(y)
        if 0 <= xi < self._img.shape[1] and 0 <= yi < self._img.shape[0]:
            px = self._img[yi, xi]
            hexv = f"#{int(px[2]):02X}{int(px[1]):02X}{int(px[0]):02X}"
            self.color_picked.emit(hexv, self.c_slot.currentData())
            self._status.setText(
                i18n.tr("img.status_color", hex=hexv, slot=self.c_slot.currentText()))

    # --- трассировка ---
    def trace(self):
        if self._img is None or self._rect is None:
            QMessageBox.information(self, i18n.tr("dlg.logo"),
                                    i18n.tr("img.trace_no_sel"))
            return
        eps = self.s_eps.value() / 10
        thresh = int(self.s_thresh.value())
        try:
            res = logo_trace.trace_logo(self._img, self._rect, eps=eps, thresh=thresh)
        except Exception as e:
            QMessageBox.warning(self, i18n.tr("dlg.logo"), str(e))
            return
        self.logo_traced.emit(res["d"], res["w"], res["h"])
        self._status.setText(
            i18n.tr("img.status_traced", w=res["w"], h=res["h"]))
