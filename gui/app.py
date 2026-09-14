# -*- coding: utf-8 -*-
"""Главное окно: 3 вкладки (Исходник / Содержимое / Экспорт), меню Файл.
Оркестрация: live-preview SVG, экспорт (SVG+PDF+ZIP) в фоновом потоке.
API для run.py --smoke: MainApp.load_card(card), MainApp.current_card().
Бренд «Vector Business Cards» не переводится — один во всех локалях."""
import os
import sys

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QAction, QFont, QIcon, QPixmap
from PyQt6.QtWidgets import (QMainWindow, QTabWidget, QSplitter, QVBoxLayout,
                             QHBoxLayout, QPushButton, QCheckBox, QPlainTextEdit,
                             QFileDialog, QMessageBox, QApplication, QWidget,
                             QLineEdit, QTextEdit, QComboBox, QStackedWidget)

import config
import i18n
from core import card_model, fonts, flyer_model
from templates import classic, flyer as flyer_tpl
from gui import theme
from gui.image_pane import ImagePane
from gui.content_pane import ContentPane
from gui.flyer_pane import FlyerPane
from gui.preview_pane import PreviewPane
from gui.export_worker import ExportWorker
from gui.parse_worker import ParseWorker

BRAND = "Vector Business Cards"


class MainApp(QMainWindow):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle(BRAND)
        self.resize(1180, 760)
        self._worker = None
        self._parse_worker = None
        self._last_out = None
        self._pdf_side = "front"
        self._fmt = "card"          # "card" | "flyer" — текущий формат документа

        self._tabs = QTabWidget()
        self._image = ImagePane()
        self._content = ContentPane()
        self._flyer = FlyerPane()
        self._preview = PreviewPane()

        # Вкладка 2: форма (визитка <-> флаер) + живое превью
        self._panes = QStackedWidget()
        self._panes.addWidget(self._content)   # index 0
        self._panes.addWidget(self._flyer)     # index 1
        split = QSplitter(Qt.Orientation.Horizontal)
        split.addWidget(self._panes)
        split.addWidget(self._preview)
        split.setStretchFactor(0, 0)
        split.setStretchFactor(1, 1)
        split.setSizes([520, 660])

        self._tabs.addTab(self._image, i18n.tr("tab.source"))
        self._tabs.addTab(split, i18n.tr("tab.content"))
        self._tabs.addTab(self._build_export_tab(), i18n.tr("tab.export"))
        self.setCentralWidget(self._tabs)

        self._build_menu()
        self.statusBar().showMessage(i18n.tr("st.ready"))

        # связи
        self._content.changed.connect(self._refresh_preview)
        self._content.changed.connect(self._sync_undo_redo)
        self._flyer.changed.connect(self._refresh_preview)
        self._image.logo_traced.connect(self._on_logo_traced)
        self._image.color_picked.connect(self._on_color_picked)
        self._image.recognize_requested.connect(self._recognize)
        self._preview.pdf_preview_requested.connect(self._preview_as_pdf)
        self._preview.offset_committed.connect(self._content.set_layout_offset)
        self._preview.layout_reset_requested.connect(
            lambda: self._content.reset_layout(self._preview.current_side()))
        self._refresh_preview()

    def _pane(self):
        """Активная форма — по текущему формату документа."""
        return self._flyer if self._fmt == "flyer" else self._content

    # --- вкладки / меню ---
    def _build_export_tab(self):
        w = QWidget()
        lay = QVBoxLayout(w)
        row = QHBoxLayout()
        self.cb_pdf = QCheckBox(i18n.tr("ex.pdf"))
        self.cb_pdf.setChecked(True)
        self.cb_zip = QCheckBox(i18n.tr("ex.zip"))
        self.cb_zip.setChecked(True)
        self.b_export = QPushButton(i18n.tr("ex.export"))
        self.b_export.setMinimumWidth(200)
        self.b_export.clicked.connect(self.do_export)
        self.b_open = QPushButton(i18n.tr("ex.open"))
        self.b_open.clicked.connect(self._open_folder)
        row.addWidget(self.b_export, 1)
        row.addWidget(self.b_open)
        lay.addLayout(row)
        crow = QHBoxLayout()
        crow.addWidget(self.cb_pdf)
        crow.addWidget(self.cb_zip)
        crow.addStretch(1)
        lay.addLayout(crow)
        self.cb_curves = QCheckBox(i18n.tr("ex.curves"))
        self.cb_curves.setChecked(True)
        lay.addWidget(self.cb_curves)
        self.cb_cmyk = QCheckBox(i18n.tr("ex.cmyk"))
        lay.addWidget(self.cb_cmyk)
        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        f = QFont("Consolas")
        f.setStyleHint(QFont.StyleHint.Monospace)
        self.log.setFont(f)
        lay.addWidget(self.log, 1)
        return w

    def _build_menu(self):
        bar = self.menuBar()
        self._set_logo(bar)
        # Тема и язык — правый верхний угол. Порядок чтения: сначала
        # переключатель, потом языки (в RTL Qt зеркалит HBox, порядок
        # сохраняется).
        corner = QWidget()
        cl = QHBoxLayout(corner)
        cl.setContentsMargins(6, 0, 6, 0)
        cl.setSpacing(6)
        self.b_theme = QPushButton()
        self.b_theme.setCheckable(True)
        self.b_theme.setFixedWidth(30)
        self.b_theme.setIcon(theme.toggle_icon(False))  # луна: на тёмную
        self.b_theme.setToolTip(i18n.tr("th.to_dark"))
        self.b_theme.toggled.connect(self._on_theme)
        self.cb_lang = QComboBox()
        for code, native in i18n.LANGS:
            self.cb_lang.addItem(native, code)
        self.cb_lang.setCurrentIndex(0)  # LANGS[0] = ru — язык по умолчанию
        self.cb_lang.currentIndexChanged.connect(self._on_lang)
        # «Плашка языков» на 20% шире: запас под длинные родные имена.
        self.cb_lang.setMinimumWidth(int(self.cb_lang.sizeHint().width() * 1.2))
        cl.addWidget(self.b_theme)
        cl.addWidget(self.cb_lang)
        bar.setCornerWidget(corner, Qt.Corner.TopRightCorner)
        self._m_file = bar.addMenu(i18n.tr("menu.file"))
        self.a_new_card = QAction(i18n.tr("m.new_card"), self)
        self.a_new_card.triggered.connect(self.new_card)
        self.a_new_flyer = QAction(i18n.tr("m.new_flyer"), self)
        self.a_new_flyer.triggered.connect(self.new_flyer)
        self.a_open = QAction(i18n.tr("m.open"), self)
        self.a_open.setShortcut("Ctrl+O")
        self.a_open.triggered.connect(self.open_project)
        self.a_save = QAction(i18n.tr("m.save"), self)
        self.a_save.setShortcut("Ctrl+S")
        self.a_save.triggered.connect(self.save_project)
        self.a_sample = QAction(i18n.tr("m.sample"), self)
        self.a_sample.triggered.connect(self.load_sample)
        self._m_file.addAction(self.a_new_card)
        self._m_file.addAction(self.a_new_flyer)
        self._m_file.addSeparator()
        self._m_file.addAction(self.a_open)
        self._m_file.addAction(self.a_save)
        self._m_file.addAction(self.a_sample)

        # Правка: undo/redo раскладки (холст). Фокус в текстовом поле — undo текста.
        self._m_edit = bar.addMenu(i18n.tr("menu.edit"))
        self.a_undo = QAction(i18n.tr("m.undo"), self)
        self.a_undo.setShortcut("Ctrl+Z")
        self.a_undo.triggered.connect(self._on_undo)
        self.a_redo = QAction(i18n.tr("m.redo"), self)
        self.a_redo.setShortcut("Ctrl+Y")
        self.a_redo.triggered.connect(self._on_redo)
        self._m_edit.addAction(self.a_undo)
        self._m_edit.addAction(self.a_redo)
        self._sync_undo_redo()

    # --- тема ---
    def _on_theme(self, dark):
        """Переключатель светлый/тёмный: QSS приложения + холсты превью.
        Как и язык, не персистится (сессия, по умолчанию светлая).
        Иконка кнопки = режим, НА КОТОРЫЙ переключаешь: луна / солнце."""
        QApplication.instance().setStyleSheet(
            theme.DARK_QSS if dark else theme.LIGHT_QSS)
        self._preview.set_theme(dark)
        self.b_theme.setIcon(theme.toggle_icon(dark))
        self.b_theme.setToolTip(
            i18n.tr("th.to_light" if dark else "th.to_dark"))

    # --- i18n ---
    def _on_lang(self, idx):
        code = self.cb_lang.itemData(idx)
        if code == i18n.current() or not i18n.set_language(code):
            return
        # RTL (арабский): Qt зеркалит раскладки форм/меню; холст превью НЕ
        # зеркалится — он рисует в собственных координатах сцены.
        QApplication.setLayoutDirection(
            Qt.LayoutDirection.RightToLeft if code in i18n.RTL
            else Qt.LayoutDirection.LeftToRight)
        self.retranslate_all()
        self.statusBar().showMessage(i18n.tr("st.ready"))  # сбросить устаревший текст

    def retranslate_all(self):
        """Смена языка: вкладки/меню/экспорт-вкладка + retranslate() панелей.
        Бренд (название окна) не переводится."""
        self._tabs.setTabText(0, i18n.tr("tab.source"))
        self._tabs.setTabText(1, i18n.tr("tab.content"))
        self._tabs.setTabText(2, i18n.tr("tab.export"))
        self._m_file.setTitle(i18n.tr("menu.file"))
        self._m_edit.setTitle(i18n.tr("menu.edit"))
        self.a_new_card.setText(i18n.tr("m.new_card"))
        self.a_new_flyer.setText(i18n.tr("m.new_flyer"))
        self.a_open.setText(i18n.tr("m.open"))
        self.a_save.setText(i18n.tr("m.save"))
        self.a_sample.setText(i18n.tr("m.sample"))
        self.a_undo.setText(i18n.tr("m.undo"))
        self.a_redo.setText(i18n.tr("m.redo"))
        self.b_theme.setToolTip(
            i18n.tr("th.to_light" if self.b_theme.isChecked()
                    else "th.to_dark"))
        self.cb_pdf.setText(i18n.tr("ex.pdf"))
        self.cb_zip.setText(i18n.tr("ex.zip"))
        self.b_export.setText(i18n.tr("ex.export"))
        self.b_open.setText(i18n.tr("ex.open"))
        self.cb_curves.setText(i18n.tr("ex.curves"))
        self.cb_cmyk.setText(i18n.tr("ex.cmyk"))
        self._image.retranslate()
        self._content.retranslate()
        self._flyer.retranslate()
        self._preview.retranslate()

    def _sync_undo_redo(self):
        # у флаера раскладки нет — undo/redo только для текстовых полей (Qt сам)
        p = self._pane()
        self.a_undo.setEnabled(p.has_undo())
        self.a_redo.setEnabled(p.has_redo())

    def _text_field_under_focus(self):
        fw = QApplication.focusWidget()
        return fw if isinstance(fw, (QLineEdit, QPlainTextEdit, QTextEdit)) else None

    def _on_undo(self):
        fw = self._text_field_under_focus()
        if fw is not None and fw.isUndoAvailable():
            fw.undo()  # отмена набора текста — раскладка не трогается
        else:
            self._pane().undo()

    def _on_redo(self):
        fw = self._text_field_under_focus()
        if fw is not None and fw.isRedoAvailable():
            fw.redo()
        else:
            self._pane().redo()

    def _set_logo(self, bar):
        """Единственное лого — иконка окна (тайтл-бар + панель задач).
        Угол меню перед «Файл» оставлен чистым."""
        pm = QPixmap(config.LOGO_PATH)
        if pm.isNull():
            return
        self.setWindowIcon(QIcon(pm))

    # --- публичное API (run.py --smoke) ---
    def current_card(self):
        """Модель текущего документа: Card или Flyer (по формату)."""
        return self._flyer.flyer() if self._fmt == "flyer" else self._content.card()

    def load_card(self, card):
        """Загрузить документ любого формата (Card | Flyer); переключает форму."""
        is_flyer = isinstance(card, flyer_model.Flyer)
        self._fmt = "flyer" if is_flyer else "card"
        self._panes.setCurrentIndex(1 if is_flyer else 0)
        # редактор раскладки — только визитке (флаер верстается автоматически)
        self._preview.set_layout_enabled(not is_flyer)
        if is_flyer:
            self._flyer.apply_flyer(card)
        else:
            self._content.apply_card(card)
        self._sync_undo_redo()
        self._refresh_preview()

    def new_card(self):
        self.load_card(card_model.Card())
        self.statusBar().showMessage(i18n.tr("st.ready"))

    def new_flyer(self):
        self.load_card(flyer_model.Flyer())
        self.statusBar().showMessage(i18n.tr("st.ready"))

    def load_sample(self):
        if self._fmt == "flyer":
            self.load_card(flyer_model.load_sample_flyer())
        else:
            self.load_card(card_model.load_sample())
        self.statusBar().showMessage(i18n.tr("st.sample"))

    # --- превью ---
    def _refresh_preview(self):
        card = self.current_card()
        try:
            if self._fmt == "flyer":
                front = flyer_tpl.build_front(card, guides=False)
                back, _ = flyer_tpl.build_back(card, guides=False)
            else:
                front = classic.build_front(card, guides=False)
                back = classic.build_back(card, guides=False)
        except Exception as e:
            # Например, URL QR длиннее лимита segno: не роняем GUI, показываем причину.
            self.statusBar().showMessage(i18n.tr("st.svg_err", e=e))
            return
        self._preview.set_both(front, back)
        self._preview.set_card(card)

    def _on_logo_traced(self, d, w, h):
        self._pane().set_logo(d, w, h)
        self.statusBar().showMessage(i18n.tr("st.logo_flyer") if self._fmt == "flyer"
                                     else i18n.tr("st.logo"))

    def _on_color_picked(self, key, hexv):
        self._pane().set_color(key, hexv)

    # --- распознавание макета (v1.2) ---
    def _recognize(self):
        if (self._worker is not None and self._worker.isRunning()) or \
                (self._parse_worker is not None and self._parse_worker.isRunning()):
            return
        img = self._image._img
        if img is None:
            QMessageBox.information(self, i18n.tr("dlg.parse"),
                                    i18n.tr("img.recog_no_img"))
            return
        tess = config.find_tesseract()
        if tess is None:
            QMessageBox.warning(self, i18n.tr("dlg.parse"),
                                i18n.tr("img.recog_no_tess"))
            return
        self._image.set_status(i18n.tr("img.status_recognizing"))
        worker = ParseWorker(img, self._image.card_quads(), tess)
        self._parse_worker = worker
        worker.log.connect(lambda m: self.statusBar().showMessage(m))
        worker.done.connect(self._parse_done)
        self._busy(True)
        worker.start()

    def _parse_done(self, ok, card, report):
        self._busy(False)
        if ok:
            self.load_card(card)
            placed, unplaced = len(report["placed"]), len(report["unplaced"])
            self.statusBar().showMessage(i18n.tr("st.parsed", placed=placed))
            self._image.set_status(i18n.tr("img.status_recognized", n=placed,
                                           m=unplaced))
            lines = ", ".join(report["placed"]) or "—"
            msg_unplaced = i18n.tr("parse.unplaced",
                                   list=", ".join(report["unplaced"]) or "—")
            QMessageBox.information(self, i18n.tr("dlg.parse"),
                                    i18n.tr("dlg.parse_done",
                                            lines=lines, unplaced=msg_unplaced))
        else:
            self.statusBar().showMessage(str(report))
            QMessageBox.warning(self, i18n.tr("dlg.parse"),
                                i18n.tr("dlg.parse_fail", err=str(report)))

    # --- экспорт ---
    def _busy(self, on):
        self.b_export.setEnabled(not on)
        self.b_open.setEnabled(not on)
        self._image.b_recognize.setEnabled(not on)

    def _worker_log(self, msg):
        self.log.appendPlainText(msg)

    def _worker_done(self, ok, kind, path):
        self._busy(False)
        if kind == "preview":
            if ok:
                self._preview.show_png(path, self._pdf_side)
                self.statusBar().showMessage(i18n.tr("st.pdf_view"))
            return
        if ok:
            self._last_out = path
            self.statusBar().showMessage(i18n.tr("st.export_ok", path=path))
            QMessageBox.information(self, i18n.tr("dlg.export"),
                                    i18n.tr("dlg.export_ok", path=path))
        else:
            self.statusBar().showMessage(i18n.tr("st.error", path=path))
            QMessageBox.warning(self, i18n.tr("dlg.export"),
                                i18n.tr("dlg.export_fail", path=path))

    def do_export(self):
        if self._worker is not None and self._worker.isRunning():
            return
        card = self.current_card()
        worker = ExportWorker(card,
                              do_pdf=self.cb_pdf.isChecked(),
                              do_zip=self.cb_zip.isChecked(),
                              curves=self.cb_curves.isChecked(),
                              do_cmyk=self.cb_cmyk.isChecked())
        self._worker = worker
        worker.log.connect(self._worker_log)
        worker.done.connect(self._worker_done)
        self.log.clear()
        self._busy(True)
        worker.start()

    def _preview_as_pdf(self):
        if self._worker is not None and self._worker.isRunning():
            return
        card = self.current_card()
        side = self._preview.current_side()
        self._pdf_side = side
        # Адаптивный DPI: рендер в точечном размере холста экрана — без пикселей.
        w_px = self._preview.device_canvas_width()
        dpi = 300
        if w_px > 0:
            dpi = int(max(150, min(600, w_px / (card.spec.field_w / 25.4))))
        worker = ExportWorker(card, do_pdf=False, do_zip=False, preview_side=side,
                              preview_dpi=dpi, curves=self.cb_curves.isChecked())
        self._worker = worker
        worker.log.connect(self._worker_log)
        worker.done.connect(self._worker_done)
        self._busy(True)
        worker.start()

    def _open_folder(self):
        if not self._last_out or not os.path.isdir(self._last_out):
            QMessageBox.information(self, i18n.tr("dlg.folder"),
                                    i18n.tr("dlg.folder_no_export"))
            return
        os.startfile(self._last_out)

    def closeEvent(self, e):
        if (self._worker is not None and self._worker.isRunning()) or \
                (self._parse_worker is not None and self._parse_worker.isRunning()):
            if QMessageBox.question(self, i18n.tr("dlg.quit"),
                                    i18n.tr("dlg.quit_export")) \
                    != QMessageBox.StandardButton.Yes:
                e.ignore()
                return
        e.accept()

    # --- проекты ---
    def open_project(self):
        path, _ = QFileDialog.getOpenFileName(self, i18n.tr("fd.open"), "",
                                              i18n.tr("fd.filter"))
        if not path:
            return
        try:
            # формат проекта — по ключу "format" в JSON (нет => визитка)
            if flyer_model.detect_format(path) == "flyer":
                self.load_card(flyer_model.Flyer.load(path))
            else:
                self.load_card(card_model.Card.load(path))
            self.statusBar().showMessage(
                i18n.tr("st.project", name=os.path.basename(path)))
        except Exception as e:
            QMessageBox.warning(self, i18n.tr("dlg.project"),
                                i18n.tr("dlg.open_fail", e=e))

    def save_project(self):
        path, _ = QFileDialog.getSaveFileName(self, i18n.tr("fd.save"), "",
                                              i18n.tr("fd.filter"))
        if not path:
            return
        if not path.lower().endswith(".json"):
            path += ".json"
        try:
            self._content.card().save(path)
            self.statusBar().showMessage(i18n.tr("st.saved", path=path))
        except Exception as e:
            QMessageBox.warning(self, i18n.tr("dlg.project"),
                                i18n.tr("dlg.save_fail", e=e))


def main():
    app = QApplication(sys.argv)
    fonts.register_qt_fonts()  # встроенные TTF: превью QSvgRenderer резолвит family
    win = MainApp()
    try:
        win.load_sample()  # стартовый обезличенный шаблон
    except Exception as e:
        QMessageBox.warning(win, i18n.tr("dlg.start"),
                            i18n.tr("dlg.sample_fail", e=e))
    win.show()
    return app.exec()
