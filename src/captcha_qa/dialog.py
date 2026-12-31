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

    u = max(0.5, min(w / 1920.0, h / 1032.0))
    gray = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2GRAY).astype(np.float32)

    cx = w / 2.0
    # Yatay kayma toleransı (~±60px) için daha kompakt orta şerit örnekle
    half = int(95 * u)
    x0 = int(max(0, cx - half))
    x1 = int(min(w, cx + half))
    if x1 - x0 < 60:
        return None
    seg = gray[:, x0:x1]
    row_mean = seg.mean(axis=1)
    row_std = seg.std(axis=1)
    row_frac = (seg > 42).mean(axis=1)

    border = (row_std <= 5.5) & (row_mean >= 48) & (row_mean <= 130) & (row_frac > 0.86)
    bottom_line = (row_std <= 5.5) & (row_mean >= 72) & (row_mean <= 130) & (row_frac > 0.86)

    rows = _groups_of(border)
    bottoms = _groups_of(bottom_line)

    min_gap = max(120, min(150, int(145 * u)))
    max_gap = min(int(h * 0.84), max(700, int(520 * u)))
    cands = []
    for by in bottoms:
        if by < int(h * 0.28) or by > int(h * 0.90):
            continue
        above = [r for r in rows if int(h * 0.04) <= r <= int(h * 0.60) and min_gap <= by - r <= max_gap]
        if not above:
            continue
        ty = max(above)  # en yakın üst çizgi
        inner = gray[ty + 6:by - 6, x0:x1]
        if inner.size == 0:
            continue
        dark_f = float((inner < 95).mean())
        bright_f = float((inner > 110).mean())
        if dark_f < 0.55 or bright_f < 0.008 or bright_f > 0.40:
            continue
        cands.append((ty, by, dark_f, bright_f))

    if not cands:
        return None

    # geometrik seçim: içi en koyu (parlak öğe oranı en düşük) aday
    ty, by, _dark_f, _bright_f = max(cands, key=lambda c: c[2] - c[3])
    y = max(0, ty - 2)
    box_h = by + 3 - y

    # DPI/çözünürlükten bağımsız gerçek genişliği dikey kenarlardan ölç
    half_scan = max(320, int(360 * u))
    sx0, sx1 = max(0, int(cx - half_scan)), min(w, int(cx + half_scan))
    band = gray[ty:by, sx0:sx1]
    gx = np.abs(cv2.Sobel(band, cv2.CV_32F, 1, 0, ksize=3))
    col_edge = (gx > 32.0).mean(axis=0)
    strong_cols = [sx0 + int(i) for i in np.flatnonzero(col_edge >= 0.55)]
    left_c = [c for c in strong_cols if c < cx - 80]
    right_c = [c for c in strong_cols if c > cx + 80]
    if left_c and right_c:
        x = min(left_c)
        box_w = max(right_c) - x + 1
        if not (175 <= box_w <= max(560, int(480 * u))):
            box_w = int(round(316 * u))
            x = int(round(cx - box_w / 2.0))
    else:
        box_w = int(round(316 * u))
        x = int(round(cx - box_w / 2.0))

    if box_w < 160 or box_h < 100 or x < 0 or x + box_w > w or y + box_h > h:
        return None
    ar = box_h / float(box_w)
    if ar < 0.52 or ar > 1.46:
        return None
    return (int(x), int(y), int(box_w), int(box_h))
