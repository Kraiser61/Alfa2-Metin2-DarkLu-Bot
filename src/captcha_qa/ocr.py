"""OCR engine for QA Tester CAPTCHA solving.

RapidOCR (PP-OCRv6) ile görselden sayı tespiti yapar."""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from .config import load_qa_config

_NUMBER_RE = re.compile(r"\d+")


@dataclass(frozen=True)
class DetectedNumber:
    """Tespit edilen bir sayı ve tıklama hedefi."""

    value: int
    center_x: int
    center_y: int
    confidence: float
    box: tuple[int, int, int, int]  # sol, üst, sağ, alt
    raw_text: str

    def as_dict(self) -> dict:
        return {
            "value": self.value,
            "center": [self.center_x, self.center_y],
            "confidence": round(self.confidence, 4),
            "box": list(self.box),
            "raw_text": self.raw_text,
        }


def _box_to_xyxy(box) -> tuple[float, float, float, float]:
    """4 köşeli kutuyu (N,2) koordinatlardan sol-üst-sağ-alt'a çevirir."""
    pts = np.asarray(box, dtype=float).reshape(-1, 2)
    return (
        float(pts[:, 0].min()),
        float(pts[:, 1].min()),
        float(pts[:, 0].max()),
        float(pts[:, 1].max()),
    )


def _extract(result) -> list[tuple[tuple[float, float, float, float], str, float]]:
    """OCR sonucunu (kutu, metin, güven) listesine çevirir."""
    if result is None:
        return []

    boxes = getattr(result, "boxes", None)
    if boxes is not None:
        txts = getattr(result, "txts", None)
        scores = getattr(result, "scores", None)
        count = len(boxes)
        out = []
        for i in range(count):
            box = boxes[i]
            text = "" if txts is None else str(txts[i])
            score = 1.0 if scores is None else float(scores[i])
            out.append((_box_to_xyxy(box), text, score))
        return out

    # eski biçim: [[kutu, metin, güven], ...]
    out = []
    for entry in result or []:
        if not isinstance(entry, (list, tuple)) or len(entry) < 2:
            continue
        box = _box_to_xyxy(entry[0])
        if len(entry) >= 3 and isinstance(entry[1], str):
            out.append((box, entry[1], float(entry[2])))
        elif isinstance(entry[1], (list, tuple)) and len(entry[1]) >= 2:
            out.append((box, str(entry[1][0]), float(entry[1][1])))
    return out


def _dedupe(detected: list[DetectedNumber]) -> list[DetectedNumber]:
    """Aynı değer ve merkeze sahip tekrarları en yüksek güvenle tutar."""
    best: dict[tuple[int, int, int], DetectedNumber] = {}
    for item in detected:
        key = (item.value, item.center_x // 3, item.center_y // 3)
        current = best.get(key)
        if current is None or item.confidence > current.confidence:
            best[key] = item
    return sorted(best.values(), key=lambda d: (d.value, d.center_x, d.center_y))


def order_for_clicking(detected: list[DetectedNumber]) -> list[DetectedNumber]:
    """Tıklama sırası: küçükten büyüğe; eşit değerlerde soldan sağa."""
    return sorted(detected, key=lambda d: (d.value, d.center_x, d.center_y))


def recognize_from_path(
    image_path: str | Path,
    min_confidence: float = 0.5,
    engine_name: str = "rapidocr",
) -> list[DetectedNumber]:
    """Verilen dosya yolundan RapidOCR ile sayı tespiti."""
    from .ocr_engine import OCREngine

    engine = OCREngine.get_engine(engine_name, min_confidence)
    return engine.recognize_path(str(image_path))