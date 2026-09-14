# -*- coding: utf-8 -*-
"""PDF -> CMYK через Ghostscript pdfwrite (для типографии).

Флаги отлажены на A6-буклете: /prepress сохраняет растры, OverrideICC +
ConvertCMYKImagesToRGB=false не убивают CMYK-растры «матового стекла»/фото.
Отсутствующий Ghostscript — НЕ ошибка экспорта: шаг пропускается с подсказкой.
"""
import os
import subprocess

import config


def to_cmyk(in_pdf, out_pdf, gs=None, log=None):
    """True — CMYK-файл создан. Ложь — Ghostscript не найден или сбой (log
    объясняет; исходный PDF остаётся валидным экспорт-артефактом)."""
    say = log or (lambda m: None)
    gs = gs or config.find_gs()
    if not gs:
        say("Ghostscript не найден — шаг CMYK пропущен.")
        say("Установка: winget install ArtifexSoftware.GhostScript")
        return False
    cmd = [gs, "-dBATCH", "-dNOPAUSE", "-dSAFER", "-q",
           "-sDEVICE=pdfwrite", "-dCompatibilityLevel=1.4",
           "-dPDFSETTINGS=/prepress", "-dOverrideICC=true",
           "-sColorConversionStrategy=CMYK",
           "-dPreserveOverprintSettings=true",
           "-dConvertCMYKImagesToRGB=false",
           f"-sOutputFile={out_pdf}", in_pdf]
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
    except Exception as e:
        say(f"Ghostscript: сбой запуска — {e}")
        return False
    if not os.path.exists(out_pdf) or os.path.getsize(out_pdf) == 0:
        say("Ghostscript: не создал CMYK-файл — шаг пропущен.")
        if r.stderr.strip():
            say(r.stderr.strip()[:200])
        return False
    say(f"CMYK: {os.path.basename(out_pdf)}")
    return True
