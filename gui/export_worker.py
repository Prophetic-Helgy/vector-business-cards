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
from core import card_model, flyer_model, ghostscript, pdf_export, verify
from templates import classic, curves, flyer as flyer_tpl


class ExportWorker(QThread):
    log = pyqtSignal(str)
    done = pyqtSignal(bool, str, str)

    def __init__(self, card, do_pdf=True, do_zip=True, preview_side=None,
                 preview_dpi=300, chrome=None, curves=True, do_cmyk=False,
                 parent=None):
        super().__init__(parent)
        self.card = card
        self.do_pdf = do_pdf
        self.do_zip = do_zip
        self.preview_side = preview_side
        self.preview_dpi = preview_dpi
        self.chrome = chrome or config.find_chrome()
        self.curves = curves
        self.do_cmyk = do_cmyk
        self.is_preview = preview_side is not None
        self.is_flyer = isinstance(card, flyer_model.Flyer)
        self.qr_regions = []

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
        """SVG стороны: кривые (текст -> path) или живой текст (classic).
        Флаер: всегда прямая генерация в кривые; для «back» центры QR сохраняются
        в self.qr_regions (порядок IG, TG) — они же регионы декода."""
        if self.is_flyer:
            if side == "front":
                return flyer_tpl.build_front(self.card, guides=guides)
            svg, self.qr_regions = flyer_tpl.build_back(self.card, guides=guides)
            return svg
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
        if self.is_flyer:
            slug = card_model.slugify(card.back.brand)
            if slug == "card":                 # кириллический/пустой бренд
                slug = "flyer"
        else:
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
        bgfield = "photo" if self.is_flyer else "bg_image"
        for side in ("front", "back"):
            b64 = getattr(getattr(card, side), bgfield)
            if b64:
                kb = len(b64.split(",", 1)[-1]) * 3 // 4 // 1024
                self.log.emit(f"фон: растр с фото, {side} ({kb} КБ)")
        if not (getattr(card.front, bgfield) or getattr(card.back, bgfield)):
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
            if self.do_cmyk:
                cmyk = os.path.join(out, "both_sides_cmyk.pdf")
                ghostscript.to_cmyk(both, cmyk, log=self.log.emit)

            fbg, bb = bool(getattr(card.front, bgfield)), bool(getattr(card.back, bgfield))
            bg_r = {"front": fbg, "back": bb, "both": fbg or bb}
            if self.curves:
                self.log.emit(
                    "Проверка PDF (кривые: растр ≤3 — фото+«стекло» / 0 шрифтов / 0 текста):"
                    if self.is_flyer else
                    "Проверка PDF (кривые: 0 растров / 0 шрифтов / 0 текста):")
                for name, p in (("front", fp), ("back", bp), ("both", both)):
                    a = verify.audit_pdf(p, sp.field_w, sp.field_h, bg_raster=bg_r[name])
                    if self.is_flyer:
                        # Chrome намеренно растровит фото-фон и «матовое стекло»:
                        # бюджет 3 растра вместо «0 растров» у визиток
                        a["ok_curves"] = (a["raster"] <= 3 and not a["fonts"]
                                          and a["text_chars"] == 0)
                    ok = ((a["ok_curves"] and a["ok_size"]) if self.is_flyer
                          else (a["ok_vector"] and a["ok_curves"] and a["ok_size"]))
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
            if self.is_flyer:
                # регионы — фактические центры из сборки оборота (порядок IG, TG)
                regions, urls = list(self.qr_regions), \
                    [u for u in (card.back.qr_ig, card.back.qr_tg) if u]
            else:
                regions = [(classic.QR_IG_X, classic.QR_Y, classic.QR_SZ),
                           (classic.QR_TG_X, classic.QR_Y, classic.QR_SZ)]
                urls = [card.back.qr_ig, card.back.qr_tg]
            found = verify.decode_qr_regions(bp, regions, dpi=600)
            if any(u.startswith("stub:") for u in urls):
                # заглушки обезличенного примера: ок, если НЕ декодировались
                ok_qr = all(f is None for f in found)
                note = "заглушки"
            else:
                ok_qr = bool(urls) and found == urls
                note = ""
            self.log.emit(f"  QR: {'OK' if ok_qr else 'FAIL'}  "
                     f"IG={found[0] if found else None!r}  "
                     f"TG={found[1] if len(found) > 1 else None!r}"
                     + (f"  ({note})" if note else ""))

        if self.do_zip:
            zp = os.path.join(config.OUT_ROOT, f"{slug}_{ts}.zip")
            self.log.emit(f"ZIP -> {zp}")
            with zipfile.ZipFile(zp, "w", zipfile.ZIP_DEFLATED) as z:
                for f in sorted(os.listdir(out)):
                    z.write(os.path.join(out, f), arcname=f)

        self.log.emit("Готово.")
        self.done.emit(True, "export", out)
