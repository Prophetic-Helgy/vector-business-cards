# -*- coding: utf-8 -*-
"""Фоновая нить распознавания макета карточки (core.card_parse).

Вход: img (BGR numpy) + quads (ручные рамки [4x2 int32] или None — авто-поиск)
+ tesseract (путь к exe). Результат — done(ok, card, report):
  ok=True  -> card = Card, report = dict(placed/unplaced/qrs/sides);
  ok=False -> card = None, report = текст ошибки (str).
log(str) — прогресс (в GUI — в строку состояния).

ВНИМАНИЕ: не переименовывать в finished — это встроенный сигнал QThread,
его shadowing с чужой сигнатурой крашит процесс при эмите других сигналов.
Также pyqtSignal вызывать ТОЛЬКО через .emit(): прямой вызов self.log('...')
в PyQt6 (6.10/6.11, Python 3.14) ломает стек и крашит процесс (0xC0000409).
"""
import traceback

from PyQt6.QtCore import QThread, pyqtSignal

import i18n
from core import card_parse


class ParseWorker(QThread):
    log = pyqtSignal(str)
    done = pyqtSignal(bool, object, object)

    def __init__(self, img, quads, tesseract, parent=None):
        super().__init__(parent)
        self.img = img
        self.quads = quads
        self.tesseract = tesseract

    def run(self):
        try:
            card, report = card_parse.parse_card(
                self.img, quads=self.quads, tesseract=self.tesseract,
                log=lambda m: self.log.emit(str(m)))
            self.done.emit(True, card, report)
        except card_parse.TesseractMissing:
            self.done.emit(False, None, i18n.tr("img.recog_no_tess"))
        except card_parse.NoCardFound:
            self.done.emit(False, None, i18n.tr("img.recog_no_card"))
        except Exception:
            self.done.emit(False, None, traceback.format_exc(limit=5))
