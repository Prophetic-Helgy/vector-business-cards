# -*- coding: utf-8 -*-
"""Проверки конвейера: XML валидность SVG, декод QR из рендера, аудит PDF
(растр/живой текст/размер страницы), PDF -> PNG.
"""
import xml.etree.ElementTree as ET

import cv2
import numpy as np
import pymupdf as fitz  # PyMuPDF

MM = 72 / 25.4  # точек PDF на мм


def check_svg_xml(svg):
    """Валидный ли SVG как XML. Возвращает (ok, err)."""
    try:
        ET.fromstring(svg)
        return True, ""
    except ET.ParseError as e:
        return False, str(e)


def decode_qr_regions(pdf_path, regions, dpi=600, margin_mm=2.5):
    """Надёжный детект по кропам: точный clip каждого QR в точках PDF + детект.

    regions — [(cx_mm, cy_mm, size_mm), ...]. Возвращает list decoded-строк
    (None, если код не распознан). Точечный кроп надёжнее целого кадра:
    detectAndDecodeMulti на полной карточке стабильно находит только один из кодов.
    """
    det = cv2.QRCodeDetector()
    with fitz.open(pdf_path) as doc:
        pg = doc[0]
        out = []
        for (cx, cy, size) in regions:
            half = size / 2 + margin_mm
            clip = fitz.IRect((cx - half) * MM, (cy - half) * MM,
                              (cx + half) * MM, (cy + half) * MM)
            pix = pg.get_pixmap(matrix=fitz.Matrix(dpi / 72, dpi / 72), clip=clip)
            img = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, pix.n)
            g = cv2.cvtColor(img, cv2.COLOR_RGB2GRAY)
            s, _pts, _poly = det.detectAndDecode(g)
            out.append(s if s else None)
    return out


def audit_pdf(pdf_path, expect_w_mm=None, expect_h_mm=None, bg_raster=False):
    """Аудит PDF: кол-во страниц, растровые объекты, шрифты, живой текст, размер.

    bg_raster=True — допустим один растр на страницу (фон-текстура с фото).
    Возвращает dict с фактами + флаги ok_size / ok_vector / ok_text.
    """
    res = {"pages": 0, "raster": 0, "fonts": set(), "text_chars": 0, "page_pt": []}
    with fitz.open(pdf_path) as doc:
        res["pages"] = len(doc)
        for pg in doc:
            res["page_pt"].append((round(pg.rect.width, 1), round(pg.rect.height, 1)))
            res["raster"] += len(pg.get_image_info(xrefs=True))
            for f in pg.get_fonts(full=True):
                base = f[3] if len(f) > 3 else ""
                ftype = f[2] if len(f) > 2 else ""
                res["fonts"].add((base, ftype))
            res["text_chars"] += len(pg.get_text().strip())
    res["fonts"] = sorted(res["fonts"])
    ok_size = True
    if expect_w_mm and expect_h_mm and res["page_pt"]:
        w_pt, h_pt = res["page_pt"][0]
        ok_size = (abs(w_pt / MM - expect_w_mm) < 0.6
                   and abs(h_pt / MM - expect_h_mm) < 0.6)
    res["ok_size"] = ok_size
    raster_ok = res["raster"] <= res["pages"] if bg_raster else res["raster"] == 0
    res["ok_vector"] = raster_ok
    res["ok_text"] = res["text_chars"] > 0
    # «в кривые»: ноль растров, ноль встроенных шрифтов, ноль живого текста
    res["ok_curves"] = (raster_ok and not res["fonts"] and res["text_chars"] == 0)
    return res


def render_pdf_png(pdf_path, out_png, dpi=300, page=0, clip=None):
    """Страница PDF -> PNG. clip — IRect в ТОЧКАХ PDF (мм * MM), либо None (вся стр.)."""
    with fitz.open(pdf_path) as doc:
        pg = doc[page]
        pix = pg.get_pixmap(matrix=fitz.Matrix(dpi / 72, dpi / 72), clip=clip)
        pix.save(out_png)
    return out_png
