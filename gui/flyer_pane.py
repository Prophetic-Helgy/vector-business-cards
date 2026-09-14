# -*- coding: utf-8 -*-
"""Форма флаера: размер, палитра (6 слотов), контент лицевой/оборота, фото фонов.

По образцу ContentPane: flyer() собирает Flyer из виджетов, apply_flyer() — наоборот;
любое изменение шлёт changed() (перерисовка превью). Раскладки перетаскиванием нет —
флаер верстается автоматически (templates/flyer.py), поэтому undo/redo раскладки
возвращают False (текстовые поля — штатный undo Qt).

Фото сторон — JPEG data URI (cv2-даунскейл <= 2500 px: PDF и JSON не раздуваются);
чтение через буфер — кириллические пути не ломают декод.
Логотип — общий механизм трассировки с вкладки «Исходник» (set_logo)."""
import base64

import cv2
import numpy as np

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QFormLayout,
                             QGridLayout, QGroupBox, QLineEdit, QPlainTextEdit,
                             QPushButton, QDoubleSpinBox, QScrollArea, QLabel,
                             QColorDialog, QFileDialog, QMessageBox)

import i18n
from core import flyer_model as fm

PALETTE_LABELS = [("bg", "pal.bg"), ("ink", "pal.ink"), ("accent", "pal.accent"),
                  ("sale", "pal.sale"), ("gold", "pal.gold"), ("qr", "pal.qr")]

PHOTO_MAX = 2500     # px по большей стороне: запас под 300 dpi поля A6 с вылетом


def _dspin(val, lo, hi, step=0.5):
    s = QDoubleSpinBox()
    s.setRange(lo, hi)
    s.setSingleStep(step)
    s.setDecimals(2)
    s.setValue(val)
    return s


class FlyerPane(QWidget):
    changed = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._logo = ("", 0, 0)
        self._colors = {k: getattr(fm.FlyerPalette(), k) for k, _ in PALETTE_LABELS}
        self._photo = {"front": "", "back": ""}
        self._photo_btn, self._photo_lbl = {}, {}

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        form = QWidget()
        lay = QVBoxLayout(form)
        lay.setContentsMargins(8, 8, 8, 8)
        lay.setSpacing(10)

        # --- Размер ---
        self.g_spec = QGroupBox(i18n.tr("g.size"))
        gl = QGridLayout(self.g_spec)
        self.e_trim_w = _dspin(105, 30, 300); self.e_trim_w.setSuffix(i18n.tr("u.mm"))
        self.e_trim_h = _dspin(148, 20, 400); self.e_trim_h.setSuffix(i18n.tr("u.mm"))
        self.e_bleed = _dspin(4, 0, 10); self.e_bleed.setSuffix(i18n.tr("u.mm"))
        self.l_sz_w = QLabel(i18n.tr("sz.width")); gl.addWidget(self.l_sz_w, 0, 0)
        gl.addWidget(self.e_trim_w, 0, 1)
        self.l_sz_h = QLabel(i18n.tr("sz.height")); gl.addWidget(self.l_sz_h, 1, 0)
        gl.addWidget(self.e_trim_h, 1, 1)
        self.l_sz_bleed = QLabel(i18n.tr("sz.bleed")); gl.addWidget(self.l_sz_bleed, 2, 0)
        gl.addWidget(self.e_bleed, 2, 1)
        lay.addWidget(self.g_spec)

        # --- Палитра ---
        self.g_pal = QGroupBox(i18n.tr("g.colors"))
        pl = QHBoxLayout(self.g_pal)
        self._cbtn, self._pal_tip = {}, {}
        for key, lkey in PALETTE_LABELS:
            b = QPushButton()
            b.setFixedHeight(30)
            b.clicked.connect(lambda _, k=key: self._pick_color(k))
            self._cbtn[key] = b
            self._style_cbtn(key)
            tip = QLabel(i18n.tr(lkey))
            tip.setAlignment(Qt.AlignmentFlag.AlignBottom | Qt.AlignmentFlag.AlignHCenter)
            self._pal_tip[key] = tip
            pl.addWidget(tip)
            pl.addWidget(b, 1)
        lay.addWidget(self.g_pal)

        # --- Лицевая ---
        self.g_f = QGroupBox(i18n.tr("g.front"))
        self._fl = QFormLayout(self.g_f)
        self.e_hero = QPlainTextEdit(); self.e_hero.setFixedHeight(56)
        self.e_sub = QPlainTextEdit(); self.e_sub.setFixedHeight(56)
        self.e_sale1 = QLineEdit()
        self.e_sale2 = QLineEdit()
        self.e_addr1 = QLineEdit()
        self.e_addr2 = QLineEdit()
        self.e_lead = QLineEdit()
        self.e_bullets = QPlainTextEdit(); self.e_bullets.setFixedHeight(96)
        self._fl_lbls = []
        for fkey, field in (("f.hero", self.e_hero), ("f.sub", self.e_sub),
                            ("f.sale1", self.e_sale1), ("f.sale2", self.e_sale2),
                            ("f.addr1", self.e_addr1), ("f.addr2", self.e_addr2),
                            ("f.lead", self.e_lead), ("f.bullets", self.e_bullets)):
            lb = QLabel(i18n.tr(fkey))
            self._fl_lbls.append((fkey, lb))
            self._fl.addRow(lb, field)
        lay.addWidget(self.g_f)
        self._photo_row("front")

        # --- Оборот ---
        self.g_b = QGroupBox(i18n.tr("g.back"))
        self._bl = QFormLayout(self.g_b)
        self.e_brand = QLineEdit()
        self.e_phead = QLineEdit()
        self.e_psub = QLineEdit()
        self.e_prows = QPlainTextEdit(); self.e_prows.setFixedHeight(96)
        self.e_prows.setPlaceholderText(i18n.tr("f.prows_ph"))
        self.e_phone = QLineEdit()
        self.e_qrig = QLineEdit()
        self.e_qrtg = QLineEdit()
        self.e_note = QLineEdit()
        self._bl_lbls = []
        for fkey, field in (("f.brand", self.e_brand), ("f.phead", self.e_phead),
                            ("f.psub", self.e_psub), ("f.prows", self.e_prows),
                            ("f.phone", self.e_phone), ("f.qr_ig", self.e_qrig),
                            ("f.qr_tg", self.e_qrtg), ("f.note", self.e_note)):
            lb = QLabel(i18n.tr(fkey))
            self._bl_lbls.append((fkey, lb))
            self._bl.addRow(lb, field)
        lay.addWidget(self.g_b)
        self._photo_row("back")

        lay.addStretch(1)
        scroll.setWidget(form)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(scroll)

        self._fields = (self.e_trim_w, self.e_trim_h, self.e_bleed,
                        self.e_hero, self.e_sub, self.e_sale1, self.e_sale2,
                        self.e_addr1, self.e_addr2, self.e_lead, self.e_bullets,
                        self.e_brand, self.e_phead, self.e_psub, self.e_prows,
                        self.e_phone, self.e_qrig, self.e_qrtg, self.e_note)
        for w in self._fields:
            w.textChanged.connect(self.changed.emit)

    def _photo_row(self, side):
        """Ряд фото-фона стороны: кнопка выбора, сброс, статус (КБ)."""
        row = QHBoxLayout()
        b = QPushButton(i18n.tr("f.photo_front" if side == "front" else "f.photo_back"))
        b.clicked.connect(lambda _, s=side: self._pick_photo(s))
        c = QPushButton(i18n.tr("f.photo_clear"))
        c.clicked.connect(lambda _, s=side: self._clear_photo(s))
        st = QLabel(i18n.tr("f.photo_none"))
        row.addWidget(b)
        row.addWidget(c)
        row.addWidget(st, 1)
        self._photo_btn[side] = b
        self._photo_lbl[side] = st
        # ряд — под группой соответствующей стороны
        w = QWidget()
        w.setLayout(row)
        host = self.g_f if side == "front" else self.g_b
        host.layout().addRow("", w)

    # --- i18n ---
    def retranslate(self):
        self.g_spec.setTitle(i18n.tr("g.size"))
        self.l_sz_w.setText(i18n.tr("sz.width"))
        self.l_sz_h.setText(i18n.tr("sz.height"))
        self.l_sz_bleed.setText(i18n.tr("sz.bleed"))
        for w in (self.e_trim_w, self.e_trim_h, self.e_bleed):
            w.setSuffix(i18n.tr("u.mm"))
        self.g_pal.setTitle(i18n.tr("g.colors"))
        for key, lkey in PALETTE_LABELS:
            self._pal_tip[key].setText(i18n.tr(lkey))
        self.g_f.setTitle(i18n.tr("g.front"))
        for fkey, lb in self._fl_lbls:
            lb.setText(i18n.tr(fkey))
        self.g_b.setTitle(i18n.tr("g.back"))
        for fkey, lb in self._bl_lbls:
            lb.setText(i18n.tr(fkey))
        self.e_prows.setPlaceholderText(i18n.tr("f.prows_ph"))
        for side in ("front", "back"):
            self._photo_btn[side].setText(
                i18n.tr("f.photo_front" if side == "front" else "f.photo_back"))
            self._sync_photo_lbl(side)

    # --- цвета ---
    def _pick_color(self, key):
        c = QColorDialog.getColor(QColor(self._colors[key]), self,
                                  i18n.tr("dlg.color", key=key))
        if c.isValid():
            self._colors[key] = c.name()
            self._style_cbtn(key)
            self.changed.emit()

    def set_color(self, key, hexv):
        """Записать цвет в слот (из пипетки на вкладке «Исходник»)."""
        if key in self._colors and hexv:
            self._colors[key] = hexv
            self._style_cbtn(key)
            self.changed.emit()

    def _style_cbtn(self, key):
        b = self._cbtn[key]
        hexv = self._colors[key]
        b.setStyleSheet(f"background:{hexv}; border:1px solid #999; color:#000;")
        b.setText(hexv)
        b.setToolTip(hexv)

    # --- фото фонов ---
    def _pick_photo(self, side):
        path, _ = QFileDialog.getOpenFileName(self, i18n.tr(
            "f.photo_front" if side == "front" else "f.photo_back"), "",
            i18n.tr("img.filter"))
        if not path:
            return
        try:
            raw = np.frombuffer(open(path, "rb").read(), np.uint8)
            im = cv2.imdecode(raw, cv2.IMREAD_COLOR)
        except Exception:
            im = None
        if im is None:
            QMessageBox.warning(self, i18n.tr("dlg.error"),
                                i18n.tr("img.open_fail", path=path))
            return
        h, w = im.shape[:2]
        if max(h, w) > PHOTO_MAX:                    # не раздуваем JSON/PDF
            s = PHOTO_MAX / max(h, w)
            im = cv2.resize(im, (int(w * s), int(h * s)),
                            interpolation=cv2.INTER_AREA)
        ok, buf = cv2.imencode(".jpg", im, [int(cv2.IMWRITE_JPEG_QUALITY), 88])
        if not ok:
            QMessageBox.warning(self, i18n.tr("dlg.error"),
                                i18n.tr("img.open_fail", path=path))
            return
        self._photo[side] = "data:image/jpeg;base64," + \
            base64.b64encode(buf.tobytes()).decode("ascii")
        self._sync_photo_lbl(side)
        self.changed.emit()

    def _clear_photo(self, side):
        if self._photo[side]:
            self._photo[side] = ""
            self._sync_photo_lbl(side)
            self.changed.emit()

    def _sync_photo_lbl(self, side):
        uri = self._photo[side]
        kb = len(uri.split(",", 1)[-1]) * 3 // 4 // 1024 if uri else 0
        self._photo_lbl[side].setText(
            i18n.tr("f.photo_set", kb=kb) if uri else i18n.tr("f.photo_none"))

    # --- логотип (из вкладки «Исходник») ---
    def set_logo(self, d, w, h):
        self._logo = (d, w, h)
        self.changed.emit()

    @property
    def logo(self):
        return self._logo

    # --- undo/redo раскладки: у флаера её нет (автораскладка) ---
    def has_undo(self):
        return False

    def has_redo(self):
        return False

    def undo(self):
        return False

    def redo(self):
        return False

    # --- сборка / загрузка модели ---
    def _lines(self, w):
        return [ln.strip() for ln in w.toPlainText().splitlines() if ln.strip()]

    def flyer(self):
        spec = fm.FlyerSpec(trim_w=float(self.e_trim_w.value()),
                            trim_h=float(self.e_trim_h.value()),
                            bleed=float(self.e_bleed.value()))
        pal = fm.FlyerPalette(**self._colors)
        d, w, h = self._logo
        front = fm.FlyerFront(
            hero="\n".join(self._lines(self.e_hero)),
            sub=self._lines(self.e_sub),
            sale1=self.e_sale1.text(), sale2=self.e_sale2.text(),
            addr1=self.e_addr1.text(), addr2=self.e_addr2.text(),
            lead=self.e_lead.text(), bullets=self._lines(self.e_bullets),
            photo=self._photo["front"])
        back = fm.FlyerBack(logo_d=d, logo_w=w, logo_h=h,
                            brand=self.e_brand.text(),
                            price_header=self.e_phead.text(),
                            price_sub=self.e_psub.text(),
                            price_rows=self._lines(self.e_prows),
                            phone=self.e_phone.text(),
                            qr_ig=self.e_qrig.text(), qr_tg=self.e_qrtg.text(),
                            note=self.e_note.text(),
                            photo=self._photo["back"])
        return fm.Flyer(spec=spec, palette=pal, front=front, back=back)

    def apply_flyer(self, flyer):
        for w in self._fields:
            w.blockSignals(True)
        self.e_trim_w.setValue(flyer.spec.trim_w)
        self.e_trim_h.setValue(flyer.spec.trim_h)
        self.e_bleed.setValue(flyer.spec.bleed)
        self._colors = {k: getattr(flyer.palette, k) for k, _ in PALETTE_LABELS}
        for k, _ in PALETTE_LABELS:
            self._style_cbtn(k)
        self._logo = (flyer.back.logo_d, flyer.back.logo_w, flyer.back.logo_h)
        self._photo = {"front": flyer.front.photo, "back": flyer.back.photo}
        for side in ("front", "back"):
            self._sync_photo_lbl(side)
        self.e_hero.setPlainText(flyer.front.hero)
        self.e_sub.setPlainText("\n".join(flyer.front.sub))
        self.e_sale1.setText(flyer.front.sale1)
        self.e_sale2.setText(flyer.front.sale2)
        self.e_addr1.setText(flyer.front.addr1)
        self.e_addr2.setText(flyer.front.addr2)
        self.e_lead.setText(flyer.front.lead)
        self.e_bullets.setPlainText("\n".join(flyer.front.bullets))
        self.e_brand.setText(flyer.back.brand)
        self.e_phead.setText(flyer.back.price_header)
        self.e_psub.setText(flyer.back.price_sub)
        self.e_prows.setPlainText("\n".join(flyer.back.price_rows))
        self.e_phone.setText(flyer.back.phone)
        self.e_qrig.setText(flyer.back.qr_ig)
        self.e_qrtg.setText(flyer.back.qr_tg)
        self.e_note.setText(flyer.back.note)
        for w in self._fields:
            w.blockSignals(False)
        self.changed.emit()
