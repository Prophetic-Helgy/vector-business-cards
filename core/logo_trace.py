# -*- coding: utf-8 -*-
"""Трассировка логотипа из растрового кропа в векторный SVG-path (OpenCV).

Вход — целый исходник + rect области логотипа в пикселях; выход — контур
(d) в координатах тесного кропа 0..W x 0..H + размеры w/h. Параметрами
управляются порог, точность сглаживания и минимальная площадь.
"""
import cv2
import numpy as np


def _to_gray(img):
    """BGR (H,W,3) / BGRA (H,W,4) / gray (H,W) -> (H,W) gray."""
    if img.ndim == 2:
        return img
    if img.shape[2] == 4:
        img = cv2.cvtColor(img, cv2.COLOR_BGRA2BGR)
    elif img.shape[2] != 3:
        raise ValueError("неподдерживаемый канал изображения")
    return cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)


def trace_logo(img, rect, eps=1.6, min_area=25, thresh=190):
    """img   — numpy BGR/BGRA/gray (целый исходник).
    rect    — (x0, y0, x1, y1) в пикселях исходника (область логотипа).
    eps     — точность аппроксимации контура (approxPolyDP); меньше = детальнее.
    min_area— мин. площадь контура, что сохранять.
    thresh  — порог: пиксели яркостью < thresh считаются «чернилом».
    Возвращает dict: d (SVG-path, 0..W x 0..H), w, h."""
    x0, y0, x1, y1 = (int(v) for v in rect)
    x0, y0 = max(0, x0), max(0, y0)
    x1, y1 = min(img.shape[1], x1), min(img.shape[0], y1)
    if x1 - x0 < 4 or y1 - y0 < 4:
        raise ValueError("область логотипа слишком мала")
    crop = img[y0:y1, x0:x1]
    gray = _to_gray(crop)
    _, mask = cv2.threshold(gray, thresh, 255, cv2.THRESH_BINARY_INV)
    ys, xs = np.where(mask > 0)
    if xs.size == 0:
        raise ValueError("в области логотипа нет тёмных пикселей (попробуйте другой порог)")
    bx0, by0 = int(xs.min()), int(ys.min())
    bx1, by1 = int(xs.max()), int(ys.max())
    pad = 6
    bx0 = max(bx0 - pad, 0)
    by0 = max(by0 - pad, 0)
    bx1 = min(bx1 + pad, mask.shape[1])
    by1 = min(by1 + pad, mask.shape[0])
    W, H = bx1 - bx0, by1 - by0
    contours, _ = cv2.findContours(mask, cv2.RETR_TREE, cv2.CHAIN_APPROX_SIMPLE)

    def subpath(c):
        p = cv2.approxPolyDP(c, eps, True).reshape(-1, 2) - np.array([bx0, by0])
        return "M" + " L".join(f"{x:.1f} {y:.1f}" for x, y in p) + "Z"

    subs = [subpath(c) for c in contours if cv2.contourArea(c) > min_area]
    if not subs:
        raise ValueError("нет контуров нужного размера (уменьшите min_area)")
    return {"d": " ".join(subs), "w": W, "h": H}
