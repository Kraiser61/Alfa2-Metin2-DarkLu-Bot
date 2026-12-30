"""Test sonuçları raporlama modülü."""

from __future__ import annotations

import json
import time
from dataclasses import dataclass
from pathlib import Path
from datetime import datetime
from typing import Any

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont


@dataclass
class TestResult:
    """Tek bir testin sonucu."""

    image_path: str
    region: dict | None
    detected: list[Any]
    click_order: list[int]
    clicks: list[dict]
    dry_run: bool
    started_at: str
    duration_ms: int
    expected_order: list[int] | None = None

    @property
    def success(self) -> bool:
        """Testin başarılı olup olmadığını döndürür."""
        if self.dry_run:
            return True
        if self.expected_order is None:
            return len(self.clicks) > 0
        # Tahmin edilen sırayla beklenen sırayı karşılaştır
        actual = [c.get("label", c.get("value", 0)) for c in self.clicks]
        return actual == self.expected_order

    def save_json(self, path: Path | str) -> Path:
        """JSON raporu dosyasına kaydet."""
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)

        data = {
            "image_path": self.image_path,
            "region": self.region,
            "detected": [d.as_dict() if hasattr(d, "as_dict") else str(d)
                         for d in self.detected],
            "click_order": self.click_order,
            "clicks": self.clicks,
            "dry_run": self.dry_run,
            "started_at": self.started_at,
            "duration_ms": self.duration_ms,
            "expected_order": self.expected_order,
            "success": self.success,
        }
        path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        return path

    def annotate_image(self, source_path: Path | str) -> Path | None:
        """Görsele tespit kutları ve sıra numaraları ekle."""
        try:
            source = Image.open(source_path).convert("RGB")
            draw = ImageDraw.Draw(source)

            # Büyük font için dene, başarısız olursa küçük font
            fonts = []
            for fp in [
                r"C:\Windows\Fonts\arialbd.ttf",
                r"C:\Windows\Fonts\arial.ttf",
                ImageFont.load_default(),
            ]:
                try:
                    fonts.append(ImageFont.truetype(fp, 20))
                except Exception:
                    continue
            if not fonts:
                return None

            font = fonts[0]

            # Tespit edilenleri çiz
            for det in self.detected:
                if isinstance(det, dict):
                    box = det.get("box", det.get("bbox", (0, 0, 0, 0)))
                    val = det.get("value", det.get("label", "?"))
                else:
                    box = getattr(det, "box", (0, 0, 0, 0))
                    val = getattr(det, "label", getattr(det, "value", "?"))

                x0, y0, x1, y1 = box
                # Kutu çiz
                draw.rectangle([x0, y0, x1, y1], outline="green", width=2)
                # Sıra numarası yaz
                try:
                    draw.text((x0, y0 - 20), str(val),
                              fill="green", font=font)
                except Exception:
                    draw.text((x0, y0 - 20), str(val), fill="green")

            # İşaretlenen görseli kaydet
            out_path = path.parent / f"{path.stem}_isaretli{path.suffix}"
            source.save(out_path)
            return out_path
        except Exception as e:
            print(f"[uyarı] Görsel işaretlenemedi: {e}")
            return None


def print_summary(result: TestResult) -> None:
    """Konsol özeti yazdır."""
    header = "=" * 56
    print(header)
    print(
        f"  BOT KONTROL TESTI - QA RAPORU"
    )
    result_str = "GECTİ" if result.success else "KALDI"
    print(f"  Sonuç       : {result_str}")
    print(f"  Bulunan     : {len(result.detected)} öğe")
    print(f"  Tiklama sira: {result.click_order}")
    print(
        f"  Tiklama sayısı: {len(result.clicks)}"
    )
    if result.expected_order:
        print(f"  Beklenen    : {result.expected_order}")
    print("=" * 56)


def annotate(source_image: Image.Image, ordered_detections: list) -> Image.Image:
    """Görsele tespit kutları ve sıra numaraları ekle."""
    draw = ImageDraw.Draw(source_image)

    # Fontları yükle
    fonts = []
    for fp in [
        r"C:\Windows\Fonts\arialbd.ttf",
        r"C:\Windows\Fonts\arial.ttf",
        None,  # default
    ]:
        try:
            if fp:
                fonts.append(ImageFont.truetype(fp, 20))
            else:
                fonts.append(ImageFont.load_default())
        except Exception:
            continue
    if not fonts:
        return source_image
    font = fonts[0]

    # Tespit edilenleri çiz
    for i, det in enumerate(ordered_detections):
        if isinstance(det, dict):
            box = det.get("box", det.get("bbox", (0, 0, 0, 0)))
            val = det.get("value", det.get("label", str(i + 1)))
        else:
            # Detection objesi
            box = getattr(det, "box", (0, 0, 0, 0))
            val = getattr(det, "label", getattr(det, "value", str(i + 1)))

        x0, y0, x1, y1 = [int(v) for v in box]
        # Kutu çiz (yeşil)
        draw.rectangle([x0, y0, x1, y1], outline="green", width=2)
        # Sıra numarası ve değer yaz
        label_text = f"{i + 1}:{val}"
        try:
            draw.text((x0, y0 - 25), label_text,
                      fill="green", font=font)
        except Exception:
            draw.text((x0, y0 - 25), label_text, fill="green")

    return source_image