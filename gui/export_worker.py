# -*- coding: utf-8 -*-
"""Фоновая нить экспорта: SVG -> PDF (front/back/both) -> проверка -> ZIP.

Режимы:
  - полный экспорт (do_pdf / do_zip);
  - preview_side='front'/'back' — только рендер стороны как в PDF (PNG для превью).
curves=True (по умолчанию): весь текст в <path> (fontTools) — PDF 100% кривые,
превью «как в PDF» рендерится из того же SVG (превью == печать).
Сигналы: log(str), done(ok, kind, path)  (path = out_dir или путь к PNG).
ВНИМАНИЕ: не переименовывать в finished — это встроенный сигнал QThread,
его shadowing с чужой сигнатурой крашит процесс при эмите других сигналов.
Также pyqtSignal вызывать ТОЛЬКО через .emit(): прямой вызов self.log.emit('...')
в PyQt6 (6.10/6.11, Python 3.14) ломает стек и крашит процесс (0xC0000409).
"""
import os
import time
import zipfile

from PyQt6.QtCore import QThread, pyqtSignal

import config
from core import card_model, pdf_export, verify
from templates import classic, curves


class ExportWorker(QThread):
    log = pyqtSignal(str)
    done = pyqtSignal(bool, str, str)

    def __init__(self, card, do_pdf=True, do_zip=True, preview_side=None,
                 preview_dpi=300, chrome=None, curves=True, parent=None):
        super().__init__(parent)
        self.card = card
        self.do_pdf = do_pdf
        self.do_zip = do_zip
        self.preview_side = preview_side
        self.preview_dpi = preview_dpi
        self.chrome = chrome or config.find_chrome()
        self.curves = curves
        self.is_preview = preview_side is not None

    def run(self):
        try:
            if self.preview_side:
                self._preview()
            else:
                self._full()
        except Exception as e:
            import traceback
            self.log.emit("ОШИБКА: " + str(e))
            self.log.emit(traceback.format_exc())
            self.done.emit(False, str(e), "")

    def _wrap(self, svg):
        sp = self.card.spec
        return pdf_export.wrap_html(svg, sp.field_w, sp.field_h)

    def _build(self, side, guides=False):
        """SVG стороны: кривые (текст -> path) или живой текст (classic)."""
        if self.curves:
            return (curves.build_front_curves(self.card, guides=guides)
                    if side == "front" else curves.build_back_curves(self.card, guides=guides))
        return (classic.build_front(self.card, guides=guides)
                if side == "front" else classic.build_back(self.card, guides=guides))

    def _preview(self):
        side = self.preview_side
        # превью == печать: тот же SVG (кривые, если curves), что в PDF
        svg = self._build(side)
        out = config.ensure_out("_preview")
        pdf = os.path.join(out, f"{side}.pdf")
        png = os.path.join(out, f"{side}.png")
        self.log.emit(f"Рендер «как в PDF» — {side}, {self.preview_dpi} dpi "
                      f"{'(кривые) ' if self.curves else ''}(Chrome)...")
        pdf_export.print_to_pdf(self._wrap(svg), pdf, self.chrome)
        verify.render_pdf_png(pdf, png, dpi=self.preview_dpi)
        self.log.emit("Готово.")
        self.done.emit(True, "preview", png)

    def _full(self):
        card = self.card
        sp = card.spec
        slug = card_model.slugify(card.front.name)
        ts = time.strftime("%Y%m%d_%H%M%S")
        out = config.ensure_out(f"{slug}_{ts}")
        self.log.emit(f"Каталог результата: {out}")

        front_g = self._build("front")
        back_g = self._build("back")
        fp_svg = os.path.join(out, "front.svg")
        bp_svg = os.path.join(out, "back.svg")
        with open(fp_svg, "w", encoding="utf-8") as f:
            f.write(front_g)
        with open(bp_svg, "w", encoding="utf-8") as f:
            f.write(back_g)
        self.log.emit("SVG: front.svg, back.svg (без линий реза, print-ready)"
                      + (" — текст в кривые" if self.curves else ""))
        # фон: сплошной цвет (вектор) или растр с фото (data URI в SVG)
        for side in ("front", "back"):
            b64 = getattr(card, side).bg_image
            if b64:
                kb = len(b64.split(",", 1)[-1]) * 3 // 4 // 1024
                self.log.emit(f"фон: растр с фото, {side} ({kb} КБ)")
        if not (card.front.bg_image or card.back.bg_image):
            self.log.emit("фон: сплошной цвет")

        if self.do_pdf:
            fp = os.path.join(out, "front.pdf")
            bp = os.path.join(out, "back.pdf")
            both = os.path.join(out, "both_sides.pdf")
            self.log.emit("PDF: front.pdf (Chrome)...")
            pdf_export.print_to_pdf(self._wrap(front_g), fp, self.chrome)
            self.log.emit("PDF: back.pdf (Chrome)...")
            pdf_export.print_to_pdf(self._wrap(back_g), bp, self.chrome)
            pdf_export.merge_both(fp, bp, both)
            self.log.emit("PDF: both_sides.pdf (склейка 2 стр.)")

            bg_r = {"front": bool(card.front.bg_image),
                    "back": bool(card.back.bg_image),
                    "both": bool(card.front.bg_image or card.back.bg_image)}
            if self.curves:
                self.log.emit("Проверка PDF (кривые: 0 растров / 0 шрифтов / 0 текста):")
                for name, p in (("front", fp), ("back", bp), ("both", both)):
                    a = verify.audit_pdf(p, sp.field_w, sp.field_h, bg_raster=bg_r[name])
                    ok = a["ok_vector"] and a["ok_curves"] and a["ok_size"]
                    self.log.emit(f"  {name}.pdf: {'OK' if ok else 'WARN'}  "
                             f"стр={a['pages']} растр={a['raster']} "
                             f"шрифты={len(a['fonts'])} текст={a['text_chars']}симв "
                             f"размер={a['page_pt'][0]}pt")
            else:
                self.log.emit("Проверка PDF (растр / живой текст / размер):")
                for name, p in (("front", fp), ("back", bp), ("both", both)):
                    a = verify.audit_pdf(p, sp.field_w, sp.field_h, bg_raster=bg_r[name])
                    ok = a["ok_vector"] and a["ok_text"] and a["ok_size"]
                    self.log.emit(f"  {name}.pdf: {'OK' if ok else 'WARN'}  "
                             f"стр={a['pages']} растр={a['raster']} "
                             f"текст={a['text_chars']}симв "
                             f"размер={a['page_pt'][0]}pt")
            self.log.emit("Проверка QR (декод из рендера):")
            regions = [(classic.QR_IG_X, classic.QR_Y, classic.QR_SZ),
                       (classic.QR_TG_X, classic.QR_Y, classic.QR_SZ)]
            found = verify.decode_qr_regions(bp, regions, dpi=600)
            if card.back.qr_ig.startswith("stub:") or card.back.qr_tg.startswith("stub:"):
                # заглушки обезличенного примера: ок, если НЕ декодировались
                ok_qr = found[0] is None and found[1] is None
                note = "заглушки"
            else:
                ok_qr = found[0] == card.back.qr_ig and found[1] == card.back.qr_tg
                note = ""
            self.log.emit(f"  QR: {'OK' if ok_qr else 'FAIL'}  "
                     f"IG={found[0]!r}  TG={found[1]!r}"
                     + (f"  ({note})" if note else ""))

        if self.do_zip:
            zp = os.path.join(config.OUT_ROOT, f"{slug}_{ts}.zip")
            self.log.emit(f"ZIP -> {zp}")
            with zipfile.ZipFile(zp, "w", zipfile.ZIP_DEFLATED) as z:
                for f in sorted(os.listdir(out)):
                    z.write(os.path.join(out, f), arcname=f)

        self.log.emit("Готово.")
        self.done.emit(True, "export", out)
