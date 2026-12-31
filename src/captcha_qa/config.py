"""QA Tester yapılandırması."""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
CONFIG_PATH = BASE_DIR / "config.json"


@dataclass
class QAConfig:
    """QA Tester yapılandırması."""

    # Ana anahtar: QA tester etkin mi?
    qa_enabled: bool = False

    # OCR ayarları
    ocr_mode: str = "onnx"  # onnx | win_ocr | hybrid
    min_confidence: float = 0.5
    det_limit_side_len: int = 736
    det_thresh: float = 0.3
    det_box_thresh: float = 0.5

    # Mouse ayarları (human-like hareketler için)
    mouse_jitter_px: float = 4.0
    mouse_min_delay: float = 0.35
    mouse_max_delay: float = 0.9
    mouse_speed_factor: float = 1.0

    # QA test türü önceliği (hangi test türlerinin çözüleceği)
    supported_test_types: list[str] = field(
        default_factory=lambda: ["sayi", "sekil", "sayma", "farkli", "kaydir", "cevir", "rakam_yaz", "islem"]
    )

    # Döndürme (oku yukarı çevir) testi
    rotate_step_deg: float = 15.0  # bir buton basışının çevirdiği açı (canlıda doğrulanır)
    rotate_tolerance_deg: float = 7.5  # ok bu kadar yakınsa "yukarı" sayılır
    rotate_max_presses: int = 14  # güvenlik sınırı

    # Başarı sonrası ve alarm eskalasyon davranışı
    resume_after_solve: bool = True  # Çözülünce oyuna otomatik devam et
    fallback_to_alarm: bool = True  # QA sabırlı denemelerden sonra çözemezse alarmı çal
    solve_max_attempts: int = 12  # Yeni soru geldiğinde alarmdan önce denenecek maksimum sayı
    alarm_after_sec: float = 60.0  # Modal bu süre boyunca çözülemeden açık kalırsa alarmı çal (sn)


def save_cfg(cfg: "QAConfig", path: str | Path) -> None:
    """QA config dosyasını kaydet."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(asdict(cfg), ensure_ascii=False, indent=2), encoding="utf-8")


def load_qa_config(path: str | Path = CONFIG_PATH) -> QAConfig:
    """QA config dosyasını yükle veya varsayılanları oluştur."""
    path = Path(path)
    if not path.exists():
        cfg = QAConfig()
        save_cfg(cfg, path)
        return cfg

    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        valid_fields = {f.name for f in QAConfig.__dataclass_fields__.values()}
        filtered = {k: v for k, v in raw.items() if k in valid_fields}
        cfg = QAConfig(**filtered)
        return cfg
    except Exception:
        return QAConfig()


def save_qa_config(cfg: QAConfig, path: Path = CONFIG_PATH) -> None:
    """QA config dosyasını kaydet."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(asdict(cfg), ensure_ascii=False, indent=2), encoding="utf-8")