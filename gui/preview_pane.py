# -*- coding: utf-8 -*-
"""Живое превью: SVG (QSvgRenderer, фолбэк-шрифты) или PNG из реального PDF.
Рендерер кэшируется на сторону и пересоздаётся только при смене данных.
PNG из PDF показывается только для той стороны, для которой был сделан рендер,
и сбрасывается при любой смене контента (иначе превью «застревает» на старом).

Режимы холста (QStackedWidget): векторный _Canvas <-> LayoutEditor
(редактор раскладки, кнопка «Раскладка»). «Вектор» сбрасывает PNG-рендер."""
from PyQt6.QtCore import QByteArray, QRectF, Qt, pyqtSignal
from PyQt6.QtGui import QPainter, QPixmap
from PyQt6.QtSvg import QSvgRenderer
from PyQt6.QtWidgets import (QHBoxLayout, QPushButton, QButtonGroup,
                             QStackedWidget, QVBoxLayout, QWidget)

import i18n
from gui import theme
from gui.layout_editor import LayoutEditor
from templates import classic


class _Canvas(QWidget):
    """Холст превью. Рисует в СОБСТВЕННОМ paintEvent: рисовать дочерний виджет
    из paintEvent родителя ненадёжно — собственный фон виджита перекрывает картинку."""

    def __init__(self, pane):
        super().__init__()
        self.pane = pane
        self.setStyleSheet(theme.CANVAS_LIGHT)
        self.setMinimumHeight(300)

    def paintEvent(self, e):
        super().paintEvent(e)
        pane = self.pane
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.TextAntialiasing)
        geo = QRectF(6, 6, max(1, self.width() - 12), max(1, self.height() - 12))
        if pane._png is not None and pane._png_side == pane._side:
            pm = pane._png.scaled(geo.toRect().size(),
                                  Qt.AspectRatioMode.KeepAspectRatio,
                                  Qt.TransformationMode.SmoothTransformation)
            p.drawPixmap(int(geo.center().x() - pm.width() / 2),
                         int(geo.center().y() - pm.height() / 2), pm)
        else:
            r = pane._renderers.get(pane._side)
            if r is not None and r.isValid():
                # aspect-fit: render(p, rect) тянет SVG на весь rect БЕЗ
                # сохранения пропорций — карта искажалась (вертикальное
                # растяжение), а Qt при неунитарном преобразовании ещё и
                # роняет глифы в тексте. Вписываем с сохранением аспекта.
                ds = r.defaultSize()
                if ds.width() > 0 and ds.height() > 0:
                    s = min(geo.width() / ds.width(), geo.height() / ds.height())
                    # Qt SVG роняет глифы при большом масштабе (см. PREVIEW_PXMM_CAP):
                    # за пределами — поля фона холста, а не пустой текст.
                    s = min(s, classic.PREVIEW_PXMM_CAP * classic.CW / ds.width())
                    fw, fh = ds.width() * s, ds.height() * s
                    r.render(p, QRectF(geo.center().x() - fw / 2,
                                       geo.center().y() - fh / 2, fw, fh))
                else:
                    r.render(p, geo)
        p.end()


class PreviewPane(QWidget):
    pdf_preview_requested = pyqtSignal()
    layout_reset_requested = pyqtSignal()   # «Сбросить» — ручное расположение текущей стороны
    offset_committed = pyqtSignal(str, str, object)  # side, block_id, [dx, dy] | None

    def __init__(self, parent=None):
        super().__init__(parent)
        self._renderers = {"front": None, "back": None}
        self._side = "front"
        self._png = None
        self._png_side = None
        self._card = None  # текущая Card — для редактора раскладки

        bar = QHBoxLayout()
        self._grp = QButtonGroup(self)
        self._bf = QPushButton(i18n.tr("pv.front"))
        self._bb = QPushButton(i18n.tr("pv.back"))
        self._blayout = QPushButton(i18n.tr("pv.layout"))
        self._blayout.setCheckable(True)
        self._breset = QPushButton(i18n.tr("pv.reset"))
        self._breset.setEnabled(False)
        self._bvec = QPushButton(i18n.tr("pv.vector"))
        self._bvec.setEnabled(False)
        self._bpdf = QPushButton(i18n.tr("pv.pdf"))
        for b in (self._bf, self._bb):
            b.setCheckable(True)
        for i, b in enumerate((self._bf, self._bb)):
            self._grp.addButton(b, i)
        self._bf.clicked.connect(lambda: self.show_side("front"))
        self._bb.clicked.connect(lambda: self.show_side("back"))
        self._blayout.toggled.connect(self._on_layout_toggled)
        self._breset.clicked.connect(self.layout_reset_requested.emit)
        self._bvec.clicked.connect(self._clear_png)
        self._bpdf.clicked.connect(self.pdf_preview_requested.emit)
        self._bf.setChecked(True)
        bar.addWidget(self._bf)
        bar.addWidget(self._bb)
        bar.addStretch(1)
        bar.addWidget(self._blayout)
        bar.addWidget(self._breset)
        bar.addWidget(self._bvec)
        bar.addWidget(self._bpdf)

        self._canvas = _Canvas(self)
        self._editor = LayoutEditor(self)
        self._editor.offset_committed.connect(self.offset_committed)
        self._stack = QStackedWidget()
        self._stack.addWidget(self._canvas)
        self._stack.addWidget(self._editor)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addLayout(bar)
        lay.addWidget(self._stack, 1)

    def set_layout_enabled(self, on):
        """Флаер верстается автоматически — редактор раскладки скрывается
        (и снимается, если был открыт: холст должен вернуться на холст)."""
        if not on and self._blayout.isChecked():
            self._blayout.setChecked(False)
        self._blayout.setVisible(on)
        self._breset.setVisible(on)

    def set_theme(self, dark):
        """Холсты (превью + редактор) в светлом/тёмном фоне; сама карта — нет."""
        st = theme.CANVAS_DARK if dark else theme.CANVAS_LIGHT
        self._canvas.setStyleSheet(st)
        self._editor.setStyleSheet(st)
        self._canvas.update()
        self._editor.update()

    # --- i18n ---
    def retranslate(self):
        self._bf.setText(i18n.tr("pv.front"))
        self._bb.setText(i18n.tr("pv.back"))
        self._blayout.setText(i18n.tr("pv.layout"))
        self._breset.setText(i18n.tr("pv.reset"))
        self._bvec.setText(i18n.tr("pv.vector"))
        self._bpdf.setText(i18n.tr("pv.pdf"))

    # --- API ---
    def current_side(self):
        return self._side

    def set_card(self, card):
        """Текущая модель — редактору и для состояния «Сбросить»."""
        self._card = card
        self._sync_reset_btn()
        self._canvas.update()
        self._editor.update()

    def device_canvas_width(self):
        """Ширина холста в устройственных пикселях (для DPI рендера «как в PDF»)."""
        return int(self._canvas.width() * self._canvas.devicePixelRatioF())

    def set_svg(self, side, svg):
        self._renderers[side] = QSvgRenderer(QByteArray(svg.encode("utf-8")))
        self._png = None  # контент изменился — показываем живое SVG
        self._sync_vec_btn()
        if side == self._side:
            self._canvas.update()

    def set_both(self, front, back):
        self._renderers = {"front": QSvgRenderer(QByteArray(front.encode("utf-8"))),
                           "back": QSvgRenderer(QByteArray(back.encode("utf-8")))}
        self._png = None
        self._sync_vec_btn()
        self._canvas.update()
        self._editor.update()

    def show_side(self, side):
        self._side = side
        self._grp.button(0 if side == "front" else 1).setChecked(True)
        self._sync_reset_btn()
        self._canvas.update()
        self._editor.update()

    def show_png(self, path, side=None):
        pm = QPixmap(path)
        if not pm.isNull():
            self._png = pm
            self._png_side = side if side is not None else self._side
            self._sync_vec_btn()
            if self._blayout.isChecked():  # растр не редактируется
                self._blayout.setChecked(False)
            self._stack.setCurrentIndex(0)
            self._canvas.update()

    # --- состояния ---
    def _clear_png(self):
        self._png = None
        self._png_side = None
        self._sync_vec_btn()
        self._canvas.update()

    def _on_layout_toggled(self, on):
        if on:
            self._clear_png()
        self._stack.setCurrentIndex(1 if on else 0)
        self._canvas.update()
        self._editor.update()

    def _sync_vec_btn(self):
        self._bvec.setEnabled(self._png is not None)

    def _sync_reset_btn(self):
        off = (self._card.layout or {}).get(self._side) if self._card else None
        self._breset.setEnabled(bool(off))
