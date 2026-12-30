"""Ortadaki soru penceresinin (bot kontrol modalı) çerçevesini bulur.

`lululu_coz.find_dialog` algoritmasının numpy (BGR) sürümü. Tam ekran
karede (ör. 1920x1032) yatay merkezdeki pencerenin (x, y, w, h) kutusunu
döndürür. Pencere yüksekliği test tipine göre değişir (176..405 px),
bu yüzden sabit geometri yerine satır profili kullanılır:

  * çerçeve çizgisi: bant boyunca neredeyse sabit orta parlaklıkta satır
  * alt kenar: her temada parlak çizgi (gri ~101)
  * iç bölge koyu olmalı ama tamamen boş olmamalı (başlık/buton/parça içerir)
"""
from __future__ import annotations

import cv2
import numpy as np


def _groups_of(mask) -> list[int]:
    ys = [int(y) for y in range(len(mask)) if mask[y]]
    out: list[list[int]] = []
    for y in ys:
        if out and y - out[-1][-1] <= 2:
            out[-1].append(y)
        else:
            out.append([y])
    return [int(round(sum(g) / len(g))) for g in out]


def find_dialog_box(frame_bgr) -> tuple[int, int, int, int] | None:
    """Tam kare BGR görüntüdeki soru penceresini (x, y, w, h) olarak döndürür."""
    if frame_bgr is None or getattr(frame_bgr, "size", 0) == 0 or frame_bgr.ndim != 3:
        return None
    h, w = frame_bgr.shape[:2]
    if w < 640 or h < 400:
        return None

    s = w / 1920.0  # 1920 referans ölçek
    gray = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2GRAY).astype(np.float32)

    cx = w / 2.0
    half = int(130 * s)
    x0 = int(max(0, cx - half))
    x1 = int(min(w, cx + half))
    if x1 - x0 < 80:
        return None
    seg = gray[:, x0:x1]
    row_mean = seg.mean(axis=1)
    row_std = seg.std(axis=1)
    row_frac = (seg > 52).mean(axis=1)

    border = (row_std <= 3.5) & (row_mean >= 50) & (row_mean <= 112) & (row_frac > 0.90)
    bottom_line = (row_std <= 3.5) & (row_mean >= 99) & (row_mean <= 106) & (row_frac > 0.90)

    rows = _groups_of(border)
    bottoms = _groups_of(bottom_line)

    min_gap = int(150 * s)
    max_gap = int(480 * s)
    cands = []
    for by in bottoms:
        if by < int(h * 0.20) or by > int(h * 0.98):
            continue
        above = [r for r in rows if min_gap <= by - r <= max_gap]
        if not above:
            continue
        ty = max(above)  # en yakın üst çizgi
        inner = gray[ty + 6:by - 6, x0:x1]
        if inner.size == 0:
            continue
        dark_f = float((inner < 95).mean())
        bright_f = float((inner > 110).mean())
        if dark_f < 0.60 or bright_f < 0.008 or bright_f > 0.35:
            continue
        cands.append((ty, by, dark_f, bright_f))

    if not cands:
        return None

    # geometrik seçim: içi en koyu (parlak öğe oranı en düşük) aday
    ty, by, _dark_f, _bright_f = max(cands, key=lambda c: c[2] - c[3])
    box_w = int(round(310 * s))
    x = int(round(cx - box_w / 2.0))
    y = max(0, ty - 2)
    box_h = by + 3 - y
    if box_w < 200 or box_h < 100 or x < 0 or x + box_w > w or y + box_h > h:
        return None
    return (x, y, box_w, box_h)
