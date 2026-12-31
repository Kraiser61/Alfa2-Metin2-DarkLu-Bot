"""OCR Engine wrapper - RapidOCR veya Windows OCR için.

Solvers bu nesneyi `engine(image, use_cls=False)` biçiminde çağırır ve
`_extract(result)` sonucu `(box, text, score)` listesi bekler. RapidOCR ve
WindowsOcrClient farklı dönüş tipleri verdiğinden burada tek bir normalize
katmanı sağlanır.
"""

from __future__ import annotations

import logging

import numpy as np

logger = logging.getLogger("alfa2_vision")


class _OcrResult:
    """`recognize._extract` ile uyumlu normalize sonuç nesnesi."""

    __slots__ = ("boxes", "txts", "scores")

    def __init__(self, boxes=None, txts=None, scores=None):
        self.boxes = boxes
        self.txts = txts or []
        self.scores = scores or []

    def __iter__(self):
        # Boş/yok sonucunda `_extract`'in `for entry in result or []` yolu için
        return iter(())

    def __bool__(self):
        return bool(self.txts)


class OCREngine:
    """OCR motoru singleton - RapidOCR veya Windows OCR fallback."""

    _instance: "OCREngine | None" = None

    def __new__(cls) -> "OCREngine":
        if cls._instance is None:
            cls._instance = super().__new__(cls)
            cls._instance._engine = None
            cls._instance._kind = "none"
            cls._instance._device = "none"
            cls._instance._init_engine()
        return cls._instance

    @staticmethod
    def _can_use_cuda() -> bool:
        """CUDA DLL'leri (cuBLAS/cuDNN) yüklüyse True döner; yoksa CPU'ya sessizce düşer."""
        try:
            import ctypes
            import onnxruntime as ort
            if "CUDAExecutionProvider" not in ort.get_available_providers():
                return False
            # src.detectors henüz import edilmediyse torch/lib DLL yolunu kaydetmeyi dene
            try:
                import os
                import importlib.util
                from pathlib import Path
                spec = importlib.util.find_spec("torch")
                if spec and spec.submodule_search_locations:
                    torch_lib = Path(next(iter(spec.submodule_search_locations))) / "lib"
                    if torch_lib.is_dir():
                        os.add_dll_directory(str(torch_lib))
                        os.environ["PATH"] = str(torch_lib) + os.pathsep + os.environ.get("PATH", "")
            except Exception:
                pass
            ctypes.WinDLL("cublasLt64_12.dll")
            return True
        except Exception:
            return False

    def _init_engine(self) -> None:
        try:
            from rapidocr import RapidOCR
            use_cuda = self._can_use_cuda()
            if use_cuda:
                try:
                    eng = RapidOCR(params={"EngineConfig.onnxruntime.use_cuda": True})
                    self._engine = eng
                    self._kind = "rapidocr"
                    self._device = "cuda"
                    logger.info("RapidOCR engine initialized (CUDA GPU)")
                    return
                except Exception as cuda_exc:
                    logger.warning("RapidOCR CUDA başlatılamadı, CPU'ya düşülüyor: %s", cuda_exc)
            self._engine = RapidOCR()
            self._kind = "rapidocr"
            self._device = "cpu"
            logger.info("RapidOCR engine initialized (CPU)")
            return
        except Exception as exc:  # ImportError veya model hatası
            logger.warning("RapidOCR başlatılamadı (Windows OCR yedeğine düşülüyor — konum tabanlı testler bozulabilir!): %s", exc)

        try:
            from src.bot_check_guard import WindowsOcrClient
            self._engine = WindowsOcrClient()
            self._kind = "winocr"
            self._device = "winocr"
            logger.info("Windows OCR engine initialized as fallback")
        except Exception as exc:
            logger.warning("Ne RapidOCR ne de Windows OCR erişilemiyor: %s", exc)
            self._engine = None
            self._kind = "none"
            self._device = "none"

    @classmethod
    def get_engine(cls, engine_name: str = "rapidocr", min_confidence: float = 0.5) -> "OCREngine":
        return cls()

    @property
    def available(self) -> bool:
        return self._engine is not None

    @property
    def kind(self) -> str:
        return self._kind

    @property
    def device(self) -> str:
        return self._device

    @property
    def using_cuda(self) -> bool:
        return self._kind == "rapidocr" and self._device == "cuda"

    # ---- normalize giriş ----

    @staticmethod
    def _to_bgr(image) -> np.ndarray | None:
        import cv2
        from PIL import Image

        if isinstance(image, np.ndarray):
            if image.size == 0:
                return None
            if image.ndim == 2:
                return cv2.cvtColor(image, cv2.COLOR_GRAY2BGR)
            if image.shape[2] == 4:
                return cv2.cvtColor(image, cv2.COLOR_BGRA2BGR)
            # Solvers PIL sayfasından (RGB) dönüştürülmüş diziler verir
            return image
        if isinstance(image, Image.Image):
            arr = np.asarray(image.convert("RGB"))
            return cv2.cvtColor(arr, cv2.COLOR_RGB2BGR)
        return None

    # ---- çağrılabilir arayüz ----

    def __call__(self, image, *, use_det: bool = True, use_cls: bool = False) -> _OcrResult:
        """Solvers'ın beklediği `engine(image, use_cls=False)` arayüzü."""
        bgr = self._to_bgr(image)
        if bgr is None or self._engine is None:
            return _OcrResult()

        if self._kind == "rapidocr":
            try:
                res = self._engine(bgr, use_det=use_det, use_cls=use_cls)
            except TypeError:
                try:
                    res = self._engine(bgr, use_cls=use_cls)
                except TypeError:
                    res = self._engine(bgr)
            except Exception as exc:
                logger.warning("RapidOCR çağrı hatası: %s", exc)
                return _OcrResult()
            return self._from_rapid(res, bgr.shape if not use_det else None)

        # Windows OCR: yalnızca düz metin döndürür; hata durumunda boş sonuç
        try:
            text = self._engine.read_image_bgr(bgr)
        except Exception as exc:
            logger.warning("Windows OCR çağrı hatası: %s", exc)
            return _OcrResult()
        if not text:
            return _OcrResult()
        h, w = bgr.shape[:2]
        box = np.array([[[0, 0], [w, 0], [w, h], [0, h]]], dtype=np.float32)
        return _OcrResult(boxes=box, txts=[text], scores=[0.5])

    def _from_rapid(self, res, img_shape=None) -> _OcrResult:
        """RapidOCROutput (boxes, txts, scores) nesnesini normalize eder.

        Tanıma-only (use_det=False) çağrılarında `boxes` None gelir; bu
        durumda tüm görseli kapsayan tek bir kutu üretilir.
        """
        if res is None:
            return _OcrResult()
        boxes = getattr(res, "boxes", None)
        txts = getattr(res, "txts", None)
        scores = getattr(res, "scores", None)
        if txts is None:
            return _OcrResult()
        txts = [str(t) for t in txts]
        if not txts:
            return _OcrResult()
        if boxes is None:
            if img_shape is None:
                return _OcrResult()
            ih, iw = img_shape[:2]
            box_arr = np.array([[[[0, 0], [iw, 0], [iw, ih], [0, ih]]] for _ in txts],
                               dtype=np.float32)
        else:
            try:
                box_arr = np.asarray(boxes, dtype=np.float32)
            except Exception:
                return _OcrResult()
        return _OcrResult(
            boxes=box_arr,
            txts=txts,
            scores=[float(s) for s in (scores if scores is not None else [1.0] * len(txts))],
        )

    def read_title(self, image) -> str:
        """Görseldeki tüm metinleri birleştirilmiş halde döndürür (başlık okuma)."""
        res = self(image, use_cls=False)
        if not res.txts:
            return ""
        return " ".join(t.strip() for t in res.txts if t and t.strip())

    def read_image_bgr(self, image) -> _OcrResult:
        """Geriye dönük uyumluluk: görüntüyü OCR'dan geçirir."""
        return self(image, use_cls=False)

    def recognize_path(self, image_path: str) -> list:
        """Görsel dosyasından sayıları tespit eder (geriye dönük API)."""
        import cv2
        bgr = cv2.imdecode(np.fromfile(str(image_path), dtype=np.uint8), cv2.IMREAD_COLOR)
        if bgr is None:
            return []
        res = self(bgr, use_cls=False)
        from .recognize import _extract, DetectedNumber, _NUMBER_RE, _dedupe
        items = _extract(res)
        recognized = []
        for box, text, score in items:
            tokens = _NUMBER_RE.findall((text or "").strip())
            if not tokens:
                continue
            px0, py0, px1, py1 = box
            for token in ([tokens[0]] if len(tokens) == 1 else [tokens[0]]):
                recognized.append(DetectedNumber(
                    value=int(token),
                    center_x=int((px0 + px1) / 2),
                    center_y=int((py0 + py1) / 2),
                    confidence=float(score),
                    box=(int(px0), int(py0), int(px1), int(py1)),
                    raw_text=text,
                ))
        return _dedupe(recognized)
