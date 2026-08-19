# -*- coding: utf-8 -*-
"""Форма содержимого карточки: размер, стиль текста, палитра (5 цветов), лицевая, оборот.
card() собирает Card из виджетов; apply_card() заполняет виджеты из Card.
Любое изменение шлёт сигнал changed() (для перерисовки превью).
Семьи шрифтов — только встроенные (core.fonts.FONT_FAMILIES): приложение офлайн."""
from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QFormLayout, QGridLayout,
                             QGroupBox, QLineEdit, QPlainTextEdit, QPushButton,
                             QDoubleSpinBox, QScrollArea, QLabel, QColorDialog, QComboBox,
                             QCheckBox)

import i18n
from core import card_model as cm
from core import fonts
from templates import classic

# (ключ_слота, ключ_i18n) — общая для вкладки «Исходник» и «Содержимое»
PALETTE_LABELS = [("bg", "pal.bg"), ("accent", "pal.accent"), ("name", "pal.name"),
                  ("ink", "pal.ink"), ("qr", "pal.qr")]

# Строки группы «Стиль текста»: (block_id, ключ_i18n)
STYLE_ROWS = [
    ("name", "srow.name"),
    ("title", "srow.title"),
    ("slogan", "srow.slogan"),
    ("header", "srow.header"),
    ("services_left", "srow.svc_l"),
    ("services_right", "srow.svc_r"),
    ("role", "srow.role"),
    ("bname", "srow.bname"),
    ("phone", "srow.phone"),
    ("email", "srow.email"),
    ("address", "srow.address"),
    ("burl", "srow.burl"),
]


def _dspin(val, lo, hi, step=0.5):
    s = QDoubleSpinBox()
    s.setRange(lo, hi)
    s.setSingleStep(step)
    s.setDecimals(2)
    s.setValue(val)
    return s


class ContentPane(QWidget):
    changed = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._logo = ("", 0, 0)  # logo_d, logo_w, logo_h
        self._colors = {k: getattr(cm.Palette(), k) for k, _ in PALETTE_LABELS}
        self._layout = {}  # {"front": {block_id: [dx, dy] мм}, "back": {...}}
        # undo/redo раскладки: [(side, block_id, before, after)], before/after — [dx,dy] | None
        self._history = []
        self._redo = []

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        form = QWidget()
        lay = QVBoxLayout(form)
        lay.setContentsMargins(8, 8, 8, 8)
        lay.setSpacing(10)

        # --- Размер ---
        self.g_spec = QGroupBox(i18n.tr("g.size"))
        gl = QGridLayout(self.g_spec)
        self.e_trim_w = _dspin(90, 30, 200); self.e_trim_w.setSuffix(i18n.tr("u.mm"))
        self.e_trim_h = _dspin(50, 20, 200); self.e_trim_h.setSuffix(i18n.tr("u.mm"))
        self.e_bleed = _dspin(3, 0, 10); self.e_bleed.setSuffix(i18n.tr("u.mm"))
        self.e_corner = _dspin(3, 0, 10); self.e_corner.setSuffix(i18n.tr("u.mm"))
        self.l_sz_w = QLabel(i18n.tr("sz.width")); gl.addWidget(self.l_sz_w, 0, 0)
        gl.addWidget(self.e_trim_w, 0, 1)
        self.l_sz_h = QLabel(i18n.tr("sz.height")); gl.addWidget(self.l_sz_h, 1, 0)
        gl.addWidget(self.e_trim_h, 1, 1)
        self.l_sz_bleed = QLabel(i18n.tr("sz.bleed")); gl.addWidget(self.l_sz_bleed, 2, 0)
        gl.addWidget(self.e_bleed, 2, 1)
        self.l_sz_radius = QLabel(i18n.tr("sz.radius")); gl.addWidget(self.l_sz_radius, 3, 0)
        gl.addWidget(self.e_corner, 3, 1)
        lay.addWidget(self.g_spec)

        # --- Стиль текста: кегль / семья / B / I по каждому текстовому блоку ---
        self.g_st = QGroupBox(i18n.tr("g.style"))
        stl = QGridLayout(self.g_st)
        stl.setHorizontalSpacing(6)
        self._st_size, self._st_font = {}, {}
        self._st_bold, self._st_italic = {}, {}
        self._st_label = {}
        for i, (bid, skey) in enumerate(STYLE_ROWS):
            size0, fam0, _w0 = classic.STYLE_BLOCKS[bid]
            sp = QDoubleSpinBox()
            sp.setRange(1.0, 12.0); sp.setSingleStep(0.05); sp.setDecimals(2)
            sp.setValue(size0); sp.setFixedWidth(76)
            cb = QComboBox()
            cb.addItems(fonts.FONT_FAMILIES)
            cb.setCurrentText(fam0); cb.setFixedWidth(132)
            bb = QPushButton("B")
            bb.setCheckable(True); bb.setFixedSize(26, 24)
            bb.setStyleSheet("font-weight:bold")
            bi = QPushButton("I")
            bi.setCheckable(True); bi.setFixedSize(26, 24)
            bi.setStyleSheet("font-style:italic")
            self._st_label[bid] = QLabel(i18n.tr(skey))
            stl.addWidget(self._st_label[bid], i, 0)
            stl.addWidget(sp, i, 1)
            stl.addWidget(cb, i, 2)
            stl.addWidget(bb, i, 3)
            stl.addWidget(bi, i, 4)
            self._st_size[bid] = sp
            self._st_font[bid] = cb
            self._st_bold[bid] = bb
            self._st_italic[bid] = bi
        lay.addWidget(self.g_st)
        self._style_fields = tuple(sp for bid, _ in STYLE_ROWS
                                   for sp in (self._st_size[bid], self._st_font[bid],
                                              self._st_bold[bid], self._st_italic[bid]))
        for w in self._style_fields:
            if isinstance(w, QDoubleSpinBox):
                w.valueChanged.connect(self.changed.emit)
            elif isinstance(w, QComboBox):
                w.currentTextChanged.connect(self.changed.emit)
            else:
                w.toggled.connect(self.changed.emit)

        # --- Палитра ---
        self.g_pal = QGroupBox(i18n.tr("g.colors"))
        pal_lay = QHBoxLayout(self.g_pal)
        pl = QHBoxLayout()
        self._cbtn = {}
        self._pal_tip = {}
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
        pal_lay.addLayout(pl, 1)
        # «Фон с картинки»: буфер data URI + 2 галки (front/back); галка вкл,
        # только если распарсер нашли текстурный фон (иначе пусто — disable)
        self._bg_b64 = {"front": "", "back": ""}
        self._bg_chk = {}
        bg_box = QVBoxLayout()
        for side in ("front", "back"):
            c = QCheckBox()
            c.setText(i18n.tr("pal.bg_photo",
                              side=i18n.tr("g.front" if side == "front" else "g.back")))
            c.toggled.connect(self.changed.emit)
            self._bg_chk[side] = c
            bg_box.addWidget(c)
        pal_lay.addLayout(bg_box)
        lay.addWidget(self.g_pal)

        # --- Лицевая ---
        self.g_f = QGroupBox(i18n.tr("g.front"))
        self._fl = QFormLayout(self.g_f)
        self.e_fname = QLineEdit()
        self.e_ftitle = QLineEdit()
        self.e_fslogan = QLineEdit()
        self._fl_lbls = []  # [(i18n_key, QLabel)] — PyQt6: setLabel(row, str) нет
        for fkey, field in (("f.name", self.e_fname), ("f.title", self.e_ftitle),
                            ("f.slogan", self.e_fslogan)):
            lb = QLabel(i18n.tr(fkey))
            self._fl_lbls.append((fkey, lb))
            self._fl.addRow(lb, field)
        lay.addWidget(self.g_f)

        # --- Оборот ---
        self.g_b = QGroupBox(i18n.tr("g.back"))
        self._bl = QFormLayout(self.g_b)
        self.e_bheader = QLineEdit()
        self.e_brole = QLineEdit()
        self.e_bname = QLineEdit()
        self.e_bphone = QLineEdit()
        self.e_bemail = QLineEdit()
        self.e_baddress = QLineEdit()
        self.e_burl = QLineEdit()
        self.e_qrig = QLineEdit()
        self.e_qrtg = QLineEdit()
        self.e_sleft = QPlainTextEdit(); self.e_sleft.setFixedHeight(120)
        self.e_sright = QPlainTextEdit(); self.e_sright.setFixedHeight(120)
        self._bl_lbls = []
        for fkey, field in (("f.header", self.e_bheader), ("f.svc_left", self.e_sleft),
                            ("f.svc_right", self.e_sright), ("f.role", self.e_brole),
                            ("f.name", self.e_bname), ("f.phone", self.e_bphone),
                            ("f.email", self.e_bemail), ("f.address", self.e_baddress),
                            ("f.burl", self.e_burl),
                            ("f.qr_ig", self.e_qrig), ("f.qr_tg", self.e_qrtg)):
            lb = QLabel(i18n.tr(fkey))
            self._bl_lbls.append((fkey, lb))
            self._bl.addRow(lb, field)
        lay.addWidget(self.g_b)

        lay.addStretch(1)
        scroll.setWidget(form)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(scroll)

        self._fields = (self.e_trim_w, self.e_trim_h, self.e_bleed, self.e_corner,
                        self.e_fname, self.e_ftitle, self.e_fslogan,
                        self.e_bheader, self.e_sleft, self.e_sright, self.e_brole, self.e_bname,
                        self.e_bphone, self.e_bemail, self.e_baddress, self.e_burl,
                        self.e_qrig, self.e_qrtg)
        for w in self._fields:
            w.textChanged.connect(self.changed.emit)

    # --- i18n ---
    def retranslate(self):
        """Смена языка: обновить подписи; значения полей не трогаем."""
        self.g_spec.setTitle(i18n.tr("g.size"))
        self.l_sz_w.setText(i18n.tr("sz.width"))
        self.l_sz_h.setText(i18n.tr("sz.height"))
        self.l_sz_bleed.setText(i18n.tr("sz.bleed"))
        self.l_sz_radius.setText(i18n.tr("sz.radius"))
        for w in (self.e_trim_w, self.e_trim_h, self.e_bleed, self.e_corner):
            w.setSuffix(i18n.tr("u.mm"))
        self.g_st.setTitle(i18n.tr("g.style"))
        for bid, skey in STYLE_ROWS:
            self._st_label[bid].setText(i18n.tr(skey))
        self.g_pal.setTitle(i18n.tr("g.colors"))
        for key, lkey in PALETTE_LABELS:
            self._pal_tip[key].setText(i18n.tr(lkey))
        for side in ("front", "back"):
            self._bg_chk[side].setText(
                i18n.tr("pal.bg_photo",
                        side=i18n.tr("g.front" if side == "front" else "g.back")))
        self.g_f.setTitle(i18n.tr("g.front"))
        for fkey, lb in self._fl_lbls:
            lb.setText(i18n.tr(fkey))
        self.g_b.setTitle(i18n.tr("g.back"))
        for fkey, lb in self._bl_lbls:
            lb.setText(i18n.tr(fkey))

    # --- цвета ---
    def _pick_color(self, key):
        c = QColorDialog.getColor(QColor(self._colors[key]), self,
                                  i18n.tr("dlg.color", key=key))
        if c.isValid():
            self._colors[key] = c.name()
            self._style_cbtn(key)
            self.changed.emit()

    def set_color(self, key, hexv):
        """Записать цвет в слот палитры (из пипетки на вкладке «Исходник»)."""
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

    # --- логотип (из вкладки «Исходник») ---
    def set_logo(self, d, w, h):
        self._logo = (d, w, h)
        self.changed.emit()

    @property
    def logo(self):
        return self._logo

    # --- ручное расположение блоков (редактор раскладки) ---
    HIST_CAP = 50  # глубина undo/redo раскладки

    @staticmethod
    def _norm(off):
        return None if off is None else [round(float(off[0]), 2), round(float(off[1]), 2)]

    def _cur_offset(self, side, block_id):
        v = self._layout.get(side, {}).get(block_id)
        return self._norm(v)

    def _set_raw(self, side, block_id, offset):
        side_d = self._layout.setdefault(side, {})
        if offset is None:
            side_d.pop(block_id, None)
            if not side_d:
                self._layout.pop(side, None)
        else:
            side_d[block_id] = list(offset)

    def _push(self, side, block_id, before, after):
        self._history.append((side, block_id, before, after))
        if len(self._history) > self.HIST_CAP:
            self._history.pop(0)
        self._redo.clear()

    def set_layout_offset(self, side, block_id, offset):
        """offset = [dx, dy] мм (сдвиг от авто-макета) или None — вернуть блок на место."""
        after = self._norm(offset)
        before = self._cur_offset(side, block_id)
        self._set_raw(side, block_id, after)
        if before != after:
            self._push(side, block_id, before, after)
        self.changed.emit()

    def reset_layout(self, side):
        changed = False
        for bid in list(self._layout.get(side, {})):
            before = self._cur_offset(side, bid)
            self._set_raw(side, bid, None)
            self._push(side, bid, before, None)
            changed = True
        if changed:
            self.changed.emit()

    def has_undo(self):
        return bool(self._history)

    def has_redo(self):
        return bool(self._redo)

    def undo(self):
        """Откат последнего изменения раскладки (запись уходит в redo-стек)."""
        if not self._history:
            return False
        side, bid, before, after = self._history.pop()
        self._set_raw(side, bid, before)
        self._redo.append((side, bid, before, after))
        self.changed.emit()
        return True

    def redo(self):
        """Повторить отменённое изменение раскладки."""
        if not self._redo:
            return False
        side, bid, before, after = self._redo.pop()
        self._set_raw(side, bid, after)
        self._history.append((side, bid, before, after))
        if len(self._history) > self.HIST_CAP:
            self._history.pop(0)
        self.changed.emit()
        return True

    # --- сборка / загрузка модели ---
    def _lines(self, w):
        return [ln.strip() for ln in w.toPlainText().splitlines() if ln.strip()]

    def _style_from_ui(self):
        """card.style из рядов «Стиль текста»; дефолтные значения не пишутся."""
        out = {}
        for bid, _ in STYLE_ROWS:
            size0, fam0, _w0 = classic.STYLE_BLOCKS[bid]
            st = {}
            if abs(self._st_size[bid].value() - size0) > 1e-9:
                st["size"] = round(self._st_size[bid].value(), 2)
            if self._st_font[bid].currentText() != fam0:
                st["font"] = self._st_font[bid].currentText()
            if self._st_bold[bid].isChecked():
                st["bold"] = True
            if self._st_italic[bid].isChecked():
                st["italic"] = True
            if st:
                out[bid] = st
        return out

    def card(self):
        # serif/sans — фиксированные дефолты CardSpec (семьи вшиты, см. core.fonts)
        spec = cm.CardSpec(
            trim_w=float(self.e_trim_w.value()), trim_h=float(self.e_trim_h.value()),
            bleed=float(self.e_bleed.value()), corner_r=float(self.e_corner.value()))
        pal = cm.Palette(bg=self._colors["bg"], accent=self._colors["accent"],
                         name=self._colors["name"], ink=self._colors["ink"],
                         qr=self._colors["qr"])
        d, w, h = self._logo
        front = cm.FrontContent(logo_d=d, logo_w=w, logo_h=h,
                                name=self.e_fname.text(), title=self.e_ftitle.text(),
                                slogan=self.e_fslogan.text(),
                                bg_image=self._bg_b64["front"]
                                if self._bg_chk["front"].isChecked() else "")
        back = cm.BackContent(header=self.e_bheader.text(),
                              services_left=self._lines(self.e_sleft),
                              services_right=self._lines(self.e_sright),
                              role=self.e_brole.text(), name=self.e_bname.text(),
                              phone=self.e_bphone.text(),
                              email=self.e_bemail.text(),
                              address=self.e_baddress.text(),
                              url=self.e_burl.text(),
                              qr_ig=self.e_qrig.text(), qr_tg=self.e_qrtg.text(),
                              bg_image=self._bg_b64["back"]
                              if self._bg_chk["back"].isChecked() else "")
        return cm.Card(spec=spec, palette=pal, front=front, back=back,
                       layout=cm.Card._clean_layout(self._layout),
                       style=cm.Card._clean_style(self._style_from_ui()))

    def apply_card(self, card):
        for w in self._fields:
            w.blockSignals(True)
        for w in self._style_fields:
            w.blockSignals(True)
        self.e_trim_w.setValue(card.spec.trim_w)
        self.e_trim_h.setValue(card.spec.trim_h)
        self.e_bleed.setValue(card.spec.bleed)
        self.e_corner.setValue(card.spec.corner_r)
        styles = getattr(card, "style", None) or {}
        for bid, _ in STYLE_ROWS:
            size0, fam0, _w0 = classic.STYLE_BLOCKS[bid]
            st = styles.get(bid, {})
            self._st_size[bid].setValue(st.get("size", size0))
            self._st_font[bid].setCurrentText(st.get("font", fam0))
            self._st_bold[bid].setChecked(bool(st.get("bold", False)))
            self._st_italic[bid].setChecked(bool(st.get("italic", False)))
        self._colors = {k: getattr(card.palette, k) for k, _ in PALETTE_LABELS}
        for k, _ in PALETTE_LABELS:
            self._style_cbtn(k)
        self._logo = (card.front.logo_d, card.front.logo_w, card.front.logo_h)
        # «Фон с картинки»: буфер + галки (disable, если фон сплошной — нечего включать)
        self._bg_b64["front"] = card.front.bg_image
        self._bg_b64["back"] = card.back.bg_image
        for side in ("front", "back"):
            chk = self._bg_chk[side]
            chk.blockSignals(True)
            chk.setChecked(bool(getattr(card, side).bg_image))
            chk.setEnabled(bool(getattr(card, side).bg_image))
            chk.blockSignals(False)
        self._layout = cm.Card._clean_layout(getattr(card, "layout", None))
        self._history.clear()  # новый документ — undo/redo раскладки начинаются заново
        self._redo.clear()
        self.e_fname.setText(card.front.name)
        self.e_ftitle.setText(card.front.title)
        self.e_fslogan.setText(card.front.slogan)
        self.e_bheader.setText(card.back.header)
        self.e_sleft.setPlainText("\n".join(card.back.services_left))
        self.e_sright.setPlainText("\n".join(card.back.services_right))
        self.e_brole.setText(card.back.role)
        self.e_bname.setText(card.back.name)
        self.e_bphone.setText(card.back.phone)
        self.e_bemail.setText(card.back.email)
        self.e_baddress.setText(card.back.address)
        self.e_burl.setText(card.back.url)
        self.e_qrig.setText(card.back.qr_ig)
        self.e_qrtg.setText(card.back.qr_tg)
        for w in self._fields:
            w.blockSignals(False)
        for w in self._style_fields:
            w.blockSignals(False)
        self.changed.emit()
