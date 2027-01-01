"""Bot-Control / Anti-Bot Verification Guard (QA-first; stop-and-alarm only as fallback).

Akış:
  1. Tespit: hızlı görsel modal kutusu + şablonlar + satır profili (soru penceresi) + arka plan
     Windows 11 Türkçe OCR (başlık, modal ve alt sistem sohbeti).
  2. QA Tester (captcha_qa): tespit edilen bot kontrol modalı kırpılır, `solve_auto` /
     `solve_math_expression` ile çözülür ve insan benzeri fare (`HumanMouse`) ile tıklanır.
     Çözüm sonrası modalın kapandığı doğrulanır; başarılıysa alarm çalmaz, oyun akışı sürer.
  3. Yedek (fallback): QA kapalıysa, test tipi bilinmiyorsa, çözüm başarısızsa veya pencere
     doğrulanamazsa eski davranış korunur: girdiler bırakılır, alarm çalar, ekran görüntüsü
     kaydedilir ve kullanıcının elle çözmesi beklenir (fallback_to_alarm).
  Boş soru penceresi (`soru_yok`) ve mağaza/çevrimdışı ekranlar (`test_degil`) alarm gerektirmez.
"""
from __future__ import annotations

import base64
import io
import json
import logging
import math
import random
import re
import struct
import subprocess
import threading
import time
import wave
import winsound
from datetime import datetime
from pathlib import Path
from typing import Callable, Optional

import cv2
import numpy as np

import os
import tempfile
import json
import logging

from PIL import Image
import cv2

from .config import ALERTS_DIR, AppConfig, BASE_DIR, BOT_CHECK_TEMPLATES_DIR

# QA modüllerini isteğe bağlı yükle (missing package'lar için)
_qa_imports_ok = False
_qa_import_error = ""
try:
    from .captcha_qa import QAConfig, load_qa_config
    from .captcha_qa.solvers import (
        solve_auto,
        _arrow_angle,
        _rotate_buttons,
        classify_test_type,
        detect_undo_state,
        extract_title,
        find_confirm_button,
        find_keypad,
        find_order_badges,
        _read_input_box_digits,
    )
    from .captcha_qa.math_expr import solve_math_expression, find_modal_box
    from .captcha_qa.dialog import find_dialog_box
    from .captcha_qa.ocr_engine import OCREngine
    from .captcha_qa.mouse import HumanMouse
    _qa_imports_ok = True
except Exception as _qa_exc:  # ImportError veya eksik paket
    _qa_import_error = str(_qa_exc)

logger = logging.getLogger("alfa2_vision")

_TR_FOLD = str.maketrans({
    "ç": "c",
    "Ç": "c",
    "ğ": "g",
    "Ğ": "g",
    "ı": "i",
    "İ": "i",
    "I": "i",
    "ö": "o",
    "Ö": "o",
    "ş": "s",
    "Ş": "s",
    "ü": "u",
    "Ü": "u",
})


def normalize_tr(text: str) -> str:
    return " ".join(text.translate(_TR_FOLD).lower().split())


_MONSTER_NAME_TOKENS: tuple[str, ...] = (
    "domuz",
    "yaban",
    "yabani",
    "ayi",
    "kaplan",
    "kurt",
    "okcu",
    "asker",
    "general",
    "kopek",
    "ordek",
    "maymun",
    "orumcek",
    "akrep",
    "yilan",
    "haydut",
    "buyucu",
    "muhafiz",
    "sovalye",
    "savasci",
    "dev ",
    "gulyabani",
    "iskelet",
    "kahverengi",
    "beyaz ",
    "kirmizi",
    "lanetli",
    "lanehi",
    "vahsi",
    "guclu",
    "cilgin",
    "boz ",
    "tigris",
    "lykos",
    "bera",
    "scrofa",
    "chuong",
    "mahon",
    "jinhee",
    "eunjung",
    "serang",
    "mijung",
    "goopae",
    "siyah ruzgar",
    "yeminli",
    "piyade",
    "usak",
    "deli",
    "deh",
    "oku",
    "olcu",
    "setaou",
    "golem",
    "yeti",
    "mistik",
    "avci",
    "komutan",
    "lider",
    "zombi",
    "kurbaga",
    "ac ",
    "hastal",
    "hastalik",
    "hastalikli",
    "kizgin",
    "kagin",
    "kngin",
    "mizrak",
    "buz ",
    "buzul",
    "buyulu buz",
    "arslan",
    "bocek",
    "bocegi",
    "buz adam",
    "iskence",
    "cellat",
    "kibirli",
    "albay",
    "nisanci",
    "dokuz kuyruk",
    "katil balina",
    "balina",
    "acimasiz",
    "hayalet",
    "agac",
    "sogut",
    "koku",
    "orman perisi",
    "peri",
    "kotu agac",
    "dev hayalet",
)

_METIN_NAME_STEMS: tuple[str, ...] = (
    "metin",
    "metni",
    "metini",
    "metir",
    "metih",
    "mebni",
    "melin",
    "mctin",
    "mebn",
    "meon",
    "metn",
    "mdini",
    "mdin",
    "mani",
    "moni",
    "tasi",
    "savas",
    "dovus",
    "hirs",
    "siyah",
    "siydi",
    "karanlik",
    "karaahk",
    "karaa",
    "kiskanclik",
    "kiskanchk",
    "kiskan",
    "golge",
    "dayaniklilik",
    "dayanik",
    "seytan",
    "seyon",
    "seybn",
    "olum",
    "katil",
    "pung",
    "maan",
    "tuyoung",
    "tu young",
    "young",
    "jeon",
    "jeon un",
    "jeonun",
)


def classify_target_panel_name(raw_text: str) -> str:
    """Classify top-center target panel OCR text as METIN, NON_METIN, or UNKNOWN (blacklist-first)."""
    if not raw_text:
        return "UNKNOWN"
    # Strip any trailing '%XX.X' percentage text picked up on wider crops
    cleaned = re.sub(r"\s*%\s*\d+[\d.,]*\s*$", "", raw_text)
    cleaned = re.sub(r"[•·]+", "", cleaned)
    cleaned = cleaned.replace(".", " ")
    norm = normalize_tr(cleaned)
    if not norm:
        return "UNKNOWN"

    # Explicit monster blacklist first (prevents 'Siyah Ayı', 'Lanetli Ayı', 'Kızgın Hastal. Mızrakçı', etc.)
    padded = f" {norm} "
    has_strong_metin = any(
        tok in norm for tok in ("metin", "metni", "metini", "metir", "metih", "mdini", "mebni", "mebn", "meon")
    )
    if not has_strong_metin:
        for mtok in _MONSTER_NAME_TOKENS:
            if mtok in padded:
                return "NON_METIN"

    # Fuzzy Metin stems (handles real Alfa2 WinRT OCR glitches)
    for tok in _METIN_NAME_STEMS:
        if tok in norm:
            return "METIN"
    words = set(re.split(r"[^a-z]+", norm))
    if words & {"sav", "say", "ruh", "siy"}:
        return "METIN"

    # Default safely to UNKNOWN (never false-reject garbled Metin stones!)
    return "UNKNOWN"


def parse_target_panel_hp_pct(raw_text: str) -> Optional[float]:
    """Parse target HP percentage from Alfa2 OCR text (prefers trailing match, handles '96100.0' glitch)."""
    if not raw_text:
        return None
    # Match trailing '%XX.X' or WinRT's '% -> 96' glitch (e.g. '96100.0', '9690.0'); ignore leading 'Lv.35 -> %35'
    cleaned = raw_text.strip()
    trailing_matches: list[float] = []
    for pat in (
        r"(?:^|\s)%\s*(\d{1,3}[.,]\d+)",
        r"(?:^|\s)(\d{1,3}[.,]\d+)\s*%",
        r"(?:^|\s)96(100[.,]0|[1-9]?\d[.,]\d)\b",
    ):
        for m in re.finditer(pat, cleaned):
            # Ignore 'Lv.35' misread as '%35' when followed by text and no decimal
            try:
                val = float(m.group(1).replace(",", "."))
                if 0.0 <= val <= 100.0:
                    trailing_matches.append(val)
            except ValueError:
                continue
    if trailing_matches:
        return trailing_matches[-1]
    # Strict integer fallback ONLY if positioned near end of string
    m_end = re.search(r"%\s*(\d{1,3})\s*$", cleaned)
    if m_end:
        try:
            val = float(m_end.group(1))
            if 0.0 <= val <= 100.0:
                return val
        except ValueError:
            pass
    return None


def build_alarm_wav_bytes() -> bytes:
    """Synthesize a loud in-memory 44.1 kHz 16-bit mono dual-tone siren (1050 / 1620 / 1050 Hz)."""
    sample_rate = 44100
    segments = [
        (1050.0, 0.24),
        (0.0, 0.04),
        (1620.0, 0.26),
        (0.0, 0.04),
        (1050.0, 0.24),
    ]
    frames = bytearray()
    for freq, dur in segments:
        n_samples = int(round(sample_rate * dur))
        if freq <= 0.0:
            frames.extend(b"\x00\x00" * n_samples)
            continue
        fade = min(n_samples // 6, int(sample_rate * 0.012))
        for i in range(n_samples):
            env = 1.0
            if fade > 0:
                if i < fade:
                    env = i / fade
                elif i >= n_samples - fade:
                    env = (n_samples - 1 - i) / fade
            val = int(round(29000.0 * env * math.sin(2.0 * math.pi * freq * (i / sample_rate))))
            frames.extend(struct.pack("<h", max(-32767, min(32767, val))))

    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(bytes(frames))
    return buf.getvalue()


class WindowsOcrClient:
    """Persistent subprocess wrapper around tools/win_ocr_worker.ps1 (Windows 11 native tr OCR)."""

    def __init__(self) -> None:
        self._proc: Optional[subprocess.Popen[str]] = None
        self._lock = threading.RLock()
        self._ready = False
        self.lang = ""
        self._worker_script = BASE_DIR / "tools" / "win_ocr_worker.ps1"
        self._next_start_retry_ts: float = 0.0
        self._warned_unavailable: bool = False

    def start(self) -> bool:
        with self._lock:
            if self._proc is not None and self._proc.poll() is None:
                return self._ready
            now = time.time()
            if now < self._next_start_retry_ts:
                return False
            if not self._worker_script.exists():
                self._next_start_retry_ts = now + 120.0
                if not self._warned_unavailable:
                    self._warned_unavailable = True
                    logger.warning("Windows OCR worker script missing: %s", self._worker_script)
                return False
            creation_flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
            try:
                self._proc = subprocess.Popen(
                    [
                        "powershell.exe",
                        "-NoProfile",
                        "-ExecutionPolicy",
                        "Bypass",
                        "-File",
                        str(self._worker_script),
                    ],
                    stdin=subprocess.PIPE,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.DEVNULL,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    bufsize=1,
                    creationflags=creation_flags,
                )
                ready_line = self._proc.stdout.readline() if self._proc.stdout else ""
                if ready_line:
                    info = json.loads(ready_line.strip())
                    self._ready = bool(info.get("ready", False))
                    self.lang = str(info.get("lang", ""))
                else:
                    self._ready = False
            except Exception as exc:
                self._ready = False
                if not self._warned_unavailable:
                    self._warned_unavailable = True
                    logger.warning("Windows OCR startup failed: %s", exc)
            if not self._ready:
                self._next_start_retry_ts = time.time() + 120.0
                if self._proc is not None:
                    try:
                        self._proc.kill()
                    except Exception:
                        pass
                    self._proc = None
                if not self._warned_unavailable:
                    self._warned_unavailable = True
                    logger.warning("Windows OCR engine unavailable; backing off retries for 120s.")
            return self._ready

    def _send_line(self, payload: str) -> str:
        with self._lock:
            if self._proc is None or self._proc.poll() is not None:
                if not self.start():
                    return ""
            if not self._ready or not self._proc or not self._proc.stdin or not self._proc.stdout:
                return ""
            try:
                self._proc.stdin.write(payload + "\n")
                self._proc.stdin.flush()
                line = self._proc.stdout.readline()
                if not line:
                    self._ready = False
                    return ""
                data = json.loads(line.strip())
                return str(data.get("text", "")) if data.get("ok") else ""
            except Exception:
                self._ready = False
                return ""

    def read_image_bgr(self, img_bgr: np.ndarray) -> str:
        """Zero-disk lossless PNG-in-memory OCR via persistent WinRT worker."""
        if img_bgr is None or img_bgr.size == 0:
            return ""
        ok, buf = cv2.imencode(".png", img_bgr, [cv2.IMWRITE_PNG_COMPRESSION, 1])
        if not ok or buf is None:
            return ""
        b64 = base64.b64encode(buf.tobytes()).decode("ascii")
        return self._send_line("B64:" + b64)

    def close(self) -> None:
        with self._lock:
            if self._proc is not None and self._proc.poll() is None:
                try:
                    if self._proc.stdin:
                        self._proc.stdin.write("EXIT\n")
                        self._proc.stdin.flush()
                    self._proc.wait(timeout=2.0)
                except Exception:
                    try:
                        self._proc.kill()
                    except Exception:
                        pass
            self._proc = None
            self._ready = False


class BotCheckGuard:
    """Two-layer passive watcher: fast OpenCV templates + background Windows 11 Turkish OCR."""

    def __init__(self, config: AppConfig) -> None:
        self.config = config
        self._ocr = WindowsOcrClient()
        # Separate lazy OCR worker for small target-name crops so background captcha OCR never blocks main loop
        self._target_ocr = WindowsOcrClient()
        self._templates: list[tuple[str, np.ndarray]] = []
        self._target_ocr_lock = threading.Lock()
        self._on_alarm: Optional[Callable[[], None]] = None

        self._lock = threading.RLock()
        self.triggered: bool = False
        self.trigger_reason: str = ""
        self.last_alert_image: Optional[Path] = None
        self.last_ocr_text: str = ""

        self._alarm_active = threading.Event()
        self._alarm_thread: Optional[threading.Thread] = None
        self._snooze_until_ts: float = 0.0
        self._chat_snooze_until_ts: float = 0.0
        self._check_gen: int = 0
        self._alarm_wav: bytes = build_alarm_wav_bytes()

        self._ocr_busy = False
        self._last_ocr_ts = 0.0

        # QA entegrasyonu için çalışma zamanı durumu
        self._pending_reason = None          # arka plan OCR'ından ana iş parçacığına
        self._qa_lock = threading.Lock()
        self._target_hwnd: Optional[int] = None
        self._frame_origin: tuple[int, int] = (0, 0)
        self._input_releaser: Optional[Callable[[], None]] = None
        self._event_logger: Optional[Callable[[str], None]] = None
        self._on_qa_solved: Optional[Callable[[str, int], None]] = None
        self._qa_last_attempt_ts: float = 0.0
        self._qa_solved_count: int = 0
        self._qa_retry_after_ts: float = 0.0
        self._qa_fg_fail_count: int = 0
        self._qa_last_frame: Optional[np.ndarray] = None
        self.qa_active_status: str = ""  # Arayüz bilgi bandı için canlı QA çözüm durumu
        try:
            from .window_capture import WindowCapture
            self._qa_capture = WindowCapture()
        except Exception:
            self._qa_capture = None

        self.reload_templates()

    def set_target_hwnd(self, hwnd: Optional[int]) -> None:
        self._target_hwnd = hwnd

    def set_input_releaser(self, callback: Optional[Callable[[], None]]) -> None:
        self._input_releaser = callback

    def set_event_logger(self, callback: Optional[Callable[[str], None]]) -> None:
        """Attach a callback (e.g. BotEngine._dbg_bot) to show simple Turkish QA actions in the Live Debugger."""
        self._event_logger = callback

    def set_on_qa_solved(self, callback: Optional[Callable[[str, int], None]]) -> None:
        """Attach a callback invoked as callback(test_type, attempts) whenever QA solves a bot check."""
        self._on_qa_solved = callback

    def _record_qa_solved(self, ttype: str, attempts: int, context: str = "çözüldü ve doğrulandı") -> None:
        self._qa_clear_trigger(snooze_sec=0.35, chat_snooze_sec=60.0)
        self._qa_solved_count += 1
        logger.info(
            "QA tester: bot kontrolü (%s) %s (deneme=%d; toplam=%d); alarm iptal",
            ttype, context, attempts, self._qa_solved_count,
        )
        self._emit_qa_event(
            f"Bot kontrol çözüldü ({self._qa_type_label(ttype)}, {attempts}. deneme) -> devam ediliyor"
        )
        cb = self._on_qa_solved
        if cb is not None:
            try:
                cb(str(ttype or ""), int(attempts))
            except Exception:
                pass

    def _emit_qa_event(self, msg: str) -> None:
        cb = self._event_logger
        if cb is not None:
            try:
                cb(msg)
            except Exception:
                pass

    @property
    def is_alarm_ringing(self) -> bool:
        return self._alarm_active.is_set()

    def set_on_alarm(self, callback: Optional[Callable[[], None]]) -> None:
        with self._lock:
            self._on_alarm = callback

    def reload_templates(self) -> int:
        BOT_CHECK_TEMPLATES_DIR.mkdir(parents=True, exist_ok=True)
        loaded: list[tuple[str, np.ndarray]] = []
        for p in sorted(BOT_CHECK_TEMPLATES_DIR.glob("*.png")):
            try:
                buf = np.fromfile(str(p), dtype=np.uint8)
                img = cv2.imdecode(buf, cv2.IMREAD_GRAYSCALE) if buf.size > 0 else None
            except Exception:
                img = None
            if img is not None and img.size > 0 and img.shape[0] >= 8 and img.shape[1] >= 8:
                loaded.append((p.name, img))
        with self._lock:
            self._templates = loaded
        return len(loaded)

    def _normalized_keywords(self) -> list[str]:
        return [normalize_tr(k) for k in self.config.bot_check_keywords if k.strip()]

    def _match_text(self, raw_text: str) -> Optional[str]:
        norm = normalize_tr((raw_text or "").replace(".", " "))
        if not norm:
            return None
        for kw in self._normalized_keywords():
            if kw and kw in norm:
                return f"OCR anahtar kelime: '{kw}'"
        # Context-paired shape/color verification prompt check (prevents false alarms on bare words like 'kare')
        tokens = [t for t in re.split(r"[^a-z0-9]+", norm) if t]
        words = set(tokens)
        action_or_prompt = bool(
            words
            & {
                "tikla", "tiklayin", "tiklayiniz", "sec", "secin", "seciniz",
                "kac", "tane", "adet", "sirayla", "kontrol", "dogrulama", "soruyu", "cevapla",
            }
        )
        color_words = {"yesil", "kirmizi", "mavi", "sari", "mor", "turuncu", "pembe", "beyaz", "siyah"}
        shape_words = {
            "ucgen", "ucgene", "kare", "kareye", "daire", "daireye",
            "cember", "cembere", "yildiz", "yildiza", "besgen", "besgene",
            "altigen", "altigene", "dikdortgen", "dikdortgene", "sekil", "sekle",
        }
        # Trigger if a shape word appears right near a color (<=2 tokens apart) OR paired with an action/prompt word
        for idx, tok in enumerate(tokens):
            if tok in shape_words:
                window = set(tokens[max(0, idx - 2) : min(len(tokens), idx + 3)])
                if (window & color_words) or action_or_prompt:
                    return f"OCR şekil/renk doğrulama: '{tok}'"
        color_hit = next((w for w in color_words if w in words), None)
        if color_hit and any(w in words for w in ("tikla", "tiklayin", "tiklayiniz", "sec", "secin", "butona")):
            return f"OCR renk doğrulama: '{color_hit}'"
        secondary_hits = [w for w in ("tikla", "resim", "rakam", "sekil", "sayiyi", "yaziniz") if w in words]
        if len(secondary_hits) >= 2:
            return f"OCR doğrulama ifadesi: {', '.join(secondary_hits)}"
        # Dalgalı arka plan üstünde WinRT OCR'ın tipik 1-2 harf bozmaları için bağlamlı eşleşme
        if ("sonucunu" in norm or "onucunu" in norm) and any(w in norm for w in ("yaz", "yat", "yal", "islem", "isl")):
            return "OCR doğrulama ifadesi: 'sonucunu'"
        if "esyadan" in norm and any(w in norm for w in ("kac", "tane", "tine", "adet", "var")):
            return "OCR doğrulama ifadesi: 'esyadan kac'"
        if any(w in norm for w in ("resimdeki", "resim deki", "pesimdeki")) and any(w in norm for w in ("yaz", "rakam", "yat", "yal")):
            return "OCR doğrulama ifadesi: 'resimdeki yaz'"
        if ("ucukt" in norm or "buyug" in norm) and any(w in norm for w in ("buy", "kuc", "rakam", "yanlis", "tikla")):
            return "OCR doğrulama ifadesi: 'kucukten/buyuge'"
        return None

    def _check_alfa2_modal_box(self, frame_bgr: np.ndarray) -> Optional[str]:
        """Fast visual detector for ALL Alfa2 verification modal sizes, maps (Sohan & Kizil Orman), & monitor DPIs.

        Kısa/orta (230..275px) ve uzun tuş takımlı (405..410px) tüm modalları
        hem %100..%175 Windows DPI hem 720p..4K çözünürlüklerde en-boy oranı
        (0.55..1.42) ile ölçekten bağımsız algılar; kapatılabilir [X] pencereleri
        ve standart büyük panelleri (örn. OYUN PENCERESİ 364x534) eler.
        """
        if frame_bgr is None or frame_bgr.size == 0 or frame_bgr.ndim != 3:
            return None
        h, w = frame_bgr.shape[:2]
        if w < 640 or h < 400:
            return None
        u = max(0.5, min(w / 1920.0, h / 1032.0))

        box_xyxy = None
        if _qa_imports_ok:
            try:
                box_xyxy = find_modal_box(frame_bgr)
            except Exception:
                box_xyxy = None
        if box_xyxy is None:
            return None

        x0, y0, x1, y1 = box_xyxy
        box_w = x1 - x0
        box_h = y1 - y0
        min_bw = max(185, min(230, int(220 * u)))
        max_bw = min(int(w * 0.70), max(540, int(460 * u)))
        min_bh = max(130, min(155, int(150 * u)))
        max_bh = min(int(h * 0.82), max(720, int(560 * u)))
        if not (min_bw <= box_w <= max_bw and min_bh <= box_h <= max_bh):
            return None
        ar = box_h / float(max(1, box_w))
        if not (0.55 <= ar <= 1.42):
            return None

        # Kapatılabilir standart oyun içi pencereleri (sağ üstte parlak [X] ikonu) modalın kendi ölçeğiyle ele
        s_modal = max(0.65, min(2.0, box_w / 316.0))
        xy1, xy2 = max(0, y0 + int(4 * s_modal)), min(h, y0 + int(24 * s_modal))
        xx1, xx2 = max(0, x1 - int(24 * s_modal)), min(w, x1 - int(4 * s_modal))
        if xy2 > xy1 and xx2 > xx1:
            x_btn_bgr = frame_bgr[xy1:xy2, xx1:xx2]
            x_btn_gray = cv2.cvtColor(x_btn_bgr, cv2.COLOR_BGR2GRAY)
            xb_mean = float(np.mean(x_btn_bgr))
            xb_hi = float(np.mean(x_btn_gray > 130))
            if xb_mean >= 55.0 and xb_hi >= 0.12:
                return None

        # Tespit edilen kutunun gerçek iç alanında koyu/düşük-doygunluk doğrulaması
        pad_x = max(8, int(box_w * 0.08))
        pad_y = max(8, int(box_h * 0.08))
        ix1, ix2 = max(0, x0 + pad_x), min(w, x1 - pad_x)
        iy1, iy2 = max(0, y0 + pad_y), min(h, y1 - pad_y)
        if ix2 <= ix1 or iy2 <= iy1:
            return None
        hsv = cv2.cvtColor(frame_bgr[iy1:iy2, ix1:ix2], cv2.COLOR_BGR2HSV)
        dark_lowsat = float(np.mean((hsv[:, :, 2] < 60) & (hsv[:, :, 1] < 95)))
        if dark_lowsat < 0.08:
            return None

        return f"Görsel doğrulama penceresi algılandı ({box_w}x{box_h}, koyu={dark_lowsat:.2f})"

    def _check_templates(self, frame_bgr: np.ndarray) -> Optional[str]:
        with self._lock:
            templates = list(self._templates)
        if not templates:
            return None
        gray = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2GRAY)
        fh, fw = gray.shape[:2]
        for name, tmpl in templates:
            th, tw = tmpl.shape[:2]
            if th >= fh or tw >= fw:
                continue
            res = cv2.matchTemplate(gray, tmpl, cv2.TM_CCOEFF_NORMED)
            _, max_val, _, _ = cv2.minMaxLoc(res)
            if max_val >= 0.83:
                return f"Şablon eşleşmesi: '{name}' ({max_val:.2f})"
        return None

    def _check_dialog_box(self, frame_bgr: np.ndarray) -> Optional[str]:
        """Satır profiliyle soru penceresini bulur ve başlık bandını OCR ile doğrular."""
        try:
            box = self._qa_find_dialog_box(frame_bgr)
        except Exception:
            box = None
        if box is None:
            return None
        x, y, w, h = box
        if w < 150 or h < 100:
            return None
        title_y0 = y + int(h * 0.01)
        title_y1 = y + max(22, int(h * 0.14))
        title_x0 = x + int(w * 0.08)
        title_x1 = x + int(w * 0.92)
        crop = frame_bgr[max(0, title_y0):min(frame_bgr.shape[0], title_y1),
                         max(0, title_x0):min(frame_bgr.shape[1], title_x1)]
        if crop.size == 0:
            return None
        up = cv2.resize(crop, None, fx=2.5, fy=2.5, interpolation=cv2.INTER_CUBIC)
        try:
            title = self._ocr.read_image_bgr(up)
        except Exception:
            return None
        m = self._match_text(title)
        if m:
            self.last_ocr_text = title
            return f"Soru penceresi (kutu={w}x{h}, başlık='{title.strip()[:60]}')"
        return None

    def _extract_ocr_crop(self, frame_bgr: np.ndarray) -> np.ndarray:
        h, w = frame_bgr.shape[:2]
        # Focused center modal region (strictly above bottom global chat at y=84%..96%)
        x1, x2 = int(w * 0.18), int(w * 0.82)
        y1, y2 = int(h * 0.12), int(h * 0.74)
        crop = frame_bgr[y1:y2, x1:x2] if (x2 - x1 > 100 and y2 - y1 > 100) else frame_bgr
        if crop.shape[1] > 1000:
            scale = 1000.0 / crop.shape[1]
            crop = cv2.resize(crop, (1000, max(1, int(crop.shape[0] * scale))), interpolation=cv2.INTER_AREA)
        return crop

    def ocr_small_crop(self, crop_bgr: np.ndarray) -> str:
        """Thread-safe zero-disk OCR on a small UI crop using a dedicated lazy WinRT worker."""
        if crop_bgr is None or crop_bgr.size == 0:
            return ""
        with self._target_ocr_lock:
            return self._target_ocr.read_image_bgr(crop_bgr)

    def _run_ocr_on_frame(self, frame_bgr: np.ndarray, skip_chat: bool = False) -> Optional[str]:
        h, w = frame_bgr.shape[:2]

        # 1. Başlık bandı OCR: önce tespit edilen modal kutusunun tam üst şeridini (hem uzun 408px hem kısa 232px modallar),
        # kutu bulunamazsa uzun + kısa modal başlık yüksekliklerinin tamamını kapsayan merkezi bantları 2x-2.5x büyüterek oku.
        title_text = ""
        if w >= 640 and h >= 400:
            u = max(0.5, min(w / 1920.0, h / 1032.0))
            cx, cy = w // 2, h // 2
            title_strips: list[tuple[int, int, int, int, float]] = []
            try:
                dlg_box = self._qa_find_dialog_box(frame_bgr)
            except Exception:
                dlg_box = None
            if dlg_box is not None:
                bx, by, bw, bh = dlg_box
                th = max(26, min(58, int(bh * 0.16)))
                title_strips.append((
                    max(0, bx + int(bw * 0.04)),
                    max(0, by + 2),
                    min(w, bx + int(bw * 0.96)),
                    min(h, by + th),
                    2.5,
                ))
            else:
                # Uzun modallar (islem/rakam_yaz/sayma: y0~185..235) + kısa/orta modallar (farkli/cevir/sayi: y0~253..310)
                title_strips.append((
                    max(0, int(cx - 190 * u)),
                    max(0, int(cy - 345 * u)),
                    min(w, int(cx + 190 * u)),
                    min(h, int(cy - 240 * u)),
                    2.0,
                ))
                title_strips.append((
                    max(0, int(cx - 190 * u)),
                    max(0, int(cy - 265 * u)),
                    min(w, int(cx + 190 * u)),
                    min(h, int(cy - 165 * u)),
                    2.0,
                ))
            parts: list[str] = []
            for tx1, ty1, tx2, ty2, scale in title_strips:
                if (tx2 - tx1) >= 60 and (ty2 - ty1) >= 18:
                    t_crop = frame_bgr[ty1:ty2, tx1:tx2]
                    t_up = cv2.resize(t_crop, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
                    txt = self._ocr.read_image_bgr(t_up)
                    if txt:
                        parts.append(txt)
                        t_match = self._match_text(txt)
                        if t_match:
                            self.last_ocr_text = txt
                            return t_match
            title_text = " | ".join(parts)

        # 2. Full centered modal region OCR
        crop = self._extract_ocr_crop(frame_bgr)
        text = self._ocr.read_image_bgr(crop)
        self.last_ocr_text = f"{title_text} | {text}".strip(" |") if title_text else text
        match = self._match_text(text)
        if match:
            return match

        # 3. Bottom system-chat notification line for bot-check warnings (widened to 0.84..0.97)
        if not skip_chat and h >= 300 and w >= 500:
            sy1, sy2 = int(h * 0.84), int(h * 0.97)
            sx1, sx2 = int(w * 0.30), int(w * 0.72)
            chat_crop = frame_bgr[sy1:sy2, sx1:sx2]
            if chat_crop.size > 0:
                chat_text = self._ocr.read_image_bgr(chat_crop)
                chat_norm = normalize_tr(chat_text)
                for phrase in (
                    "soruyu cevaplayana kadar",
                    "canavarlara vuramazsin",
                    "bir suredir canavar kesiyorsun",
                    "soruyu 5 dakika",
                    "oyundan atilirsin",
                ):
                    if phrase in chat_norm:
                        self.last_ocr_text = f"{self.last_ocr_text} | {chat_text}".strip(" |")
                        return f"Sistem mesajı (bot kontrol): '{phrase}'"
        return None

    def is_modal_still_present(self, frame_bgr: np.ndarray) -> bool:
        """Passive read-only check used during PAUSED_ALARM to detect when the user has manually solved/closed the dialog."""
        if frame_bgr is None or frame_bgr.size == 0:
            return False
        if self._check_alfa2_modal_box(frame_bgr) is not None:
            return True
        if self._check_templates(frame_bgr) is not None:
            return True
        return False

    _MAX_ALERT_CAPTURES = 20
    _PROTECTED_ALERT_FILES = frozenset({
        "alarm_20261217_200523.png",
        "alarm_20261217_204946.png",
        "alarm_20261219_033358.png",
        "alarm_20261219_034629.png",
        "alarm_20261219_140724.png",
        "alarm_20261219_171050.png",
        "alarm_20261219_182416.png",
        "alarm_20261219_184736.png",
        "alarm_20261219_213921.png",
        "alarm_20261219_213939.png",
        "alarm_20261219_221952.png",
        "alarm_20261225_013407.png",
        "alarm_20261225_015410.png",
        "alarm_20261226_010412.png",
        "alarm_20261226_163741.png",
        "alarm_20261226_170733.png",
        "alarm_20261226_203748.png",
        "alarm_20261227_205931.png",
    })

    @classmethod
    def prune_alert_captures(cls, max_keep: int = _MAX_ALERT_CAPTURES) -> int:
        """Keep at most max_keep newest non-reference alarm PNGs in captures/alerts/ (FIFO)."""
        if not ALERTS_DIR.exists():
            return 0
        non_ref = [
            p for p in ALERTS_DIR.glob("alarm_*.png")
            if p.name not in cls._PROTECTED_ALERT_FILES
        ]
        if len(non_ref) <= max_keep:
            return 0
        non_ref.sort(key=lambda p: p.stat().st_mtime, reverse=True)
        removed = 0
        for old_p in non_ref[max_keep:]:
            try:
                old_p.unlink(missing_ok=True)
                removed += 1
            except Exception:
                pass
        return removed

    def _raise_alarm(self, reason: str, frame_bgr: np.ndarray, silent: bool = False) -> None:
        ALERTS_DIR.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        alert_path = ALERTS_DIR / f"alarm_{stamp}.png"
        try:
            ok, encoded = cv2.imencode(alert_path.suffix or ".png", frame_bgr)
            if ok:
                encoded.tofile(str(alert_path))
                self.prune_alert_captures(self._MAX_ALERT_CAPTURES)
            else:
                alert_path = None
        except Exception:
            alert_path = None
        with self._lock:
            self.triggered = True
            self.trigger_reason = reason
            self.last_alert_image = alert_path
            cb = self._on_alarm
        if cb is not None:
            try:
                cb()
            except Exception:
                pass
        if not silent and self.config.alarm_sound_enabled:
            self.start_sound_alarm()

    # ------------------------------------------------------------------
    # QA Tester: bot kontrol modalını otomatik çözme
    # ------------------------------------------------------------------

    _QA_SOLVABLE_TYPES = ("sayi", "sekil", "sayma", "farkli", "kaydir", "cevir", "rakam_yaz", "islem")
    _QA_TYPE_LABELS = {
        "sayi": "Sayı sıralama",
        "sekil": "Şekil tıklama",
        "sayma": "Eşya sayma",
        "farkli": "Farklı eşya",
        "kaydir": "Parça kaydırma",
        "cevir": "Ok çevirme",
        "rakam_yaz": "Rakam yazma",
        "islem": "Matematik işlemi",
    }

    @classmethod
    def _qa_type_label(cls, ttype: str) -> str:
        return cls._QA_TYPE_LABELS.get(str(ttype or "").strip().lower(), str(ttype or "Bilinmeyen"))

    def qa_engine_summary(self) -> str:
        """Non-blocking summary of currently loaded QA OCR engine (never forces cold init)."""
        if not _qa_imports_ok:
            return "QA Eksik"
        inst = getattr(OCREngine, "_instance", None)
        if inst is None:
            return "OCR Beklemede"
        if inst.kind == "rapidocr":
            return "RapidOCR (GPU)" if inst.using_cuda else "RapidOCR (CPU)"
        if inst.kind == "winocr":
            return "WinOCR (RapidOCR Eksik!)"
        return "OCR Yok"

    def _qa_find_dialog_box(self, frame_bgr: np.ndarray) -> Optional[tuple[int, int, int, int]]:
        """Tam karede soru penceresini (x, y, w, h) bulur (math_expr + satır profili)."""
        try:
            box = find_modal_box(frame_bgr)
            if box is not None:
                x0, y0, x1, y1 = box
                return (int(x0), int(y0), int(x1 - x0), int(y1 - y0))
        except Exception:
            pass
        try:
            return find_dialog_box(frame_bgr)
        except Exception:
            return None

    def _qa_snapshot(self, fallback_frame: np.ndarray, hwnd: Optional[int]):
        """Taze oyun karesi + ekran kökeni (alınamazsa verilen kare ve son köken)."""
        if self._qa_capture is not None and hwnd is not None:
            try:
                cap = self._qa_capture.capture(hwnd)
                if cap is not None and cap.bgr is not None and cap.bgr.size > 0:
                    return cap.bgr, (int(cap.screen_left), int(cap.screen_top))
            except Exception as exc:
                logger.warning("QA: taze kare alınamadı: %s", exc)
        return fallback_frame, self._frame_origin

    @staticmethod
    def _is_hwnd_or_root_foreground(hwnd: int) -> bool:
        import ctypes
        from .window_capture import is_window_foreground
        if is_window_foreground(hwnd):
            return True
        try:
            u32 = ctypes.windll.user32
            fg = int(u32.GetForegroundWindow() or 0)
            if not fg:
                return False
            ga_root = 2
            fg_root = int(u32.GetAncestor(fg, ga_root) or fg)
            tgt_root = int(u32.GetAncestor(int(hwnd), ga_root) or int(hwnd))
            return fg_root == tgt_root
        except Exception:
            return False

    def _qa_ensure_foreground(self, hwnd: Optional[int]) -> bool:
        if hwnd is None:
            return True
        try:
            import ctypes
            from .window_capture import bring_window_to_front
            if self._is_hwnd_or_root_foreground(hwnd):
                return True
            for attempt in range(3):
                if attempt >= 1:
                    # Windows 11 ön plan kilidini aşmak için güvenli Alt dokunuşu
                    try:
                        u32 = ctypes.windll.user32
                        u32.keybd_event(0x12, 0, 0, 0)
                        u32.keybd_event(0x12, 0, 2, 0)
                    except Exception:
                        pass
                bring_window_to_front(hwnd)
                time.sleep(0.20)
                if self._is_hwnd_or_root_foreground(hwnd):
                    return True
            return False
        except Exception as exc:
            logger.warning("QA: pencere öne getirilemedi: %s", exc)
        return True

    @staticmethod
    def _qa_crop_pil(frame_bgr: np.ndarray, box: tuple[int, int, int, int]):
        from PIL import Image
        x, y, w, h = box
        crop = frame_bgr[y:y + h, x:x + w]
        return Image.fromarray(cv2.cvtColor(crop, cv2.COLOR_BGR2RGB))

    @staticmethod
    def _qa_crop_pil_norm(frame_bgr: np.ndarray, box: tuple[int, int, int, int]):
        """Modalı kırpar; farklı DPI/ölçekte (w < 285 veya w > 345) kanonik 316px'e normalize eder.

        Döndürür: (pil_img, inv_scale). 100% DPI (314..316px) için inv_scale=1.0 ve görsel dokunulmaz.
        """
        from PIL import Image
        x, y, w, h = box
        crop = frame_bgr[y:y + h, x:x + w]
        pil = Image.fromarray(cv2.cvtColor(crop, cv2.COLOR_BGR2RGB))
        if w < 285 or w > 345:
            scale = 316.0 / float(max(1, w))
            nw = 316
            nh = max(60, int(round(h * scale)))
            resample = Image.Resampling.LANCZOS if scale < 1.0 else Image.Resampling.BICUBIC
            return pil.resize((nw, nh), resample), float(w) / float(nw)
        return pil, 1.0

    def _qa_click_targets(self, mouse: HumanMouse, click_order, ox: int, oy: int,
                          box: tuple[int, int, int, int], inv_scale: float = 1.0) -> int:
        """Detection merkezlerini (pencere göreli) ekran koordinatına çevirip insan gibi tıklar."""
        x0, y0 = box[0], box[1]
        clicked = 0
        for det in click_order:
            tx = int(ox + x0 + round(det.center[0] * inv_scale))
            ty = int(oy + y0 + round(det.center[1] * inv_scale))
            mouse.click(clicked, tx, ty)
            clicked += 1
            mouse.human_pause()
        return clicked

    def _qa_solve_rotate(self, frame_bgr: np.ndarray, box: tuple[int, int, int, int],
                         origin: tuple[int, int], mouse: HumanMouse, hwnd: Optional[int],
                         qa_cfg) -> tuple[bool, int]:
        """'Oku yukarı çevir': her basıştan sonra ok açısını yeniden ölç (kapalı çevrim).

        En kısa yön seçilir; ilk basış sonrası açı uzaklaşırsa yön hemen tersine
        çevrilir (asla uzun yoldan dolaşmaz). Hızlı tıklama gecikmesi kullanır.
        """
        tol = float(getattr(qa_cfg, "rotate_tolerance_deg", 6.0) or 6.0)
        max_presses = int(getattr(qa_cfg, "rotate_max_presses", 14) or 14)
        rot_mouse = HumanMouse(
            jitter_px=min(2.5, float(getattr(qa_cfg, "mouse_jitter_px", 4.0) or 4.0)),
            min_delay=0.06,
            max_delay=0.14,
            speed_factor=max(1.5, float(getattr(qa_cfg, "mouse_speed_factor", 1.0) or 1.0) * 1.5),
        )
        cur_frame, cur_origin = frame_bgr, origin
        presses = 0
        flipped = False
        prev_need: Optional[float] = None
        for attempt in range(max_presses + 1):
            x, y, w, h = box
            crop_bgr = cur_frame[y:y + h, x:x + w]
            if crop_bgr.size == 0:
                return False, presses
            pil, inv_s = self._qa_crop_pil_norm(cur_frame, box)
            angle = _arrow_angle(pil)
            buttons = _rotate_buttons(pil)
            if angle is None or buttons is None:
                logger.warning("QA cevir: ok/buton bulunamadı (deneme=%d)", attempt)
                return False, presses
            cw_deg = (angle - 90.0) % 360.0
            if cw_deg <= 180.0:
                direction, need = "cw", cw_deg
            else:
                direction, need = "ccw", 360.0 - cw_deg
            if need <= tol:
                logger.info("QA cevir: ok yukarı (açı=%.1f°, %d basış)", angle, presses)
                break
            # İlk basıştan sonra uzaklaştıysak yön ters demektir -> kısa yola çevir
            if prev_need is not None and need > prev_need + 2.0:
                flipped = not flipped
                logger.info("QA cevir: açı uzaklaştı (%.1f° -> %.1f°); yön tersine çevriliyor", prev_need, need)
            if flipped:
                direction = "ccw" if direction == "cw" else "cw"
            prev_need = need
            if attempt >= max_presses:
                logger.warning("QA cevir: %d basışta yukarı gelmedi (açı=%.1f°)", presses, angle)
                return False, presses
            bx, by = buttons[direction]
            rot_mouse.click(
                presses,
                int(cur_origin[0] + x + round(bx * inv_s)),
                int(cur_origin[1] + y + round(by * inv_s)),
            )
            presses += 1
            time.sleep(0.18)
            cur_frame, cur_origin = self._qa_snapshot(cur_frame, hwnd)
            new_box = self._qa_find_dialog_box(cur_frame)
            if new_box is None:
                logger.warning("QA cevir: basış sonrası pencere kayboldu")
                return False, presses
            box = new_box

        # Tamam'a bas
        x, y, w, h = box
        pil, inv_s = self._qa_crop_pil_norm(cur_frame, box)
        buttons = _rotate_buttons(pil)
        if buttons is None:
            return False, presses
        tx, ty = buttons["tamam"]
        rot_mouse.click(
            presses,
            int(cur_origin[0] + x + round(tx * inv_s)),
            int(cur_origin[1] + y + round(ty * inv_s)),
        )
        return True, presses

    def _qa_fallback_alarm_enabled(self) -> bool:
        try:
            return bool(getattr(load_qa_config(), "fallback_to_alarm", True))
        except Exception:
            return True

    def _qa_handle_failure(self, reason: str, frame_bgr: np.ndarray) -> bool:
        """QA sabırlı deneme döngüsünden sonra çözemediyse (veya çalışamıyorsa) alarmı çalar.

        `fallback_to_alarm` false ise alarm yerine kısa erteleme uygulanır.
        """
        if not self._qa_fallback_alarm_enabled():
            with self._lock:
                self._snooze_until_ts = time.time() + 1.5
                self._last_ocr_ts = time.time()
            logger.warning("QA: çözüm başarısız; fallback_to_alarm kapalı, 1.5sn sonra yeniden denenecek")
            return False
        self._raise_alarm(reason, frame_bgr)
        return True

    def _qa_clear_trigger(self, snooze_sec: float = 0.0, chat_snooze_sec: float = 0.0) -> None:
        now = time.time()
        with self._lock:
            self._check_gen += 1
            self.triggered = False
            self.trigger_reason = ""
            self._qa_fg_fail_count = 0
            self._last_ocr_ts = now
            self._snooze_until_ts = (now + snooze_sec) if snooze_sec > 0 else 0.0
            if chat_snooze_sec > 0:
                self._chat_snooze_until_ts = max(self._chat_snooze_until_ts, now + chat_snooze_sec)

    def _qa_apply_solution(self, ttype, result, frame, box, origin, mouse, hwnd, qa_cfg, engine, inv_scale: float = 1.0):
        """Çözümü uygular (tıklama/sürükleme). Döndürür: (ok, özet, hata_mesajı)."""
        ox, oy = origin
        try:
            if ttype == "islem":
                if abs(inv_scale - 1.0) > 1e-3:
                    bx, by, bw, bh = box
                    nw = 316
                    nh = max(60, int(round(bh / inv_scale)))
                    crop_norm = cv2.resize(frame[by:by + bh, bx:bx + bw], (nw, nh), interpolation=cv2.INTER_CUBIC)
                    math_res = solve_math_expression(crop_norm, engine, modal_box=(0, 0, nw, nh))
                    scaled_clicks = [
                        (int(ox + bx + round(det.center[0] * inv_scale)), int(oy + by + round(det.center[1] * inv_scale)))
                        for det in math_res.click_order
                    ]
                else:
                    math_res = solve_math_expression(frame, engine, modal_box=box)
                    scaled_clicks = [
                        (int(ox + det.center[0]), int(oy + det.center[1]))
                        for det in math_res.click_order
                    ]
                logger.info(
                    "QA math: ifade=%r cevap=%r tuşlar=%s notlar=%s",
                    math_res.expression, math_res.answer, math_res.key_sequence,
                    "; ".join(math_res.notes),
                )
                if not scaled_clicks:
                    self._emit_qa_event("Bot kontrol: İşlem tuşları bulunamadı, tekrar deneniyor")
                    return False, "", f"QA math: tıklanacak tuş bulunamadı (ifade={math_res.expression!r})"
                self._emit_qa_event(
                    f"Bot kontrol: İşlem çözüldü ({math_res.expression} = {math_res.answer}), tuşlara basılıyor"
                )
                clicked = 0
                for tx, ty in scaled_clicks:
                    mouse.click(clicked, tx, ty)
                    clicked += 1
                    mouse.human_pause()
                return clicked > 0, f"ifade={math_res.expression} cevap={math_res.answer} tuşlar={math_res.key_sequence}", ""
            if ttype == "kaydir":
                if result.drag_from is None or result.drag_to is None:
                    self._emit_qa_event("Bot kontrol: Parça veya boşluk bulunamadı, tekrar deneniyor")
                    return False, "", "QA kaydir: sürükleme noktaları belirlenemedi"
                x0, y0 = box[0], box[1]
                sx = int(ox + x0 + round(result.drag_from[0] * inv_scale))
                sy = int(oy + y0 + round(result.drag_from[1] * inv_scale))
                dx = int(ox + x0 + round(result.drag_to[0] * inv_scale))
                dy = int(oy + y0 + round(result.drag_to[1] * inv_scale))
                self._emit_qa_event("Bot kontrol: Yapboz parçası boşluğa sürükleniyor")
                mouse.drag(sx, sy, dx, dy)
                return True, f"sürükle ({sx},{sy})->({dx},{dy})", ""
            if ttype == "cevir":
                self._emit_qa_event("Bot kontrol: Ok yukarı bakana kadar çevriliyor ve Tamam'a basılıyor")
                ok, presses = self._qa_solve_rotate(frame, box, origin, mouse, hwnd, qa_cfg)
                if ok:
                    self._emit_qa_event(f"Bot kontrol: Ok yukarı getirildi ({presses} tık) ve Tamam'a basıldı")
                else:
                    self._emit_qa_event("Bot kontrol: Ok/buton bulunamadı, tekrar deneniyor")
                return ok, f"{presses} çevirme basışı + Tamam", ""
            if not result.click_order:
                self._emit_qa_event(f"Bot kontrol: {self._qa_type_label(ttype)} için hedef bulunamadı, tekrar deneniyor")
                return False, "", f"QA {ttype}: tıklanacak öğe bulunamadı"
            if ttype == "sayi":
                digit_labels = [str(d.label) for d in result.click_order]
                if len(digit_labels) != 4:
                    self._emit_qa_event(
                        f"Bot kontrol: Sayı sıralamada {len(digit_labels)}/4 rakam bulundu, tekrar okunuyor"
                    )
                    return False, "", f"QA sayi: 4 yerine {len(digit_labels)} rakam bulundu"
                if len(set(digit_labels)) != 4:
                    self._emit_qa_event(
                        f"Bot kontrol: Sayı sıralamada tekrar eden rakam var ({', '.join(digit_labels)}), tekrar okunuyor"
                    )
                    return False, "", f"QA sayi: 4 farklı rakam kuralına aykırı ({digit_labels})"
                labels = ", ".join(digit_labels)
                self._emit_qa_event(f"Bot kontrol: 4 rakama sırayla tıklanıyor ({labels})")
                clicked = self._qa_click_targets(mouse, result.click_order, ox, oy, box, inv_scale=inv_scale)
                # Yalnızca yeni bir tuş takımlı teste GEÇİLMEDİYSE ve aynı 'sayi' modalında
                # gerçekten bir 'Onay' butonu varsa tıkla (yeni testin 'Tamam'ına ASLA basma!).
                time.sleep(0.25)
                post_frame, post_origin = self._qa_snapshot(frame, hwnd)
                post_box = self._qa_find_dialog_box(post_frame)
                if post_box is not None and (post_box[3] / float(max(1, post_box[2]))) < 1.12:
                    post_pil, post_inv = self._qa_crop_pil_norm(post_frame, post_box)
                    post_type = classify_test_type(extract_title(post_pil, engine))
                    if post_type == "sayi":
                        cbtn = find_confirm_button(post_pil, engine)
                        if cbtn is not None:
                            mouse.click(
                                clicked,
                                int(post_origin[0] + post_box[0] + round(cbtn[0] * post_inv)),
                                int(post_origin[1] + post_box[1] + round(cbtn[1] * post_inv)),
                            )
                            self._emit_qa_event("Bot kontrol: Onay butonuna basıldı")
                return clicked == 4, "sıra=" + ",".join(digit_labels), ""
            if ttype == "rakam_yaz":
                digit_dets = [d for d in result.click_order if str(d.label).isdigit()]
                tamam_dets = [d for d in result.click_order if str(d.label).lower() == "tamam"]
                if len(digit_dets) != 5:
                    self._emit_qa_event(
                        f"Bot kontrol: Rakam yazmada {len(digit_dets)}/5 hane okundu, tekrar okunuyor"
                    )
                    return False, "", f"QA rakam_yaz: 5 yerine {len(digit_dets)} hane okundu"
                # Önce giriş kutusunda kalmış eski rakam varsa 'Sil' ile temizle
                pil_now, inv_now = self._qa_crop_pil_norm(frame, box)
                existing_txt = _read_input_box_digits(pil_now, engine)
                if existing_txt:
                    kp = find_keypad(pil_now, engine)
                    if "sil" in kp:
                        sx, sy = kp["sil"]
                        for si in range(min(6, len(existing_txt))):
                            mouse.click(
                                si,
                                int(ox + box[0] + round(sx * inv_now)),
                                int(oy + box[1] + round(sy * inv_now)),
                            )
                            time.sleep(0.10)
                        self._emit_qa_event(f"Bot kontrol: Önceki {len(existing_txt)} hane 'Sil' ile temizlendi")
                labels = "".join(str(d.label) for d in digit_dets)
                self._emit_qa_event(f"Bot kontrol: 5 haneli rakam yazılıyor ({labels})")
                clicked = self._qa_click_targets(mouse, digit_dets, ox, oy, box, inv_scale=inv_scale)
                # 'Tamam' öncesi giriş kutusunu doğrula; açıkça hatalıysa 'Sil' ile temizle
                time.sleep(0.18)
                post_frame, post_origin = self._qa_snapshot(frame, hwnd)
                post_box = self._qa_find_dialog_box(post_frame)
                if post_box is not None:
                    post_pil, post_inv = self._qa_crop_pil_norm(post_frame, post_box)
                    entered = _read_input_box_digits(post_pil, engine)
                    if entered and len(entered) == 5 and entered != labels:
                        kp_p = find_keypad(post_pil, engine)
                        if "sil" in kp_p:
                            sx, sy = kp_p["sil"]
                            for si in range(5):
                                mouse.click(
                                    si,
                                    int(post_origin[0] + post_box[0] + round(sx * post_inv)),
                                    int(post_origin[1] + post_box[1] + round(sy * post_inv)),
                                )
                                time.sleep(0.10)
                            self._emit_qa_event(f"Bot kontrol: Hatalı giriş ({entered} != {labels}) silindi, tekrar denenecek")
                            return False, "", f"QA rakam_yaz: giriş doğrulama uyuşmadı ({entered!r} != {labels!r})"
                if tamam_dets:
                    self._qa_click_targets(mouse, tamam_dets, ox, oy, box, inv_scale=inv_scale)
                    clicked += len(tamam_dets)
                return clicked > 0, "sıra=" + ",".join(str(d.label) for d in result.click_order[:12]), ""
            labels = ", ".join(str(d.label) for d in result.click_order[:8])
            if ttype in ("sayma", "farkli"):
                self._emit_qa_event(f"Bot kontrol: Doğru seçeneğe tıklanıyor ({labels})")
            else:
                self._emit_qa_event(f"Bot kontrol: Sırayla tıklanıyor ({labels})")
            clicked = self._qa_click_targets(mouse, result.click_order, ox, oy, box, inv_scale=inv_scale)
            return clicked > 0, "sıra=" + ",".join(str(d.label) for d in result.click_order[:12]), ""
        except Exception as exc:
            logger.error("QA: çözüm uygulanırken hata: %s", exc, exc_info=True)
            return False, "", ""

    def _run_qa_solver(self, frame_bgr: np.ndarray, reason: str = "") -> str:
        """QA tester ile bot kontrol modalını otomatik çözer (alarm yerine).

        Döndürür:
            "solved" - test çözüldü ve modalın kapandığı doğrulandı (alarm iptal)
            "skip"   - alarm gerekmeyen durum (boş pencere / test değil / yalnızca sohbet)
            "failed" - çözüm başarısız veya tip desteklenmiyor (çağıran alarmı çalar)
        """
        if not _qa_imports_ok:
            logger.warning("QA: modüller yüklenemedi: %s", _qa_import_error)
            return "failed"
        try:
            qa_cfg = load_qa_config()
        except Exception as exc:
            logger.warning("QA: config okunamadı: %s", exc)
            return "failed"
        if not qa_cfg.qa_enabled:
            self._emit_qa_event("Bot kontrol: Otomatik çözüm kapalı, alarm verilecek")
            return "failed"

        # aynı anda iki QA denemesi olmasın
        if not self._qa_lock.acquire(blocking=False):
            return "skip"
        try:
            now = time.time()
            # kısa süre içinde tekrar denemeyi engelle (yanlış tıklama döngüsüne girmeyelim)
            if now < self._qa_retry_after_ts:
                return "skip"
            self._qa_last_attempt_ts = now

            engine = OCREngine()
            if not engine.available:
                logger.warning("QA: OCR motoru kullanılamıyor; alarm yedeğine düşülüyor")
                self._emit_qa_event("Bot kontrol: Yazı okuma motoru hazır değil, alarm veriliyor")
                return "failed"
            if getattr(engine, "kind", "") == "winocr":
                logger.warning("QA: RapidOCR eksik — Windows OCR yedeği devrede (konum tabanlı testler sınırlı)")
                self._emit_qa_event("Uyarı: RapidOCR eksik (kurulumu onarın), Windows OCR yedeği kullanılıyor")

            hwnd = self._target_hwnd
            if hwnd is not None and not self._qa_ensure_foreground(hwnd):
                self._qa_fg_fail_count += 1
                if self._qa_fg_fail_count < 3:
                    self._qa_retry_after_ts = time.time() + 1.0
                    logger.warning(
                        "QA: oyun penceresi öne getirilemedi (%d/3); 1sn sonra yeniden denenecek",
                        self._qa_fg_fail_count,
                    )
                    self._emit_qa_event(
                        f"Bot kontrol: Oyun penceresi öne getirilemedi ({self._qa_fg_fail_count}/3), tekrar deneniyor"
                    )
                    return "skip"
                self._qa_fg_fail_count = 0
                logger.warning("QA: oyun penceresi 3 denemede öne getirilemedi; alarm yedeğine düşülüyor")
                self._emit_qa_event("Bot kontrol: Oyun penceresi öne getirilemedi, alarm veriliyor")
                return "failed"
            self._qa_fg_fail_count = 0

            self.qa_active_status = "Bot kontrol algılandı, soru okunuyor..."
            # Sabırlı çözüm döngüsü: yanlış cevapta yeni soru gelebildiği için
            # alarmı hemen çalmaz. Ancak solve_max_attempts veya alarm_after_sec
            # aşılırsa (ör. 12 deneme / 60 sn) güvenli yedek olarak "failed" döner
            # ve çağıran alarmı çalar (oyunun 5 dk atma süresinden çok önce).
            max_attempts = max(1, int(getattr(qa_cfg, "solve_max_attempts", 12) or 12))
            alarm_after_sec = max(10.0, float(getattr(qa_cfg, "alarm_after_sec", 60.0) or 60.0))
            if getattr(engine, "kind", "") == "rapidocr" and not getattr(engine, "using_cuda", False):
                # CPU fallback is ~7-10x slower per OCR call; give enough time to retry without hitting 5min kick
                alarm_after_sec = max(alarm_after_sec, 95.0)
            loop_started_ts = time.time()
            last_frame = frame_bgr
            self._qa_last_frame = frame_bgr
            last_type = ""
            undo_clicks = 0
            last_badge_count: Optional[int] = None
            attempts_done = 0
            for attempt in range(max_attempts):
                # 1) Taze kare + modal kutusu
                frame, origin = self._qa_snapshot(last_frame, hwnd)
                last_frame = frame
                self._qa_last_frame = frame
                box = self._qa_find_dialog_box(frame)
                if box is None:
                    if attempt == 0:
                        # Modal yok: çoğunlukla alt sistem sohbeti ("soruyu cevaplayana kadar...")
                        # modal kapandıktan sonra da görünür. Alarm çalma; sohbeti sustur.
                        self._qa_clear_trigger(snooze_sec=0.8, chat_snooze_sec=30.0)
                        logger.info("QA: modal penceresi yok (yalnızca sistem mesajı olabilir); alarm iptal, sohbet 30sn susturuldu (reason=%r)", reason)
                        self._emit_qa_event("Bot kontrol: Ekranda pencere yok (sohbet yazısı), devam ediliyor")
                        return "skip"
                    # tıklamalarımızdan sonra modal kayboldu -> çözüldü
                    self._record_qa_solved(last_type, attempt + 1)
                    return "solved"

                # Zaman bütçesi kontrolü (önce modal kapandı mı kontrol edildi ki çözülen testte alarm çalmasın)
                elapsed_qa = time.time() - loop_started_ts
                if attempt >= 2 and elapsed_qa >= alarm_after_sec:
                    logger.warning(
                        "QA: %.0fsn süre bütçesi aşıldı (%d deneme); alarm çalınıyor",
                        elapsed_qa, attempts_done,
                    )
                    self._emit_qa_event(
                        f"Bot kontrol: {elapsed_qa:.0f} sn içinde çözülemedi ({attempts_done} deneme), alarm çalınıyor"
                    )
                    return "failed"
                attempts_done = attempt + 1

                # 1b) "Yanlış cevap, yeni soru." + "Geri al" durumu:
                # Alfa2'de "Yanlış cevap" yazısı yeni soruda da ekranda kalabilir ve
                # "Geri al" yalnızca daha önce tıklanmış sarı sıra rozetlerini (1, 2...) siler.
                # Önce hızlı HSV rozet kontrolü (~1ms): sarı rozet yoksa ağır 'Geri al' OCR
                # taramasını hiç çalıştırmadan doğrudan solve_auto() ile soruyu çözmeye geç.
                pil_crop, inv_scale = self._qa_crop_pil_norm(frame, box)
                try:
                    badge_count = len(find_order_badges(pil_crop))
                except Exception:
                    badge_count = 0
                can_check_undo = (
                    badge_count > 0
                    and undo_clicks < 6
                    and (last_badge_count is None or badge_count < last_badge_count)
                )
                if can_check_undo:
                    try:
                        undo_found, undo_c = detect_undo_state(pil_crop, engine)
                    except Exception:
                        undo_found, undo_c = False, None
                else:
                    undo_found, undo_c = False, None
                if undo_found and undo_c is not None and can_check_undo:
                    last_badge_count = badge_count
                    undo_clicks += 1
                    self.qa_active_status = "Bot çözülüyor — Önceki yanlış seçim temizleniyor"
                    logger.info(
                        "QA: 'Yanlış cevap' + %d sarı rozet algılandı; 'Geri al'a tıklanıyor (deneme=%d, merkez=%s)",
                        badge_count, attempt + 1, undo_c,
                    )
                    self._emit_qa_event(
                        f"Bot kontrol: Önceki yanlış seçim temizleniyor ('Geri al', kalan rozet: {badge_count})"
                    )
                    pre_mouse = HumanMouse(
                        jitter_px=float(getattr(qa_cfg, "mouse_jitter_px", 4.0) or 4.0),
                        min_delay=0.15, max_delay=0.35,
                        speed_factor=float(getattr(qa_cfg, "mouse_speed_factor", 1.0) or 1.0),
                    )
                    pre_mouse.click(0, int(origin[0] + box[0] + round(undo_c[0] * inv_scale)),
                                    int(origin[1] + box[1] + round(undo_c[1] * inv_scale)))
                    time.sleep(0.55)
                    continue
                else:
                    undo_clicks = 0
                    last_badge_count = None

                # 2) Test tipini belirle ve çöz
                try:
                    result = solve_auto(pil_crop, engine)
                except Exception as exc:
                    logger.error("QA: solve_auto hatası: %s", exc, exc_info=True)
                    time.sleep(0.6)
                    continue
                undo_clicks = 0
                last_badge_count = None
                ttype = result.test_type
                last_type = ttype
                logger.info(
                    "QA: tip=%s başlık=%r cevap=%r sıra=%s notlar=%s (deneme=%d)",
                    ttype, result.instruction, result.answer,
                    [(d.label, d.center) for d in result.click_order[:12]],
                    "; ".join(result.notes), attempt + 1,
                )

                if ttype == "soru_yok":
                    # pencere henüz boş (soru yüklenmemiş): kısa bekle, tekrar bak
                    self._qa_clear_trigger(snooze_sec=0.6)
                    self._qa_retry_after_ts = time.time() + 0.4
                    logger.info("QA: soru penceresi boş; 0.6sn sonra tekrar bakılacak (alarm yok)")
                    self._emit_qa_event("Bot kontrol: Soru henüz yüklenmemiş, birazdan tekrar bakılacak")
                    return "skip"
                if ttype == "test_degil":
                    self._qa_clear_trigger(snooze_sec=3.0)
                    logger.info("QA: bot kontrol testi değil (mağaza/çevrimdışı ekran); alarm iptal (reason=%r)", reason)
                    self._emit_qa_event("Bot kontrol: Doğrulama penceresi değil, geçildi")
                    return "skip"
                if ttype not in self._QA_SOLVABLE_TYPES:
                    logger.warning("QA: bilinmeyen test tipi %r (başlık=%r); alarm çalmadan taze kareyle tekrar denenecek", ttype, result.instruction)
                    self._emit_qa_event("Bot kontrol: Soru tipi anlaşılamadı, tekrar okunuyor")
                    self.qa_active_status = f"Bot çözülüyor — Soru tekrar okunuyor (deneme {attempt + 1})..."
                    time.sleep(1.0)
                    continue
                supported = list(getattr(qa_cfg, "supported_test_types", []) or [])
                if supported and ttype not in supported:
                    logger.warning("QA: '%s' tipi config'te kapalı; alarm çalmadan tekrar denenecek", ttype)
                    self._emit_qa_event(f"Bot kontrol: {self._qa_type_label(ttype)} ayarlardan kapalı")
                    self.qa_active_status = f"Bot kontrol — {self._qa_type_label(ttype)} kapalı"
                    time.sleep(1.0)
                    continue

                self._emit_qa_event(f"Bot kontrol algılandı: {self._qa_type_label(ttype)} (deneme {attempt + 1})")
                self.qa_active_status = f"Bot çözülüyor — {self._qa_type_label(ttype)} (deneme {attempt + 1})"

                # Farming sırasında basılı tutulan tuşlar varsa bırak
                if self._input_releaser is not None:
                    try:
                        self._input_releaser()
                    except Exception:
                        pass

                mouse = HumanMouse(
                    jitter_px=float(getattr(qa_cfg, "mouse_jitter_px", 4.0) or 4.0),
                    min_delay=float(getattr(qa_cfg, "mouse_min_delay", 0.35) or 0.35),
                    max_delay=float(getattr(qa_cfg, "mouse_max_delay", 0.9) or 0.9),
                    speed_factor=float(getattr(qa_cfg, "mouse_speed_factor", 1.0) or 1.0),
                )
                try:
                    ok, summary, err = self._qa_apply_solution(
                        ttype, result, frame, box, origin, mouse, hwnd, qa_cfg, engine, inv_scale=inv_scale)
                except Exception as exc:
                    logger.error("QA: çözüm uygulanırken hata: %s", exc, exc_info=True)
                    ok, summary, err = False, "", str(exc)
                if not ok:
                    if err:
                        logger.warning("%s (deneme=%d); yeniden denenecek", err, attempt + 1)
                    self.qa_active_status = f"Bot çözülüyor — {self._qa_type_label(ttype)} tekrar deneniyor (deneme {attempt + 1})..."
                    time.sleep(0.7)
                    continue
                logger.info("QA: %s çözümü uygulandı (%s); doğrulanıyor...", ttype, summary)

                # Doğrulama: modal kapandı mı? (iki kez, aralıklı bak)
                time.sleep(0.8)
                verify_frame, _ = self._qa_snapshot(frame, hwnd)
                last_frame = verify_frame
                self._qa_last_frame = verify_frame
                still = (
                    self._qa_find_dialog_box(verify_frame) is not None
                    or self._check_alfa2_modal_box(verify_frame) is not None
                )
                if still:
                    time.sleep(0.7)
                    verify_frame, _ = self._qa_snapshot(frame, hwnd)
                    last_frame = verify_frame
                    self._qa_last_frame = verify_frame
                    still = (
                        self._qa_find_dialog_box(verify_frame) is not None
                        or self._check_alfa2_modal_box(verify_frame) is not None
                    )
                if not still:
                    self._record_qa_solved(ttype, attempt + 1)
                    return "solved"
                logger.warning("QA: tıklama sonrası modal hâlâ görünüyor (%s, %s); düzeltip yeniden denenecek (deneme=%d)", ttype, summary, attempt + 1)
                self._emit_qa_event("Bot kontrol: Pencere kapanmadı, tekrar deneniyor")
                self.qa_active_status = f"Bot çözülüyor — Yeni soru okunuyor (deneme {attempt + 2})..."

            # Son güvenlik kontrolü: son deneme tam bu sırada modalı kapattıysa alarm çalma
            final_frame, _ = self._qa_snapshot(last_frame, hwnd)
            if (
                self._qa_find_dialog_box(final_frame) is None
                and self._check_alfa2_modal_box(final_frame) is None
            ):
                self._record_qa_solved(last_type, attempts_done, context="son kontrolde çözüldü")
                return "solved"

            elapsed_qa = time.time() - loop_started_ts
            logger.warning(
                "QA: %d denemede (%.0fsn) çözülemedi; alarm çalınıyor",
                attempts_done, elapsed_qa,
            )
            self._emit_qa_event(
                f"Bot kontrol: {attempts_done} denemede ({elapsed_qa:.0f} sn) çözülemedi, alarm çalınıyor"
            )
            return "failed"
        except Exception as exc:
            logger.error("QA solver hatası: %s", exc, exc_info=True)
            self._emit_qa_event(f"Bot kontrol: Çözüm sırasında hata oluştu ({exc}), alarm veriliyor")
            return "failed"
        finally:
            self.qa_active_status = ""
            self._qa_lock.release()

    def check_frame_async(
        self, frame_bgr: np.ndarray, frame_origin: Optional[tuple[int, int]] = None
    ) -> bool:
        """Non-blocking check called every frame; returns True if alarm is active.

        `frame_origin`: karenin ekran (screen_left, screen_top) konumu; tıklama
        koordinatlarını mutlak ekrana çevirmek için kullanılır.
        """
        if frame_origin is not None:
            self._frame_origin = (int(frame_origin[0]), int(frame_origin[1]))
        if self.triggered:
            return True
        if time.time() < self._snooze_until_ts:
            return False
        if frame_bgr is None or frame_bgr.size == 0:
            return False

        def _dispatch(reason: str, frame: np.ndarray) -> bool:
            """Tespit edilen bot kontrolünü QA ile çöz; olmazsa alarm çal."""
            self._qa_last_frame = frame
            outcome = self._run_qa_solver(frame, reason=reason)
            if outcome == "solved":
                return False
            if outcome == "skip":
                return False
            fail_frame = self._qa_last_frame if self._qa_last_frame is not None else frame
            return self._qa_handle_failure(reason, fail_frame)

        # Layer 0: Ana iş parçacığında bekleyen OCR tespiti (QA çözme veya alarm)
        pending = None
        with self._lock:
            if self._pending_reason is not None:
                pending = self._pending_reason
                self._pending_reason = None
        if pending is not None:
            p_reason, p_frame, p_gen = pending
            with self._lock:
                stale = (p_gen != self._check_gen) or self.triggered or (time.time() < self._snooze_until_ts)
            if not stale:
                return _dispatch(p_reason, p_frame)

        # Layer 1a: Instant Alfa2 verification modal box check (~1.5-2.5 ms, all sizes & positions)
        modal_reason = self._check_alfa2_modal_box(frame_bgr)
        if modal_reason:
            return _dispatch(modal_reason, frame_bgr)

        # Layer 1b: Instant template check (<3ms)
        tmpl_reason = self._check_templates(frame_bgr)
        if tmpl_reason:
            return _dispatch(tmpl_reason, frame_bgr)

        # Layer 2: Background OCR + row-profile dialog check every ocr_check_interval_sec (never blocks farming loop!)
        now = time.time()
        if not self._ocr_busy and (now - self._last_ocr_ts) >= max(0.5, float(self.config.ocr_check_interval_sec)):
            self._ocr_busy = True
            self._last_ocr_ts = now
            # Capture generation epoch so stale OCR results finishing after Stop/Resume NEVER re-trigger alarm!
            with self._lock:
                gen = self._check_gen
            frame_ref = frame_bgr

            def _worker() -> None:
                try:
                    reason = None
                    try:
                        reason = self._check_dialog_box(frame_ref)
                    except Exception:
                        reason = None
                    if not reason:
                        skip_chat = time.time() < self._chat_snooze_until_ts
                        reason = self._run_ocr_on_frame(frame_ref, skip_chat=skip_chat)
                    if not reason:
                        return
                    with self._lock:
                        stale = (gen != self._check_gen) or self.triggered or (time.time() < self._snooze_until_ts)
                        if not stale:
                            # Tespiti ana iş parçacığına devret: QA çözümü veya alarm
                            # orada çalışsın (farming girdileriyle çakışmasın).
                            self._pending_reason = (reason, frame_ref, gen)
                finally:
                    self._ocr_busy = False

            threading.Thread(target=_worker, daemon=True).start()

        return self.triggered

    def check_frame_sync(self, frame_bgr: np.ndarray, silent: bool = True) -> bool:
        """Synchronous check for --self-test and manual verification.

        Bot kontrolü bulunursa önce QA ile çözmeyi dener; yalnızca çözüm
        başarısız olursa (veya açıkça istenirse) alarm çalar.
        """
        if frame_bgr is None or frame_bgr.size == 0:
            return False

        def _dispatch(reason: str) -> bool:
            outcome = self._run_qa_solver(frame_bgr, reason=reason)
            if outcome in ("solved", "skip"):
                return False
            return self._qa_handle_failure(reason, frame_bgr)

        modal_reason = self._check_alfa2_modal_box(frame_bgr)
        if modal_reason:
            return _dispatch(modal_reason)
        tmpl_reason = self._check_templates(frame_bgr)
        if tmpl_reason:
            return _dispatch(tmpl_reason)
        dlg_reason = self._check_dialog_box(frame_bgr)
        if dlg_reason:
            return _dispatch(dlg_reason)
        ocr_reason = self._run_ocr_on_frame(frame_bgr)
        if ocr_reason:
            return _dispatch(ocr_reason)
        return False

    def _play_siren_once(self) -> None:
        try:
            winsound.PlaySound(self._alarm_wav, winsound.SND_MEMORY)
        except Exception:
            try:
                winsound.Beep(1050, 260)
                winsound.Beep(1620, 280)
                winsound.Beep(1050, 260)
            except Exception:
                pass

    def start_sound_alarm(self) -> None:
        if self._alarm_active.is_set():
            return
        self._alarm_active.set()

        def _beep_loop() -> None:
            while self._alarm_active.is_set():
                self._play_siren_once()
                for _ in range(10):
                    if not self._alarm_active.is_set():
                        break
                    time.sleep(0.1)

        self._alarm_thread = threading.Thread(target=_beep_loop, daemon=True)
        self._alarm_thread.start()

    def play_test_beep(self) -> None:
        threading.Thread(target=self._play_siren_once, daemon=True).start()

    def mute_sound_only(self) -> None:
        """Stop the audible siren immediately without clearing the triggered alarm state."""
        self._alarm_active.clear()
        try:
            winsound.PlaySound(None, 0)
        except Exception:
            pass

    def acknowledge_and_reset(self, snooze_sec: float = 25.0, chat_snooze_sec: float = 0.0) -> None:
        self.mute_sound_only()
        now = time.time()
        with self._lock:
            self._check_gen += 1
            self.triggered = False
            self.trigger_reason = ""
            self._qa_fg_fail_count = 0
            self._last_ocr_ts = now
            self._snooze_until_ts = (now + snooze_sec) if snooze_sec > 0 else 0.0
            if chat_snooze_sec > 0:
                self._chat_snooze_until_ts = now + chat_snooze_sec
            elif snooze_sec > 0:
                self._chat_snooze_until_ts = now + snooze_sec
            else:
                self._chat_snooze_until_ts = 0.0

    def shutdown(self) -> None:
        self._alarm_active.clear()
        try:
            winsound.PlaySound(None, 0)
        except Exception:
            pass
        self._ocr.close()
        self._target_ocr.close()
