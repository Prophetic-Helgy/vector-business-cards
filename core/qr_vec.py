# -*- coding: utf-8 -*-
"""Векторный QR-код: URL -> SVG-path тёмных модулей (segno).

Path строится в координатах «1 юнит = 1 модуль», от (0,0) до (N,N).
Уровень коррекции M (по умолчанию) оставляет запас под логотип в центре.

Заглушки «stub:<тег>» (обезличенный пример) — детерминированная псевдослучайная
матрица БЕЗ finder-паттернов: визуально похожа на QR, но не декодируется
(cv2.QRCodeDetector вернёт пусто) — буквально «нерабочая».
"""
import random
import zlib

import segno


def _stub_matrix(tag):
    """Детерминированная псевдослучайная матрица 25x25 (seed=crc32(тег), ~50% тёмных).

    Finder-паттернов нет — сканер QR не распознаёт. Форма как у реального QR v2.
    """
    rnd = random.Random(zlib.crc32(tag.encode("utf-8")))
    return [[rnd.random() < 0.5 for _ in range(25)] for _ in range(25)]


def _matrix_to_result(url, version, mods):
    N = len(mods)
    dark = 0
    parts = []
    for r in range(N):
        for c in range(N):
            if mods[r][c]:
                dark += 1
                parts.append(f"M{c} {r}h1v1h-1z")
    return {"url": url, "version": version, "N": N, "dark": dark, "d": "".join(parts)}


def build_qr(url, error="m"):
    """Возвращает dict: url, version, N (модулей на сторону), dark (кол-во), d (SVG-path).

    error — уровень коррекции: l/m/q/h. M переносит ~15% закрытия под центральную иконку.
    """
    if url is None or not str(url).strip():
        raise ValueError("пустой URL для QR")
    url = str(url).strip()
    if url.startswith("stub:"):  # заглушка обезличенного примера — не сканируется
        tag = url.split(":", 1)[1] or "stub"
        return _matrix_to_result(url, 2, _stub_matrix(tag))
    qr = segno.make(url, error=error)
    mods = [list(row) for row in qr.matrix]
    return _matrix_to_result(url, qr.version, mods)
