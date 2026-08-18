# -*- coding: utf-8 -*-
"""Редактор раскладки: мышь тянет любой блок (текст/логотип/QR/услуги/телефон)
с подтягиванием к центрам поля и к левой кромке соседних блоков.

Снап НЕ абсолютный: порог 4 px по каждой оси независимо, за порогом блок
свободный — можно поставить куда угодно. Активные линии снапа — полупрозрачный
пунктир на всю ширину/высоту карточки. Контент во время драга — реальный
SVG-фрагмент блока (classic._svg_of), т.е. тот же, что уйдёт в печать.

По release коммитится сдвиг от авто-макета в мм (шаг 0.01); если блок дотащен
на место (|dx|, |dy| < 0.005) — запись смещения удаляется.
"""
from PyQt6.QtCore import QByteArray, QPointF, QRectF, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QPainter, QPen
from PyQt6.QtSvg import QSvgRenderer
from PyQt6.QtWidgets import QWidget

from templates import classic

# X: линии блока {лево, центр, право} ↔ центр поля + левые кромки соседей
# Y: линии блока {верх, центр, низ} ↔ горизонтальный центр поля
SNAP_THR = 4.0  # px


def apply_snaps(rect, field, others, thr=SNAP_THR):
    """Чистая функция снапа (px-координаты). rect/field/others — QRectF.
    Возвращает (new_rect, lines); lines — [("v", x)] / [("h", y)] для пунктира."""
    new = QRectF(rect)
    lines = []
    best = None
    for line in (new.left(), new.center().x(), new.right()):
        for tgt in [field.center().x()] + [o.left() for o in others]:
            d = tgt - line
            if abs(d) <= thr and (best is None or abs(d) < abs(best[2])):
                best = ("v", tgt, d)
    if best is not None:
        new.translate(best[2], 0)
        lines.append((best[0], best[1]))
    best = None
    for line in (new.top(), new.center().y(), new.bottom()):
        d = field.center().y() - line
        if abs(d) <= thr and (best is None or abs(d) < abs(best[2])):
            best = ("h", field.center().y(), d)
    if best is not None:
        new.translate(0, best[2])
        lines.append((best[0], best[1]))
    return new, lines


def _clamp(r, bound):
    """Блок не выходит за поле."""
    x = min(max(r.left(), bound.left()),
            bound.right() - r.width() if r.width() < bound.width() else bound.left())
    y = min(max(r.top(), bound.top()),
            bound.bottom() - r.height() if r.height() < bound.height() else bound.top())
    return QRectF(x, y, r.width(), r.height())


_SNAP_PEN = QPen(QColor(232, 89, 12, 140), 1, Qt.PenStyle.DashLine)
_IDLE_PEN = QPen(QColor(185, 138, 110, 110), 1, Qt.PenStyle.DashLine)
_DRAG_PEN = QPen(QColor(232, 89, 12, 200), 1.2)


class LayoutEditor(QWidget):
    """Холст редактора: SVG-карточка фоном + блоки. Мышь: драг с снапом."""
    offset_committed = pyqtSignal(str, str, object)  # side, block_id, [dx, dy] | None

    def __init__(self, pane):
        super().__init__()
        self.pane = pane
        self.setStyleSheet("background:#e9e6e1; border:1px solid #ccc;")
        self.setMinimumHeight(300)
        self._drag = None  # {"bid", "press": QPointF, "orig": QRectF, "cand": QRectF, "lines": [...]}

    # --- маппинг мм <-> px: aspect-fit, то же поле 6 px, что у превью ---
    def _fit(self):
        """Возвращает (QRectF карточки в px, px на канонический мм)."""
        card = self.pane._card
        geo = QRectF(6, 6, max(1, self.width() - 12), max(1, self.height() - 12))
        if card is None:
            return QRectF(geo), 0.0
        ar = card.spec.field_w / card.spec.field_h
        w, h = geo.width(), geo.height()
        if w / h > ar:
            w2, h2 = h * ar, h
        else:
            w2, h2 = w, w / ar
        s = w2 / classic.CW
        if s > classic.PREVIEW_PXMM_CAP:  # Qt SVG роняет глифы (см. classic)
            s = classic.PREVIEW_PXMM_CAP
            w2, h2 = s * classic.CW, s * classic.CH
        return QRectF(geo.x() + (w - w2) / 2, geo.y() + (h - h2) / 2, w2, h2), s

    def _rects_px(self):
        """block_id -> QRectF в px (текущие позиции, с сохранёнными смещениями)."""
        card = self.pane._card
        if card is None:
            return {}
        fit, s = self._fit()
        out = {}
        for bid, b in classic.block_rects(card, self.pane.current_side()).items():
            x, y, w, h = b["rect"]
            out[bid] = QRectF(fit.x() + x * s, fit.y() + y * s, w * s, h * s)
        return out

    # --- отрисовка ---
    def paintEvent(self, e):
        super().paintEvent(e)
        card = self.pane._card
        if card is None:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.TextAntialiasing)
        fit, s = self._fit()
        r = self.pane._renderers.get(self.pane.current_side())
        if r is not None and r.isValid():
            r.render(p, fit)
        side = self.pane.current_side()
        if self._drag is None:
            # покой: пунктирные контуры всех блоков
            p.setPen(_IDLE_PEN)
            for rr in self._rects_px().values():
                p.drawRect(rr)
        else:
            bid = self._drag["bid"]
            geom = classic._front_geom(card) if side == "front" else classic._back_geom(card)
            b = geom[bid]
            ax, ay, w_mm, h_mm = b["rect"]
            cand = self._drag["cand"]
            # 1) стираем старое место цветом фона карточки. Рамка +2 px:
            # QSvgRenderer расплёскивает AA-гало контента (QR-модули, глифы)
            # на ~1px ЗА rect блока — точная заливка оставляла «остаточную
            # рамку» на старом месте. Clip к fit: не зальём фон панели
            # (#e9e6e1) цветом карточки, если блок прижат к кромке.
            p.save()
            p.setClipRect(fit)
            p.fillRect(self._drag["orig"].adjusted(-2, -2, 2, 2),
                       QColor(card.palette.bg))
            p.restore()
            # 2) контент в позиции кандидата — настоящий SVG-фрагмент блока
            dx_mm = (cand.x() - fit.x()) / s - ax
            dy_mm = (cand.y() - fit.y()) / s - ay
            frag = classic._svg_of(card, b["desc"], dx_mm, dy_mm)
            # viewBox в канонических мм: позиция кандидата (авто + текущий сдвиг)
            mini = (f'<svg xmlns="http://www.w3.org/2000/svg" '
                    f'viewBox="{ax + dx_mm:.3f} {ay + dy_mm:.3f} {w_mm:.3f} {h_mm:.3f}">'
                    f'{frag}</svg>')
            QSvgRenderer(QByteArray(mini.encode("utf-8"))).render(p, cand)
            # 3) рамка кандидата
            p.setPen(_DRAG_PEN)
            p.drawRect(cand)
            # 4) линии снапа — пунктир на всю карточку
            p.setPen(_SNAP_PEN)
            for kind, coord in self._drag["lines"]:
                if kind == "v":
                    p.drawLine(QPointF(coord, fit.top()), QPointF(coord, fit.bottom()))
                else:
                    p.drawLine(QPointF(fit.left(), coord), QPointF(fit.right(), coord))
        p.end()

    # --- мышь ---
    def _hit(self, pos):
        for bid, rr in self._rects_px().items():
            if rr.contains(pos):
                return bid
        return None

    def mousePressEvent(self, e):
        if e.button() != Qt.MouseButton.LeftButton:
            return
        pos = e.position()
        bid = self._hit(pos)
        if bid is not None:
            self._drag = {"bid": bid, "press": pos, "orig": QRectF(self._rects_px()[bid]),
                          "cand": QRectF(self._rects_px()[bid]), "lines": []}
            self.setCursor(Qt.CursorShape.SizeAllCursor)
            self.update()

    def mouseMoveEvent(self, e):
        pos = e.position()
        if self._drag is None:
            self.setCursor(Qt.CursorShape.SizeAllCursor if self._hit(pos)
                           else Qt.CursorShape.ArrowCursor)
            return
        cand = QRectF(self._drag["orig"])
        cand.translate(pos - self._drag["press"])
        fit, _ = self._fit()
        cand = _clamp(cand, fit)
        others = [rr for b2, rr in self._rects_px().items() if b2 != self._drag["bid"]]
        cand, lines = apply_snaps(cand, fit, others)
        self._drag["cand"] = _clamp(cand, fit)
        self._drag["lines"] = lines
        self.update()

    def mouseReleaseEvent(self, e):
        if self._drag is None or e.button() != Qt.MouseButton.LeftButton:
            return
        bid = self._drag["bid"]
        cand = self._drag["cand"]
        self._drag = None
        self.setCursor(Qt.CursorShape.ArrowCursor)
        self.update()
        card = self.pane._card
        if card is None:
            return
        side = self.pane.current_side()
        geom = classic._front_geom(card) if side == "front" else classic._back_geom(card)
        ax, ay = geom[bid]["rect"][:2]
        fit, s = self._fit()
        dx = round((cand.x() - fit.x()) / s - ax, 2)
        dy = round((cand.y() - fit.y()) / s - ay, 2)
        if abs(dx) < 0.005 and abs(dy) < 0.005:
            self.offset_committed.emit(side, bid, None)  # дотащили на место — сброс
        else:
            self.offset_committed.emit(side, bid, [dx, dy])

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.update()
