# -*- coding: utf-8 -*-
"""Print-ready PDF: обёртка SVG в HTML + Chrome headless --print-to-pdf +
склейка обеих сторон (both_sides) через PyMuPDF.

Результат — чистый вектор (Chrome печатает текст как векторные глифы, 0 растров).
"""
import os
import subprocess
import tempfile

import pymupdf as fitz  # PyMuPDF


def wrap_html(svg, w_mm, h_mm):
    """HTML-обёртка: @page size = поле с вылетом, margin 0; body/svg жёстко в точный
    размер + overflow:hidden (иначе Chrome допечатывает пустую страницу).
    Шрифты несёт сам SVG (встроенные @font-face) — офлайн."""
    style = (f'@page{{size:{w_mm:g}mm {h_mm:g}mm;margin:0}}'
             f'html,body{{margin:0;padding:0}}'
             f'body{{width:{w_mm:g}mm;height:{h_mm:g}mm;overflow:hidden}}'
             f'svg{{display:block;width:{w_mm:g}mm;height:{h_mm:g}mm}}')
    return ('<!doctype html><html><head><meta charset="utf-8">'
            f'<style>{style}</style></head><body>{svg}</body></html>')


def print_to_pdf(html, pdf_path, chrome, timeout=120):
    """Chrome headless печатает HTML в PDF. chrome — путь к chrome.exe."""
    if not chrome or not os.path.exists(chrome):
        raise FileNotFoundError("Chrome не найден (укажите путь в настройках)")
    fd, tmp = tempfile.mkstemp(suffix=".html")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(html)
        cmd = [chrome, "--headless", "--disable-gpu", "--no-sandbox",
               "--no-pdf-header-footer", f"--print-to-pdf={pdf_path}", tmp]
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        if not os.path.exists(pdf_path) or os.path.getsize(pdf_path) == 0:
            raise RuntimeError(f"Chrome не создал PDF: {r.stderr.strip()[:300]}")
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)
    return pdf_path


def merge_both(front_pdf, back_pdf, out_pdf):
    """Два одностраничных PDF -> один двухстраничный (front, back)."""
    with fitz.open(front_pdf) as a, fitz.open(back_pdf) as b, fitz.open() as out:
        out.insert_pdf(a)
        out.insert_pdf(b)
        out.save(out_pdf)
    return out_pdf
