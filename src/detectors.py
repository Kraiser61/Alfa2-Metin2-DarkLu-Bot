"""YOLOv8 ONNX (CUDA GPU / CPU) & optional PyTorch detectors plus Target HP Bar detector."""
from __future__ import annotations

import math
import os
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

import cv2
import numpy as np

# Register PyTorch's bundled CUDA 12 + cuDNN 9 DLL directory WITHOUT importing torch (~4.4s faster startup)
try:
    import importlib.util

    _torch_spec = importlib.util.find_spec("torch")
    if _torch_spec and _torch_spec.submodule_search_locations:
        _torch_lib = Path(next(iter(_torch_spec.submodule_search_locations))) / "lib"
        if _torch_lib.is_dir():
            os.add_dll_directory(str(_torch_lib))
            os.environ["PATH"] = str(_torch_lib) + os.pathsep + os.environ.get("PATH", "")
except Exception:
    pass

import onnxruntime as ort

if hasattr(ort, "preload_dlls"):
    try:
        ort.preload_dlls()
    except Exception:
        pass

from .config import AppConfig, MODELS_DIR, TEMPLATES_DIR
from .navigator import MapNavigator, estimate_stone_3d


def is_in_top_right_hud(x: int, y: int, w: int, h: int) -> bool:
    """Return True if frame-space point (x, y) hits Alfa2's clickable top-right icon bar, Discord/Instagram, or minimap."""
    sx = max(0.55, w / 1920.0)
    sy = max(0.55, h / 1032.0)
    # Top icon bar (Çark..EVENT)
    if x >= w - max(650, int(835 * sx)) and y <= max(112, int(120 * sy)):
        return True
    # Right social column (Discord, Instagram) + Minimap + Coords (stays ~315x268 px on 1280x976 too)
    if x >= w - max(315, int(325 * sx)) and y <= max(268, int(272 * sy)):
        return True
    return False


_INV_CACHE: tuple[float, tuple[int, int, int, int, int], Optional[int]] = (0.0, (0, 0, 0, 0, 0), None)


def detect_right_inventory_left_x(frame_bgr: Optional[np.ndarray]) -> Optional[int]:
    """Auto-detect Alfa2's open right-edge Envanter panel left X coordinate (cached 0.75s by pixel fingerprint)."""
    global _INV_CACHE
    if frame_bgr is None or frame_bgr.size == 0:
        return None
    h, w = frame_bgr.shape[:2]
    if w < 640 or h < 400:
        return None
    now = time.time()
    fp = (
        w,
        h,
        int(frame_bgr[min(h - 1, int(h * 0.42)), max(0, w - 70), 0]),
        int(frame_bgr[min(h - 1, int(h * 0.55)), max(0, w - 130), 1]),
        int(frame_bgr[min(h - 1, int(h * 0.65)), max(0, w - 90), 2]),
    )
    c_ts, c_fp, c_val = _INV_CACHE
    if c_fp == fp and (now - c_ts) < 0.75:
        return c_val
    sx_hud = max(0.55, w / 1920.0)
    sy_hud = max(0.55, h / 1032.0)
    y1 = int(285 * sy_hud)
    y2 = min(h - int(115 * sy_hud), int(760 * sy_hud))
    strip_w_min = max(140, int(175 * sx_hud))
    strip_w_max = min(w // 3, int(235 * sx_hud))
    if (y2 - y1) < 160 or strip_w_max <= strip_w_min:
        _INV_CACHE = (now, fp, None)
        return None
    roi = frame_bgr[y1:y2, w - strip_w_max : w - 12]
    gray = cv2.cvtColor(roi, cv2.COLOR_BGR2GRAY)
    col_dark = np.mean(gray < 60, axis=0)
    col_mean = np.mean(gray, axis=0)
    right_check = col_dark[-int(strip_w_min * 0.72) :]
    if right_check.size < 40 or float(np.mean(right_check > 0.58)) < 0.75:
        _INV_CACHE = (now, fp, None)
        return None
    rw = gray.shape[1]
    left_rel = rw - 1
    bright_run = 0
    for cx in range(rw - 1, -1, -1):
        if float(col_dark[cx]) >= 0.42 or float(col_mean[cx]) < 78.0:
            left_rel = cx
            bright_run = 0
        else:
            bright_run += 1
            if bright_run >= 6:
                break
    panel_w = (rw - left_rel) + 12
    if panel_w < int(145 * sx_hud):
        _INV_CACHE = (now, fp, None)
        return None
    abs_left = max(0, (w - strip_w_max) + left_rel)
    ex1 = max(0, abs_left - 8)
    ex2 = min(w, abs_left + 10)
    if (ex2 - ex1) < 6:
        _INV_CACHE = (now, fp, None)
        return None
    edge_roi = cv2.cvtColor(frame_bgr[y1:y2, ex1:ex2], cv2.COLOR_BGR2GRAY)
    gx = np.abs(cv2.Sobel(edge_roi, cv2.CV_16S, 1, 0, ksize=3))
    if float(np.max(np.mean(gx > 45, axis=0))) < 0.45:
        _INV_CACHE = (now, fp, None)
        return None
    _INV_CACHE = (now, fp, abs_left)
    return abs_left


def is_in_blocked_hud(
    x: int,
    y: int,
    w: int,
    h: int,
    inv_left: Optional[int] = None,
) -> bool:
    """Central DPI/resolution-aware Alfa2 HUD shield covering borders, bars, icons, chat, and Envanter."""
    if is_in_top_right_hud(x, y, w, h):
        return True
    # Scale UP on >1032p / >100% DPI screens; keep exact 1.0x pixel floor on 1920x1032 and smaller
    u = max(1.0, min(2.0, h / 1032.0))
    # Title bar across full width
    if y <= int(round(28 * u)):
        return True
    # Top-left buff icons
    if x <= int(round(415 * u)) and y <= int(round(74 * u)):
        return True
    # Top-center Target HP Panel
    if (w // 2 - int(round(225 * u))) <= x <= (w // 2 + int(round(215 * u))) and y <= int(round(78 * u)):
        return True
    # Left quest / horse icons (Görevler, Binicilik)
    if x <= int(round(105 * u)) and int(round(240 * u)) <= y <= int(round(465 * u)):
        return True
    # Open right-edge Envanter + left tab strip
    if inv_left is not None and x >= max(0, inv_left - int(round(24 * u))) and y >= int(round(225 * u)):
        return True
    # Bottom-left Statü Geliştir + HP/SP orb
    if x <= int(round(145 * u)) and y >= h - int(round(130 * u)):
        return True
    # Bottom quickslot bar
    if y >= h - int(round(56 * u)):
        return True
    # Bottom-center chat area (so clicks never hit whisper/item links)
    if (w // 2 - int(round(365 * u))) <= x <= (w // 2 + int(round(365 * u))) and y >= h - int(round(138 * u)):
        return True
    return False


@dataclass
class Detection:
    x1: int
    y1: int
    x2: int
    y2: int
    score: float
    model_name: str

    @property
    def center(self) -> tuple[int, int]:
        return int((self.x1 + self.x2) // 2), int((self.y1 + self.y2) // 2)

    @property
    def click_point(self) -> tuple[int, int]:
        """Target 62% down the box to hit the solid 3D Metin base rather than top glow aura."""
        return int((self.x1 + self.x2) // 2), int(round(self.y1 + (self.y2 - self.y1) * 0.62))

    @property
    def width(self) -> int:
        return max(0, self.x2 - self.x1)

    @property
    def height(self) -> int:
        return max(0, self.y2 - self.y1)

    @property
    def area(self) -> int:
        return self.width * self.height


class OnnxYoloDetector:
    """Ultralytics YOLOv8 ONNX detector matching wakopik & exported .onnx specs (class_index=0)."""

    def __init__(self, model_path: Path, class_index: int = 0) -> None:
        self.model_path = Path(model_path)
        self.model_name = self.model_path.name
        self.class_index = class_index

        avail = ort.get_available_providers()
        use_cuda = "CUDAExecutionProvider" in avail
        preferred = [p for p in ("CUDAExecutionProvider", "CPUExecutionProvider") if p in avail]
        if not preferred:
            preferred = ["CPUExecutionProvider"]

        cpu_threads = min(6, max(2, (os.cpu_count() or 4) // 2))
        opts = ort.SessionOptions()
        opts.intra_op_num_threads = 2 if use_cuda else cpu_threads
        opts.inter_op_num_threads = 1
        opts.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL

        try:
            self.session = ort.InferenceSession(str(self.model_path), sess_options=opts, providers=preferred)
        except Exception:
            if preferred != ["CPUExecutionProvider"]:
                cpu_opts = ort.SessionOptions()
                cpu_opts.intra_op_num_threads = cpu_threads
                cpu_opts.inter_op_num_threads = 1
                cpu_opts.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
                self.session = ort.InferenceSession(
                    str(self.model_path), sess_options=cpu_opts, providers=["CPUExecutionProvider"]
                )
            else:
                raise

        self.active_providers = self.session.get_providers()
        inp = self.session.get_inputs()[0]
        self.input_name = inp.name
        self.output_name = self.session.get_outputs()[0].name

        shape = inp.shape
        if len(shape) == 4 and isinstance(shape[2], int) and shape[2] > 0:
            self.input_size = int(shape[2])
        else:
            self.input_size = 800

        # Preallocated letterbox & preprocessing buffers (eliminates per-frame allocations)
        s = self.input_size
        self._canvas = np.full((s, s, 3), 114, dtype=np.uint8)
        self._rgb_buf = np.empty((s, s, 3), dtype=np.uint8)
        self._f32_buf = np.empty((s, s, 3), dtype=np.float32)
        self._chw_buf = np.empty((1, 3, s, s), dtype=np.float32)
        self._inv255 = np.float32(1.0 / 255.0)
        self._last_pad: tuple[int, int, int, int] = (-1, -1, -1, -1)

        # Reusable CUDA GPU preprocessing + ONNX Runtime IOBinding state (auto-fallback to CPU if unavailable)
        self._gpu_io_ready: bool = False
        self._gpu_io_failed: bool = False
        self._io_binding = None
        self._gpu_inp = None
        self._gpu_out = None
        self._gpu_out_shape: Optional[tuple[int, ...]] = None
        self._gpu_cls_idx: int = 0
        self._gpu_init_tried: bool = False
        self._gpu_last_pad: tuple[int, int, int, int] = (-1, -1, -1, -1)
        self._torch = None

    @property
    def using_cuda(self) -> bool:
        return "CUDAExecutionProvider" in self.active_providers

    def _ensure_gpu_io(self) -> bool:
        if self._gpu_init_tried:
            return self._gpu_io_ready
        self._gpu_init_tried = True
        if not self.using_cuda:
            return False
        try:
            import torch  # type: ignore

            if not torch.cuda.is_available():
                return False
            out_shape = self.session.get_outputs()[0].shape
            # Determine exact output tensor shape dynamically (e.g. (1, 5, 13125) for 800px)
            if len(out_shape) == 3 and all(isinstance(d, int) and d > 0 for d in out_shape):
                os_tup = (int(out_shape[0]), int(out_shape[1]), int(out_shape[2]))
            else:
                dummy = self.session.run([self.output_name], {self.input_name: self._chw_buf})
                os_tup = tuple(int(x) for x in dummy[0].shape)
            s = self.input_size
            self._gpu_inp = torch.empty((1, 3, s, s), dtype=torch.float32, device="cuda")
            self._gpu_out = torch.empty(os_tup, dtype=torch.float32, device="cuda")
            self._gpu_out_shape = os_tup
            self._gpu_cls_idx = max(0, min(self.class_index, os_tup[1] - 5))
            self._io_binding = self.session.io_binding()
            # Pre-bind static GPU input/output tensor addresses once (eliminates per-call binding overhead)
            self._io_binding.bind_input(
                self.input_name, "cuda", 0, np.float32, tuple(self._gpu_inp.shape), self._gpu_inp.data_ptr()
            )
            self._io_binding.bind_output(
                self.output_name, "cuda", 0, np.float32, self._gpu_out_shape, self._gpu_out.data_ptr()
            )
            self._torch = torch
            self._gpu_io_ready = True
            return True
        except Exception:
            self._gpu_io_ready = False
            self._gpu_io_failed = True
            return False

    def _postprocess_candidates(
        self,
        cx: np.ndarray,
        cy: np.ndarray,
        bw: np.ndarray,
        bh: np.ndarray,
        sel_scores: np.ndarray,
        src_w: int,
        src_h: int,
        scale: float,
        pad_x: int,
        pad_y: int,
        conf_thresh: float,
        nms_thresh: float,
    ) -> list[Detection]:
        if sel_scores.size == 0:
            return []
        x0 = (cx - bw * 0.5 - pad_x) / scale
        y0 = (cy - bh * 0.5 - pad_y) / scale
        w0 = bw / scale
        h0 = bh / scale
        boxes_xywh = [
            [int(round(x)), int(round(y)), max(1, int(round(w))), max(1, int(round(h)))]
            for x, y, w, h in zip(x0, y0, w0, h0)
        ]
        keep = cv2.dnn.NMSBoxes(boxes_xywh, sel_scores.astype(float).tolist(), conf_thresh, nms_thresh)
        if keep is None or len(keep) == 0:
            return []
        dets: list[Detection] = []
        for k in np.asarray(keep).flatten().tolist():
            bx, by, w, h = boxes_xywh[k]
            x1 = max(0, min(src_w - 1, bx))
            y1 = max(0, min(src_h - 1, by))
            x2 = max(x1 + 1, min(src_w, bx + w))
            y2 = max(y1 + 1, min(src_h, by + h))
            dets.append(
                Detection(
                    x1=x1,
                    y1=y1,
                    x2=x2,
                    y2=y2,
                    score=float(sel_scores[k]),
                    model_name=self.model_name,
                )
            )
        return dets

    def _run_gpu_chw(
        self, t_f, offset_x: int, conf_thresh: float, nms_thresh: float
    ) -> list[Detection]:
        """Run letterbox resize + ORT CUDA IOBinding directly on an already-uploaded (1,3,H,W) float CUDA tensor."""
        torch = self._torch
        src_h, src_w = int(t_f.shape[2]), int(t_f.shape[3])
        size = self.input_size
        scale = min(size / src_w, size / src_h)
        new_w = max(1, int(round(src_w * scale)))
        new_h = max(1, int(round(src_h * scale)))
        pad_x = (size - new_w) // 2
        pad_y = (size - new_h) // 2

        rs = torch.nn.functional.interpolate(t_f, size=(new_h, new_w), mode="bilinear", align_corners=False)
        pad_key = (pad_x, pad_y, new_w, new_h)
        if pad_key != self._gpu_last_pad:
            self._gpu_inp.fill_(114.0 / 255.0)
            self._gpu_last_pad = pad_key
        self._gpu_inp[:, :, pad_y : pad_y + new_h, pad_x : pad_x + new_w] = rs
        torch.cuda.synchronize()
        self.session.run_with_iobinding(self._io_binding)

        scores_t = self._gpu_out[0, 4 + self._gpu_cls_idx, :]
        keep_t = scores_t >= float(conf_thresh)
        if not bool(keep_t.any()):
            return []
        cand = self._gpu_out[0, : 5 + self._gpu_cls_idx, keep_t].cpu().numpy()
        dets = self._postprocess_candidates(
            cand[0], cand[1], cand[2], cand[3], cand[4 + self._gpu_cls_idx],
            src_w, src_h, scale, pad_x, pad_y, conf_thresh, nms_thresh,
        )
        if offset_x:
            return [Detection(offset_x + d.x1, d.y1, offset_x + d.x2, d.y2, d.score, d.model_name) for d in dets]
        return dets

    def _upload_frame_to_gpu_chw(self, frame_img: np.ndarray):
        torch = self._torch
        arr = np.ascontiguousarray(frame_img) if not frame_img.flags["C_CONTIGUOUS"] else frame_img
        t_img = torch.from_numpy(arr).to("cuda", non_blocking=True)
        return t_img.flip(-1).permute(2, 0, 1).unsqueeze(0).float().mul_(1.0 / 255.0)

    def _detect_gpu_io(
        self, frame_img: np.ndarray, conf_thresh: float, nms_thresh: float
    ) -> list[Detection]:
        """Run GPU letterbox/BGR->RGB/normalize + pre-bound ORT CUDA IOBinding + GPU confidence filter."""
        t_f = self._upload_frame_to_gpu_chw(frame_img)
        return self._run_gpu_chw(t_f, 0, conf_thresh, nms_thresh)

    def detect_multi_gpu_lr(
        self,
        frame_img: np.ndarray,
        conf_thresh: float = 0.38,
        nms_thresh: float = 0.45,
        t_full=None,
    ) -> Optional[list[Detection]]:
        """Upload frame ONCE to CUDA (or reuse shared t_full) and run full + overlapping L/R 60% scans in VRAM."""
        if not (self._ensure_gpu_io() and not self._gpu_io_failed):
            return None
        try:
            if t_full is None:
                t_full = self._upload_frame_to_gpu_chw(frame_img)
            w = int(t_full.shape[3])
            split_r = int(w * 0.60)
            split_l = int(w * 0.40)
            out = self._run_gpu_chw(t_full, 0, conf_thresh, nms_thresh)
            out.extend(self._run_gpu_chw(t_full[:, :, :, :split_r], 0, conf_thresh, nms_thresh))
            out.extend(self._run_gpu_chw(t_full[:, :, :, split_l:], split_l, conf_thresh, nms_thresh))
            return out
        except Exception:
            self._gpu_io_failed = True
            return None

    def detect(self, frame_bgr: np.ndarray, conf_thresh: float = 0.38, nms_thresh: float = 0.45) -> list[Detection]:
        if frame_bgr is None or frame_bgr.size == 0:
            return []

        if self._ensure_gpu_io() and not self._gpu_io_failed:
            try:
                return self._detect_gpu_io(frame_bgr, conf_thresh, nms_thresh)
            except Exception:
                self._gpu_io_failed = True

        src_h, src_w = frame_bgr.shape[:2]
        size = self.input_size
        scale = min(size / src_w, size / src_h)
        new_w = max(1, int(round(src_w * scale)))
        new_h = max(1, int(round(src_h * scale)))

        resized = cv2.resize(frame_bgr[:, :, :3], (new_w, new_h), interpolation=cv2.INTER_LINEAR)
        pad_x = (size - new_w) // 2
        pad_y = (size - new_h) // 2

        pad_key = (pad_x, pad_y, new_w, new_h)
        if pad_key != self._last_pad:
            self._canvas.fill(114)
            self._last_pad = pad_key
        self._canvas[pad_y : pad_y + new_h, pad_x : pad_x + new_w] = resized

        cv2.cvtColor(self._canvas, cv2.COLOR_BGR2RGB, dst=self._rgb_buf)
        np.multiply(self._rgb_buf, self._inv255, out=self._f32_buf, casting="unsafe")
        np.copyto(self._chw_buf[0], np.transpose(self._f32_buf, (2, 0, 1)))

        outputs = self.session.run([self.output_name], {self.input_name: self._chw_buf})
        if not outputs:
            return []

        out = outputs[0]
        if out.ndim != 3 or out.shape[0] != 1:
            return []

        dims, num_preds = out.shape[1], out.shape[2]
        num_classes = dims - 4
        if num_classes < 1 or num_preds < 1:
            return []

        cls_idx = max(0, min(self.class_index, num_classes - 1))
        scores = out[0, 4 + cls_idx, :]
        mask = scores >= conf_thresh
        if not np.any(mask):
            return []

        idxs = np.nonzero(mask)[0]
        return self._postprocess_candidates(
            out[0, 0, idxs], out[0, 1, idxs], out[0, 2, idxs], out[0, 3, idxs], scores[idxs],
            src_w, src_h, scale, pad_x, pad_y, conf_thresh, nms_thresh,
        )


class MultiModelDetector:
    """Loads selected ONNX models, runs cross-model NMS, applies HUD filters & anti-stuck blacklist."""

    def __init__(self, config: AppConfig) -> None:
        self.config = config
        self._detectors: dict[str, OnnxYoloDetector] = {}
        self._models_lock = threading.RLock()
        self._state_lock = threading.RLock()
        self._blacklist: list[tuple[int, int, float]] = []  # (cx, cy, expire_ts)
        self._pending_tracks: list[list[float | int]] = []  # [cx, cy, width, last_ts, hits, ...]
        self.sync_models(config.active_models)

    def reset_temporal_tracker(self) -> None:
        """Clear 2-frame temporal confirmation tracks (call right after rotating camera)."""
        with self._state_lock:
            self._pending_tracks.clear()

    def filter_temporal_confirmed(
        self,
        detections: list[Detection],
        high_conf: float = 0.48,
        min_hits: int = 2,
        max_age_sec: float = 0.55,
        is_stationary: bool = False,
    ) -> list[Detection]:
        """Confirm detections seen in >= min_hits recent frames (rejects walking monsters on stationary camera)."""
        with self._state_lock:
            now = time.time()
            self._pending_tracks = [t for t in self._pending_tracks if (now - float(t[3])) <= max_age_sec]
            if not detections:
                return []

            confirmed: list[Detection] = []
            used_idx: set[int] = set()
            for d in detections:
                cx, cy = float(d.center[0]), float(d.center[1])
                dw = float(max(12, d.width))
                best_i = -1
                best_dist = 1e9
                for i, tr in enumerate(self._pending_tracks):
                    if i in used_idx:
                        continue
                    tol = max(40.0, 0.75 * max(dw, float(tr[2])))
                    dist = math.hypot(cx - float(tr[0]), cy - float(tr[1]))
                    if dist <= tol and dist < best_dist:
                        best_dist = dist
                        best_i = i

                is_moving_mob = False
                if best_i >= 0:
                    tr = self._pending_tracks[best_i]
                    dt_tr = now - float(tr[3])
                    # Real Metin stones are 100% bolted to the ground (<=3-5px jitter when camera is stationary).
                    # Walking monsters (Buz Adam, Hastalikli, Hayalet Agac) drift >=12px across calm frames!
                    if is_stationary and dt_tr >= 0.06 and best_dist >= max(12.0, 0.30 * dw) and d.score < 0.72:
                        is_moving_mob = True
                        hits = 1
                        d_out = d
                    else:
                        hits = int(tr[4]) + 1
                        # 3D: smooth box coordinates over 2 frames to halve click jitter
                        if hits >= 2 and len(tr) >= 9:
                            sx1 = int(round(0.55 * d.x1 + 0.45 * float(tr[5])))
                            sy1 = int(round(0.55 * d.y1 + 0.45 * float(tr[6])))
                            sx2 = int(round(0.55 * d.x2 + 0.45 * float(tr[7])))
                            sy2 = int(round(0.55 * d.y2 + 0.45 * float(tr[8])))
                            d_out = Detection(x1=sx1, y1=sy1, x2=max(sx1 + 1, sx2), y2=max(sy1 + 1, sy2), score=d.score, model_name=d.model_name)
                        else:
                            d_out = d
                    tr[0] = cx
                    tr[1] = cy
                    tr[2] = dw
                    tr[3] = now
                    tr[4] = hits
                    if len(tr) >= 9:
                        tr[5], tr[6], tr[7], tr[8] = float(d.x1), float(d.y1), float(d.x2), float(d.y2)
                    used_idx.add(best_i)
                else:
                    self._pending_tracks.append([cx, cy, dw, now, 1, float(d.x1), float(d.y1), float(d.x2), float(d.y2)])
                    used_idx.add(len(self._pending_tracks) - 1)
                    hits = 1
                    d_out = d

                if not is_moving_mob and (d.score >= high_conf or hits >= min_hits):
                    confirmed.append(d_out)
            return confirmed

    def sync_models(self, model_names: list[str]) -> list[str]:
        with self._models_lock:
            loaded: list[str] = []
            keep_set = set(model_names)
            for existing in list(self._detectors.keys()):
                if existing not in keep_set:
                    del self._detectors[existing]
            for name in model_names:
                path = MODELS_DIR / name
                if not path.exists():
                    continue
                if name not in self._detectors:
                    if path.suffix.lower() == ".onnx":
                        self._detectors[name] = OnnxYoloDetector(path, class_index=0)
                if name in self._detectors:
                    loaded.append(name)
            return loaded

    @property
    def loaded_model_names(self) -> list[str]:
        with self._models_lock:
            return list(self._detectors.keys())

    @property
    def using_cuda(self) -> bool:
        with self._models_lock:
            return any(getattr(d, "using_cuda", False) for d in self._detectors.values())

    def add_blacklist_spot(self, cx: int, cy: int, duration_sec: float = 18.0) -> None:
        with self._state_lock:
            self._blacklist.append((int(cx), int(cy), time.time() + duration_sec))

    def clear_blacklist(self) -> None:
        with self._state_lock:
            self._blacklist.clear()

    def _prune_blacklist(self) -> None:
        with self._state_lock:
            now = time.time()
            self._blacklist = [(x, y, exp) for (x, y, exp) in self._blacklist if exp > now]

    def is_blacklisted(self, cx: int, cy: int, radius_px: int = 85) -> bool:
        with self._state_lock:
            self._prune_blacklist()
            for bx, by, _ in self._blacklist:
                if math.hypot(cx - bx, cy - by) <= radius_px:
                    return True
            return False

    @staticmethod
    def _is_plausible_stone_box(d: Detection, w: int, h: int) -> bool:
        """Perspective-aware size and aspect-ratio filter to reject tiny noise, tall humanoid mobs & huge tree canopies."""
        if d.width <= 0 or d.height <= 0:
            return False
        sh = max(0.55, h / 1032.0)
        ar = d.height / float(max(1, d.width))
        if ar < 0.68 or ar > 2.05:
            return False
        if d.width > int(w * 0.22) or d.height > int(h * 0.28):
            return False
        if d.y2 >= int(h * 0.52):
            return d.width >= int(22 * sh) and d.height >= int(24 * sh) and d.area >= int(600 * sh * sh)
        if d.y2 >= int(h * 0.34):
            return d.width >= int(15 * sh) and d.height >= int(17 * sh) and d.area >= int(300 * sh * sh)
        return (
            d.width >= max(9, int(10 * sh))
            and d.height >= max(11, int(12 * sh))
            and d.area >= max(120, int(130 * sh * sh))
        )

    @staticmethod
    def _is_foliage_false_positive(
        d: Detection,
        frame_bgr: Optional[np.ndarray],
        full_hsv: Optional[np.ndarray] = None,
    ) -> bool:
        """Reject 2nd-village autumn orange-leaf trees and green trees/bushes while keeping 100% of real Metin stones."""
        if full_hsv is not None:
            ph, pw = full_hsv.shape[:2]
            if ph < 8 or pw < 8:
                return False
            cy1, cy2 = ph // 4, max(ph // 4 + 1, (ph * 3) // 4)
            cx1, cx2 = pw // 4, max(pw // 4 + 1, (pw * 3) // 4)
            hsv = full_hsv[cy1:cy2, cx1:cx2]
        else:
            if frame_bgr is None or frame_bgr.size == 0:
                return False
            fh, fw = frame_bgr.shape[:2]
            x1 = max(0, min(fw - 1, d.x1))
            y1 = max(0, min(fh - 1, d.y1))
            x2 = max(x1 + 1, min(fw, d.x2))
            y2 = max(y1 + 1, min(fh, d.y2))
            patch = frame_bgr[y1:y2, x1:x2]
            ph, pw = patch.shape[:2]
            if ph < 8 or pw < 8:
                return False
            # Inspect central 50% core where the Metin rock/glow sits vs tree leaves
            cy1, cy2 = ph // 4, max(ph // 4 + 1, (ph * 3) // 4)
            cx1, cx2 = pw // 4, max(pw // 4 + 1, (pw * 3) // 4)
            core = patch[cy1:cy2, cx1:cx2]
            hsv = cv2.cvtColor(core, cv2.COLOR_BGR2HSV)
        cH, cS, cV = hsv[:, :, 0], hsv[:, :, 1], hsv[:, :, 2]

        # Vivid autumn orange/gold foliage (2nd-village orange trees: org_yel=0.48..0.90, coreS=176..214, cStone=0.01..0.15)
        org_yel = float(np.mean((cH >= 8) & (cH <= 28) & (cS >= 145) & (cV >= 80)))
        grn_fol = float(np.mean((cH >= 29) & (cH <= 82) & (cS >= 75) & (cV >= 40)))
        c_stone = float(np.mean((cS <= 110) | (cV <= 85) | ((cV >= 220) & (cS <= 145))))
        bright = float(np.mean((cV >= 210) & (cS <= 135)))
        mean_s = float(np.mean(cS))

        if org_yel >= 0.42 and c_stone <= 0.25 and mean_s >= 160.0:
            return True
        if (org_yel + grn_fol) >= 0.65 and c_stone <= 0.25:
            return True
        if grn_fol >= 0.55 and bright <= 0.05:
            return True
        return False

    @staticmethod
    def _is_colorless_rock_or_ice_mob(
        d: Detection,
        frame_bgr: Optional[np.ndarray],
        map_profile: str = "sohan",
        full_hsv: Optional[np.ndarray] = None,
    ) -> bool:
        """Reject colorless white/gray road rocks on all maps, plus Sohan-only white/ice mobs on 'sohan'.

        Measured across 63 real Dec 25-27 frames (73 detections):
          - False positives (white rocks, Yetis, snow mounds): coreS=12.2..26.5, highSat=0.00..0.06, grayWhite=0.73..1.00
          - Blue/purple ice monsters (Buz Adam, Buz Bocegi, Hastalikli Mizrakci): ice>=0.36, warm<=0.09
          - Real Metin stones (incl. Lv.65 Olum & Lv.55 Seytan on bright snow): coreS>=67.8, highSat>=0.12, ice<=0.10
        """
        if full_hsv is None:
            if frame_bgr is None or frame_bgr.size == 0:
                return False
            fh, fw = frame_bgr.shape[:2]
            x1 = max(0, min(fw - 1, d.x1))
            y1 = max(0, min(fh - 1, d.y1))
            x2 = max(x1 + 1, min(fw, d.x2))
            y2 = max(y1 + 1, min(fh, d.y2))
            patch = frame_bgr[y1:y2, x1:x2]
            ph, pw = patch.shape[:2]
            if ph < 8 or pw < 8:
                return False
            full_hsv = cv2.cvtColor(patch, cv2.COLOR_BGR2HSV)
        else:
            ph, pw = full_hsv.shape[:2]
            if ph < 8 or pw < 8:
                return False
        cy1, cy2 = ph // 4, max(ph // 4 + 1, (ph * 3) // 4)
        cx1, cx2 = pw // 4, max(pw // 4 + 1, (pw * 3) // 4)
        core_hsv = full_hsv[cy1:cy2, cx1:cx2]
        core_s = float(np.mean(core_hsv[:, :, 1]))
        f_h, f_s, f_v = full_hsv[:, :, 0], full_hsv[:, :, 1], full_hsv[:, :, 2]
        max_s = int(f_s.max())
        high_sat = float(np.mean(f_s >= 100))
        gray_white = float(np.mean((f_s <= 45) & (f_v >= 120)))

        # Pure white/gray road rocks & snow mounds (applies on all maps)
        if max_s <= 60 and gray_white >= 0.85:
            return True
        if (map_profile or "sohan").strip().lower() == "sohan":
            # Sohan-specific filters: white Yeti/Buz Arslani + blue/purple ice monsters (Buz Adam, Buz Bocegi, Hastalikli)
            if core_s <= 42.0 and high_sat <= 0.08 and gray_white >= 0.55:
                return True
            blue_ice = float(np.mean((f_h >= 85) & (f_h <= 145) & (f_s >= 45)))
            warm_glow = float(np.mean(((f_h <= 26) | (f_h >= 158)) & (f_s >= 95) & (f_v >= 95)))
            if blue_ice >= 0.30 and warm_glow <= 0.10:
                return True
        return False

    def _apply_spatial_filters(
        self,
        merged: list[Detection],
        w: int,
        h: int,
        include_center: bool,
        frame_bgr: Optional[np.ndarray] = None,
    ) -> list[Detection]:
        cx_screen, cy_screen = w * 0.5, h * 0.5
        top_ex = self.config.top_exclude_px
        bot_ex = h - self.config.bottom_exclude_px
        deadzone = max(38.0, float(self.config.center_deadzone_px))
        sx = max(0.55, w / 1920.0)
        sy = max(0.55, h / 1032.0)
        # Mounted player/horse body ellipse at screen center (always excluded unless include_center=True)
        horse_cy = h * 0.535
        horse_rx = 52.0 * sx
        horse_ry = 76.0 * sy

        filtered: list[Detection] = []
        inv_left = detect_right_inventory_left_x(frame_bgr) if frame_bgr is not None and frame_bgr.size > 0 else None
        map_prof = str(getattr(self.config, "map_profile", "sohan") or "sohan")
        has_frame = frame_bgr is not None and frame_bgr.size > 0
        fh, fw = frame_bgr.shape[:2] if has_frame else (0, 0)
        for d in merged:
            if not self._is_plausible_stone_box(d, w, h):
                continue
            dx, dy = d.center
            if dy < top_ex or dy > bot_ex:
                continue
            px, py = d.click_point
            # Exclude ALL Alfa2 non-clickable HUD zones (cheaper than HSV check; run BEFORE HSV!)
            if is_in_blocked_hud(dx, dy, w, h, inv_left=inv_left) or is_in_blocked_hud(px, py, w, h, inv_left=inv_left):
                continue
            if not include_center:
                if math.hypot(dx - cx_screen, dy - cy_screen) < deadzone:
                    continue
                if ((dx - cx_screen) / horse_rx) ** 2 + ((dy - horse_cy) / horse_ry) ** 2 <= 1.0:
                    continue
                if abs(px - cx_screen) <= 36.0 * sx and abs(py - (h * 0.54)) <= 54.0 * sy:
                    continue
            # Single shared HSV conversion per surviving candidate for both foliage and rock/ice checks
            patch_hsv: Optional[np.ndarray] = None
            if has_frame:
                x1 = max(0, min(fw - 1, d.x1))
                y1 = max(0, min(fh - 1, d.y1))
                x2 = max(x1 + 1, min(fw, d.x2))
                y2 = max(y1 + 1, min(fh, d.y2))
                patch = frame_bgr[y1:y2, x1:x2]
                if patch.shape[0] >= 8 and patch.shape[1] >= 8:
                    patch_hsv = cv2.cvtColor(patch, cv2.COLOR_BGR2HSV)
            if self._is_foliage_false_positive(d, frame_bgr, full_hsv=patch_hsv):
                continue
            if self._is_colorless_rock_or_ice_mob(d, frame_bgr, map_profile=map_prof, full_hsv=patch_hsv):
                continue
            filtered.append(d)
        return filtered

    def detect(
        self,
        frame_bgr: np.ndarray,
        conf_thresh: Optional[float] = None,
        nms_thresh: Optional[float] = None,
        apply_filters: bool = True,
        include_center: bool = False,
    ) -> list[Detection]:
        if frame_bgr is None or frame_bgr.size == 0:
            return []
        with self._models_lock:
            det_objs = list(self._detectors.values())
        if not det_objs:
            return []

        conf = self.config.confidence_threshold if conf_thresh is None else conf_thresh
        nms = self.config.nms_threshold if nms_thresh is None else nms_thresh
        h, w = frame_bgr.shape[:2]

        all_dets: list[Detection] = []
        do_lr = self.using_cuda and apply_filters and w >= 1100 and h >= 600
        if do_lr:
            split_r = int(w * 0.60)
            split_l = int(w * 0.40)
            # Upload frame to CUDA VRAM ONCE and share across all active ONNX models (halves H2D traffic on kizil_orman)
            shared_t_full = None
            for det_obj in det_objs:
                if isinstance(det_obj, OnnxYoloDetector):
                    if shared_t_full is None and det_obj._ensure_gpu_io() and not det_obj._gpu_io_failed:
                        try:
                            shared_t_full = det_obj._upload_frame_to_gpu_chw(frame_bgr)
                        except Exception:
                            shared_t_full = None
                    gpu_lr = det_obj.detect_multi_gpu_lr(
                        frame_bgr, conf_thresh=conf, nms_thresh=nms, t_full=shared_t_full
                    )
                    if gpu_lr is not None:
                        all_dets.extend(gpu_lr)
                        continue
                all_dets.extend(det_obj.detect(frame_bgr, conf_thresh=conf, nms_thresh=nms))
                for ox, crop in ((0, frame_bgr[:, :split_r]), (split_l, frame_bgr[:, split_l:])):
                    if crop.size == 0:
                        continue
                    for d in det_obj.detect(crop, conf_thresh=conf, nms_thresh=nms):
                        all_dets.append(
                            Detection(ox + d.x1, d.y1, ox + d.x2, d.y2, d.score, d.model_name)
                        )
        else:
            for det_obj in det_objs:
                all_dets.extend(det_obj.detect(frame_bgr, conf_thresh=conf, nms_thresh=nms))

        filtered: list[Detection] = []
        if all_dets:
            boxes_xywh = [[d.x1, d.y1, max(1, d.width), max(1, d.height)] for d in all_dets]
            scores = [d.score for d in all_dets]
            keep = cv2.dnn.NMSBoxes(boxes_xywh, scores, conf, nms)
            if keep is not None and len(keep) > 0:
                merged = [all_dets[i] for i in np.asarray(keep).flatten().tolist()]
                filtered = (
                    self._apply_spatial_filters(merged, w, h, include_center=include_center, frame_bgr=frame_bgr)
                    if apply_filters
                    else merged
                )
        return filtered

    def select_nearest(
        self,
        detections: list[Detection],
        frame_w: int,
        frame_h: int,
        navigator: Optional[MapNavigator] = None,
        frame_bgr: Optional[np.ndarray] = None,
        max_dist_m: Optional[float] = None,
    ) -> Optional[Detection]:
        if not detections:
            return None
        scale_h = max(0.5, float(frame_h) / 1032.0)
        ranked: list[tuple[int, float, Detection]] = []
        for d in detections:
            if self.is_blacklisted(*d.center):
                continue
            if navigator is not None:
                est, world_xy = navigator.project_stone_world(d, frame_w, frame_h)
                if navigator.is_stone_blacklisted(world_xy, est):
                    continue
            else:
                est = estimate_stone_3d(d, frame_w, frame_h)

            if max_dist_m is not None and est.dist_3d > float(max_dist_m):
                continue

            if est.dist_3d <= 16.5 or d.height >= 58.0 * scale_h:
                tier = 0
            elif est.dist_3d <= 32.0:
                tier = 1
            else:
                tier = 2
            rank_score = est.dist_3d - d.score * 0.6
            ranked.append((tier, rank_score, d))
        if not ranked:
            return None
        ranked.sort(key=lambda item: (item[0], item[1]))
        return ranked[0][2]


_PCT_DIGIT_GLYPHS: dict[str, list[str]] = {
    "0": [".###.", "#...#", "#...#", "#...#", "#...#", "#...#", "#...#", ".###."],
    "1": ["..#.", ".##.", "..#.", "..#.", "..#.", "..#.", "..#.", "####"],
    "2": [".###.", "....#", "....#", "....#", "...#.", "..#..", ".#...", "#####"],
    "3": ["####.", "....#", "....#", ".###.", "....#", "....#", "....#", "####."],
    "4": ["...#.", "..##.", ".#.#.", "#..#.", "#####", "...#.", "...#.", "...#."],
    "5": ["####.", "#....", "#....", "####.", "....#", "....#", "....#", "###.."],
    "6": [".###.", "#....", "#....", "####.", "#..#.", "#..#.", "#..#.", ".##.."],
    "7": ["#####", "....#", "...#.", "...#.", "..#..", "..#..", ".#...", ".#..."],
    "8": [".###.", "#...#", "#...#", ".###.", "#...#", "#...#", "#...#", ".###."],
    "9": [".###.", "#...#", "#...#", "#...#", ".####", "....#", "...#.", ".##.."],
}


class TargetHpPctReader:
    """Fast (<0.25 ms) native Alfa2 bitmap reader for the exact '%XX.X' field left of the HP bar."""

    def __init__(self) -> None:
        self._templates: list[tuple[str, np.ndarray]] = []
        for digit, rows in _PCT_DIGIT_GLYPHS.items():
            arr = np.array([[1.0 if ch == "#" else 0.0 for ch in r] for r in rows], dtype=np.float32)
            self._templates.append((digit, cv2.resize(arr, (6, 8), interpolation=cv2.INTER_LINEAR)))

    def _match(self, mask_u8: np.ndarray) -> tuple[str, float]:
        rz = cv2.resize(mask_u8.astype(np.float32), (6, 8), interpolation=cv2.INTER_LINEAR)
        best_d, best_err = "?", 999.0
        for digit, tmpl in self._templates:
            err = float(np.mean(np.abs(rz - tmpl)))
            if err < best_err:
                best_err = err
                best_d = digit
        # Crisp structural tie-breaker for Alfa2's loop digits ('0', '6', '8', '9')
        gh, gw = mask_u8.shape[:2]
        if best_d in ("0", "6", "8", "9") and gh >= 6 and gw >= 4:
            r_mid1 = max(1, gh // 2 - 1)
            r_mid2 = min(gh - 2, gh // 2)
            mid_bar_mean = max(
                float(np.mean(mask_u8[r_mid1, 1 : gw - 1] > 0)),
                float(np.mean(mask_u8[r_mid2, 1 : gw - 1] > 0)),
            )
            ur_open = int(np.sum(mask_u8[1 : min(gh, 3), -1] > 0)) == 0
            bl_start = max(r_mid2 + 1, gh - 3)
            bl_end = max(bl_start + 1, gh - 1)
            bl_open = int(np.sum(mask_u8[bl_start:bl_end, 0] > 0)) == 0
            if mid_bar_mean >= 0.6:
                if ur_open and not bl_open:
                    best_d = "6"
                elif bl_open and not ur_open:
                    best_d = "9"
                elif not ur_open and not bl_open:
                    best_d = "8"
            elif not ur_open and not bl_open:
                best_d = "0"
        return best_d, best_err

    def _read_mask(self, white: np.ndarray) -> Optional[float]:
        rw = white.shape[1]
        num_l, labels, stats, _ = cv2.connectedComponentsWithStats(white)
        dot_x: Optional[int] = None
        dot_bot: int = 0
        for idx in range(1, num_l):
            cx, cy, cw, ch, area = stats[idx]
            if 1 <= cw <= 2 and 1 <= ch <= 3 and (rw - 18) <= cx <= (rw - 6) and cy >= 6:
                if dot_x is None or cx > dot_x:
                    dot_x = int(cx)
                    dot_bot = int(cy + ch)
        if dot_x is None:
            return None

        right_digs: list[tuple[int, int, int, int, int]] = []
        left_digs: list[tuple[int, int, int, int, int]] = []
        for idx in range(1, num_l):
            cx, cy, cw, ch, area = stats[idx]
            if not (6 <= ch <= 10 and 2 <= cw <= 8 and area >= 6):
                continue
            if abs((cy + ch) - dot_bot) > 2:
                continue
            if cx > dot_x and cx <= dot_x + 12:
                right_digs.append((int(cx), int(cy), int(cw), int(ch), idx))
            elif (dot_x - 36) <= cx < dot_x:
                left_digs.append((int(cx), int(cy), int(cw), int(ch), idx))
        if not right_digs or not left_digs:
            return None

        right_digs.sort(key=lambda t: t[0])
        left_digs.sort(key=lambda t: t[0])
        # Walk left from the decimal dot and stop at any wide gap (avoids grabbing the '%' slash)
        if (dot_x - (left_digs[-1][0] + left_digs[-1][2])) > 5:
            return None
        kept_rev = [left_digs[-1]]
        for prev in reversed(left_digs[:-1]):
            gap = kept_rev[-1][0] - (prev[0] + prev[2])
            if gap > 3 or len(kept_rev) >= 3:
                break
            kept_rev.append(prev)
        left_kept = list(reversed(kept_rev))
        if len(left_kept) == 3:
            g0 = (labels[left_kept[0][1] : left_kept[0][1] + left_kept[0][3], left_kept[0][0] : left_kept[0][0] + left_kept[0][2]] == left_kept[0][4]).astype(np.uint8)
            d0, e0 = self._match(g0)
            if d0 != "1" or e0 > 0.36:
                left_kept = left_kept[1:]

        int_str = ""
        errs: list[float] = []
        for cx, cy, cw, ch, idx in left_kept:
            glyph = (labels[cy : cy + ch, cx : cx + cw] == idx).astype(np.uint8)
            d_ch, err = self._match(glyph)
            int_str += d_ch
            errs.append(err)

        dcx, dcy, dcw, dch, didx = right_digs[0]
        d_glyph = (labels[dcy : dcy + dch, dcx : dcx + dcw] == didx).astype(np.uint8)
        frac_ch, f_err = self._match(d_glyph)
        errs.append(f_err)

        if not errs or (sum(errs) / len(errs)) > 0.38 or max(errs) > 0.50:
            return None
        try:
            val = float(f"{int_str}.{frac_ch}")
            return val if 0.0 <= val <= 100.0 else None
        except ValueError:
            return None

    def read(
        self,
        frame_bgr: np.ndarray,
        bx: int,
        by: int,
        ref_bar_pct: Optional[float] = None,
        scale: float = 1.0,
    ) -> Optional[float]:
        """Read '%XX.X' from [bx-64*s .. bx-3*s, by-5*s .. by+14*s]; normalizes scaled DPI crops to 100%."""
        if frame_bgr is None or frame_bgr.size == 0:
            return None
        h, w = frame_bgr.shape[:2]
        s = max(0.65, min(2.0, float(scale)))
        x1 = max(0, bx - int(round(64 * s)))
        x2 = max(x1 + 1, bx - int(round(3 * s)))
        y1 = max(0, by - int(round(5 * s)))
        y2 = min(h, by + int(round(14 * s)))
        if (x2 - x1) < int(round(30 * s)) or (y2 - y1) < int(round(10 * s)):
            return None
        roi = frame_bgr[y1:y2, x1:x2]
        if abs(s - 1.0) > 0.04:
            roi = cv2.resize(roi_raw := roi, (61, 19), interpolation=cv2.INTER_CUBIC)
        else:
            roi_raw = roi
        b, g, r = cv2.split(roi)
        min_c = np.minimum(np.minimum(r, g), b)
        sat = np.maximum(np.maximum(r, g), b) - min_c

        primary = ((min_c >= 195) & (sat <= 38)).astype(np.uint8)
        val = self._read_mask(primary)
        if val is not None and (ref_bar_pct is None or abs(val - ref_bar_pct) <= 12.0):
            return val

        # Soft-threshold rescue for faint/antialiased digits (e.g. '9' breaking at 195)
        soft = ((min_c >= 165) & (sat <= 55)).astype(np.uint8)
        val2 = self._read_mask(soft)
        if val2 is not None and (ref_bar_pct is None or abs(val2 - ref_bar_pct) <= 12.0):
            return val2

        # DPI > %100 fallback: nearest-neighbor keeps 1-px strokes and decimal dot sharp
        if s > 1.04:
            roi_nn = cv2.resize(roi_raw, (61, 19), interpolation=cv2.INTER_NEAREST)
            bn, gn, rn = cv2.split(roi_nn)
            min_n = np.minimum(np.minimum(rn, gn), bn)
            sat_n = np.maximum(np.maximum(rn, gn), bn) - min_n
            for thr_v, thr_s in ((195, 38), (165, 55)):
                val_n = self._read_mask(((min_n >= thr_v) & (sat_n <= thr_s)).astype(np.uint8))
                if val_n is not None and (ref_bar_pct is None or abs(val_n - ref_bar_pct) <= 12.0):
                    return val_n

        # Never return a reading that grossly contradicts the red bar (e.g. 0.5% on a 90.5% bar)
        if ref_bar_pct is not None:
            return None
        return val


@dataclass
class TargetStatus:
    locked: bool = False
    panel_alive: bool = False
    hp_ratio: float = 0.0
    damage_progressed: bool = False
    last_damage_age_sec: float = 0.0
    abs_hp_ratio: float = 1.0
    hp_pct_ocr: Optional[float] = None
    target_shifted: bool = False
    zero_hp_age_sec: float = 0.0


def _imread_unicode(path: Path, flags: int = cv2.IMREAD_COLOR) -> Optional[np.ndarray]:
    """Read an image safely from Unicode/Turkish Windows paths (cv2.imread fails on 'Masaüstü' etc.)."""
    try:
        buf = np.fromfile(str(path), dtype=np.uint8)
        if buf.size == 0:
            return None
        return cv2.imdecode(buf, flags)
    except Exception:
        return None


class TargetPanelTracker:
    """Stateful top-center target panel anchored to Alfa2's constant [i][X] buttons (100% -> 0% shatter)."""

    def __init__(
        self,
        template_path: Path = TEMPLATES_DIR / "hp_bar.png",
        ix_template_path: Path = TEMPLATES_DIR / "panel_ix.png",
    ) -> None:
        self._tmpl_gray: Optional[np.ndarray] = None
        self._scaled_tmpls: list[tuple[int, int, np.ndarray]] = []
        if template_path.exists():
            img = _imread_unicode(template_path, cv2.IMREAD_GRAYSCALE)
            if img is not None and img.size > 0:
                self._tmpl_gray = img
                th, tw = img.shape[:2]
                for scale in (1.0, 1.25, 1.50, 0.85, 1.15, 0.72, 1.30):
                    sw = max(12, int(round(tw * scale)))
                    sh = max(4, int(round(th * scale)))
                    tmpl = (
                        img
                        if scale == 1.0
                        else cv2.resize(
                            img,
                            (sw, sh),
                            interpolation=cv2.INTER_AREA if scale < 1.0 else cv2.INTER_LINEAR,
                        )
                    )
                    self._scaled_tmpls.append((sw, sh, tmpl))
        self._ix_tmpl_gray: Optional[np.ndarray] = None
        self._scaled_ix_tmpls: list[tuple[float, int, int, np.ndarray]] = []
        if ix_template_path.exists():
            img_ix = _imread_unicode(ix_template_path, cv2.IMREAD_GRAYSCALE)
            if img_ix is not None and img_ix.size > 0:
                self._ix_tmpl_gray = img_ix
                ith, itw = img_ix.shape[:2]
                for scale in (1.0, 1.25, 1.35, 1.50, 0.85, 1.15, 1.75, 2.00):
                    sw = max(10, int(round(itw * scale)))
                    sh = max(8, int(round(ith * scale)))
                    tmpl_ix = (
                        img_ix
                        if scale == 1.0
                        else cv2.resize(
                            img_ix,
                            (sw, sh),
                            interpolation=cv2.INTER_AREA if scale < 1.0 else cv2.INTER_CUBIC,
                        )
                    )
                    self._scaled_ix_tmpls.append((scale, sw, sh, tmpl_ix))
        self._ix_scale: float = 1.0
        self._ix_scale_confirmed: bool = False
        self._ix_scan_counter: int = 0
        self._ix_last_shape: tuple[int, int] = (0, 0)
        self._last_ix_score: float = 0.0
        self._pct_reader = TargetHpPctReader()
        self._lock = threading.RLock()
        self.reset()

    def reset(self) -> None:
        with self._lock:
            self._locked: bool = False
            self._bar_rect: Optional[tuple[int, int, int, int]] = None  # (x, y, w, h) in full frame
            self._ix_pos: Optional[tuple[int, int]] = None  # (ix_x, ix_y)
            self._initial_red_cols: int = 1
            self._full_bar_cols: int = 1
            self._locked_via_template: bool = False
            self._locked_via_ix: bool = False
            self._min_red_cols: int = 1
            self._prev_red_cols: int = 1
            self._initial_hp_pct: Optional[float] = None
            self._min_hp_pct: Optional[float] = None
            self._last_inner_bar_pct: Optional[float] = None
            self._last_damage_ts: float = time.time()
            self._zero_red_since_ts: float = 0.0
            self._ever_damaged: bool = False
            self._frame_patch: Optional[np.ndarray] = None
            self._frame_patch_rect: Optional[tuple[int, int, int, int]] = None  # (x, y, w, h)
            self._static_patches: list[tuple[np.ndarray, tuple[int, int, int, int]]] = []

    @staticmethod
    def _red_mask(bgr: np.ndarray, sat_min: int = 85, val_min: int = 70) -> np.ndarray:
        hsv = cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV)
        m1 = cv2.inRange(hsv, np.array([0, sat_min, val_min]), np.array([14, 255, 255]))
        m2 = cv2.inRange(hsv, np.array([165, sat_min, val_min]), np.array([180, 255, 255]))
        return cv2.bitwise_or(m1, m2)

    @classmethod
    def _measure_ix_inner_bar_pct(cls, frame_bgr: np.ndarray, bx: int, by: int, scale: float = 1.0) -> Optional[float]:
        """Measure Alfa2 [i][X]-anchored inner HP bar fill across interior rows (supports 100%..175% DPI)."""
        if frame_bgr is None or frame_bgr.size == 0:
            return None
        h, w = frame_bgr.shape[:2]
        s = max(0.65, min(2.0, float(scale)))
        y_start = by + max(1, int(round(2 * s)))
        y_end = min(h, by + max(int(round(2 * s)) + 2, int(round(9 * s))))
        x1 = bx + int(round(12 * s))
        x2 = bx + int(round(118 * s))
        span = x2 - x1
        if y_start < 0 or y_start >= h or y_end <= y_start or x1 < 0 or x2 > w or span < 20:
            return None
        roi = frame_bgr[y_start:y_end, x1:x2]
        rm = cls._red_mask(roi, sat_min=80, val_min=65)
        # Compute fill per interior row to ignore 1-px bezel edges (%0) and center specular highlight dips
        row_fills = np.sum(rm > 0, axis=1).astype(np.float32)
        max_fill = float(np.max(row_fills)) if row_fills.size > 0 else 0.0
        if max_fill <= 0.0:
            return 0.0
        solid = row_fills[row_fills >= max_fill * 0.85]
        inner_px = float(np.median(solid)) if solid.size > 0 else max_fill
        return round(min(100.0, max(0.0, (inner_px / float(span)) * 100.0)), 1)

    def _match_ix_anchor(
        self,
        frame_bgr: np.ndarray,
        search_rect: Optional[tuple[int, int, int, int]] = None,
        locked_scale_only: bool = False,
    ) -> tuple[float, int, int]:
        """Multi-scale match for constant [i][X] panel buttons (100%..175% DPI); checks cached scale first (~0.5ms)."""
        if not self._scaled_ix_tmpls or frame_bgr is None or frame_bgr.size == 0:
            return 0.0, 0, 0
        h, w = frame_bgr.shape[:2]
        if search_rect is None:
            sx1, sx2 = int(w * 0.30), int(w * 0.76)
            sy1, sy2 = max(16, int(h * 0.02)), min(h, max(135, int(h * 0.14)))
        else:
            sx1, sy1, sx2, sy2 = search_rect
            sx1, sy1 = max(0, sx1), max(0, sy1)
            sx2, sy2 = min(w, sx2), min(h, sy2)
        bw_s, bh_s = sx2 - sx1, sy2 - sy1
        if bw_s < 16 or bh_s < 10:
            return 0.0, 0, 0
        band_g = cv2.cvtColor(frame_bgr[sy1:sy2, sx1:sx2], cv2.COLOR_BGR2GRAY)

        # Önce son eşleşen ölçeği dene; tek-ölçek kısayolu yalnızca gerçek ölçek bir kez doğrulandıktan sonra aktif (%125/%150 DPI güvenli!)
        ordered = sorted(self._scaled_ix_tmpls, key=lambda item: 0 if abs(item[0] - self._ix_scale) < 0.02 else 1)
        if locked_scale_only and self._ix_scale_confirmed:
            same_scale = [item for item in ordered if abs(item[0] - self._ix_scale) < 0.02]
            if same_scale:
                ordered = same_scale
        single_scale_only = False
        if search_rect is None and not locked_scale_only:
            if (h, w) != self._ix_last_shape:
                self._ix_last_shape = (h, w)
                self._ix_scan_counter = 0
                self._ix_scale_confirmed = False
            if self._ix_scale_confirmed and self._ix_scan_counter > 0 and (self._ix_scan_counter % 6) != 0:
                single_scale_only = True
            self._ix_scan_counter += 1

        best_val, best_x, best_y, best_s = 0.0, 0, 0, self._ix_scale
        for idx_s, (sc, tw, th, tmpl) in enumerate(ordered):
            if bw_s < tw or bh_s < th:
                continue
            res = cv2.matchTemplate(band_g, tmpl, cv2.TM_CCOEFF_NORMED)
            _, max_val, _, max_loc = cv2.minMaxLoc(res)
            val = float(max_val)
            if val > best_val:
                best_val = val
                best_x = sx1 + int(max_loc[0])
                best_y = sy1 + int(max_loc[1])
                best_s = sc
            if val >= 0.68:
                break
            if single_scale_only and idx_s == 0 and val < 0.48:
                break
        if not locked_scale_only:
            if best_val >= 0.56:
                self._ix_scale = best_s
                self._ix_scale_confirmed = True
            elif best_val >= 0.52:
                self._ix_scale = best_s
        self._last_ix_score = best_val
        return best_val, best_x, best_y

    def get_close_button_pos(self, frame_bgr: Optional[np.ndarray] = None) -> Optional[tuple[int, int]]:
        """Return frame-space (x, y) center of the [X] close icon on Alfa2's top-center target panel."""
        with self._lock:
            if frame_bgr is not None and frame_bgr.size > 0:
                h, w = frame_bgr.shape[:2]
                if self._ix_tmpl_gray is None:
                    return None
                if self._locked_via_ix and self._ix_pos is not None:
                    s = self._ix_scale
                    th_ix = int(round(self._ix_tmpl_gray.shape[0] * s))
                    tw_ix = int(round(self._ix_tmpl_gray.shape[1] * s))
                    ox, oy = self._ix_pos
                    pad_x, pad_y = int(round(42 * s)), int(round(6 * s))
                    sc, nx, ny = self._match_ix_anchor(
                        frame_bgr,
                        (ox - pad_x, oy - pad_y, ox + tw_ix + pad_x, oy + th_ix + pad_y),
                        locked_scale_only=True,
                    )
                    if sc >= 0.66:
                        self._ix_pos = (nx, ny)
                        cx = nx + int(round(36 * self._ix_scale))
                        cy = ny + int(round(10 * self._ix_scale))
                        if 0 <= cx < w and 0 <= cy < h:
                            return cx, cy
                sc, nx, ny = self._match_ix_anchor(frame_bgr)
                if sc >= 0.60:
                    self._ix_pos = (nx, ny)
                    cx = nx + int(round(36 * self._ix_scale))
                    cy = ny + int(round(10 * self._ix_scale))
                    if 0 <= cx < w and 0 <= cy < h:
                        return cx, cy
                return None
            if self._locked_via_ix and self._ix_pos is not None:
                return (
                    self._ix_pos[0] + int(round(36 * self._ix_scale)),
                    self._ix_pos[1] + int(round(10 * self._ix_scale)),
                )
            return None

    def _try_lock(self, frame_bgr: np.ndarray, ix_only: bool = False) -> Optional[tuple[int, int, int, int]]:
        h, w = frame_bgr.shape[:2]
        # Primary 2B: Multi-scale [i][X] panel anchor (works across 100%..175% DPI & 100%..1% HP)
        ix_score, ix_x, ix_y = self._match_ix_anchor(frame_bgr)
        if ix_score >= 0.60:
            s = self._ix_scale
            bw = int(round(129 * s))
            bh = max(6, int(round(10 * s)))
            bx = max(0, ix_x - int(round(5 * s)) - bw)
            by = max(0, ix_y + int(round(5 * s)))
            self._locked_via_ix = True
            self._locked_via_template = True
            self._ix_pos = (ix_x, ix_y)
            return bx, by, bw, bh

        self._locked_via_ix = False
        if ix_only and self._ix_tmpl_gray is not None:
            return None

        band_y1 = max(4, min(28, h // 30))
        # Restrict fallback bar scan to actual top target-panel height (never match UI/modal/forest at y=140+)
        band_y2 = min(115, max(70, int(h * 0.115)))
        band_x1 = int(w * 0.28)
        band_x2 = int(w * 0.66)
        if band_x2 - band_x1 < 60 or band_y2 - band_y1 < 20:
            return None
        band = frame_bgr[band_y1:band_y2, band_x1:band_x2]
        if band.size == 0:
            return None

        # Single HSV conversion + fast red pre-check (~0.18 ms): skip heavy 5-scale template matching when no red bar exists!
        hsv_band = cv2.cvtColor(band, cv2.COLOR_BGR2HSV)
        m1 = cv2.inRange(hsv_band, np.array([0, 85, 70]), np.array([14, 255, 255]))
        m2 = cv2.inRange(hsv_band, np.array([165, 85, 70]), np.array([180, 255, 255]))
        mask = cv2.bitwise_or(m1, m2)
        if cv2.countNonZero(mask) < 15:
            return None

        # Candidate A: Pre-cached multi-scale template match against hp_bar.png (runs only when red pixels are present)
        if self._scaled_tmpls:
            band_gray = cv2.cvtColor(band, cv2.COLOR_BGR2GRAY)
            bg_h, bg_w = band_gray.shape[:2]
            for sw, sh, tmpl in self._scaled_tmpls:
                if sw >= bg_w or sh >= bg_h:
                    continue
                res = cv2.matchTemplate(band_gray, tmpl, cv2.TM_CCOEFF_NORMED)
                _, max_val, _, max_loc = cv2.minMaxLoc(res)
                if max_val >= 0.75:
                    self._locked_via_template = True
                    return band_x1 + max_loc[0], band_y1 + max_loc[1], sw, sh

        # Candidate B: Axis-aligned horizontal red HP bar inside a dark UI panel box (reuses hsv_band!)
        kernel = np.ones((1, 5), dtype=np.uint8)
        closed = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, kernel)
        contours, _ = cv2.findContours(closed, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        v_band = hsv_band[:, :, 2]

        best_rect: Optional[tuple[int, int, int, int]] = None
        best_width = 0
        for cnt in contours:
            cx, cy, cw, ch = cv2.boundingRect(cnt)
            if cw < 24 or not (3 <= ch <= 26):
                continue
            if (cw / max(1, ch)) < 2.4:
                continue
            solidity = cv2.contourArea(cnt) / float(max(1, cw * ch))
            if solidity < 0.52:
                continue
            # Require dark 2D UI panel border around the bar (prevents false locks on red roofs, flags, or sky)
            ey1 = max(0, cy - 8)
            ey2 = min(band.shape[0], cy + ch + 8)
            ex1 = max(0, cx - 6)
            ex2 = min(band.shape[1], cx + cw + 6)
            border_v = v_band[ey1:ey2, ex1:ex2]
            if border_v.size > 0:
                dark_frac = float(np.mean(border_v < 95))
                if dark_frac < 0.25:
                    continue
            if cw > best_width:
                best_width = cw
                best_rect = (band_x1 + cx, band_y1 + cy, cw, ch)
        if best_rect is not None:
            self._locked_via_template = False
        return best_rect

    @staticmethod
    def _measure_full_bar_cols(
        frame_bgr: np.ndarray,
        rect: tuple[int, int, int, int],
        red_cols: int,
        via_template: bool,
    ) -> int:
        """Estimate true full HP bar width (resolution-independent) to detect already-damaged stones."""
        bx, by, bw, bh = rect
        if via_template:
            return max(1, red_cols, int(round(bw * 0.965)))
        h, w = frame_bgr.shape[:2]
        sx = max(0.55, w / 1920.0)
        max_scan = int(round(145.0 * sx))
        ry1 = max(0, by)
        ry2 = min(h, by + max(1, bh))
        rx1 = min(w, bx + bw)
        rx2 = min(w, rx1 + max_scan)
        if rx2 <= rx1 or ry2 <= ry1:
            return max(1, red_cols)
        strip_hsv = cv2.cvtColor(frame_bgr[ry1:ry2, rx1:rx2], cv2.COLOR_BGR2HSV)
        dark_empty = (strip_hsv[:, :, 2] < 82) & (strip_hsv[:, :, 1] < 95)
        col_dark_frac = np.mean(dark_empty, axis=0)
        empty_trough_cols = 0
        bright_streak = 0
        for frac in col_dark_frac:
            if float(frac) >= 0.55:
                empty_trough_cols += 1
                bright_streak = 0
            else:
                bright_streak += 1
                if bright_streak >= 3:
                    break
        if empty_trough_cols >= 4:
            cap_full = max(red_cols, int(round(135.0 * sx)))
            total_w = red_cols + empty_trough_cols
            if total_w <= cap_full:
                return max(1, total_w)
        return max(1, red_cols)

    def _capture_static_patch(self, frame_bgr: np.ndarray, bar_rect: tuple[int, int, int, int]) -> None:
        h, w = frame_bgr.shape[:2]
        bx, by, bw, bh = bar_rect
        gray = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2GRAY)

        candidates = [
            # 1. Right bezel beside HP bar (captures Alfa2's [i][X] buttons — 100% inside panel, immune to sky)
            (bx + bw + 3, max(0, by - 7), min(w, bx + bw + 54), min(h, by + bh + 7)),
            # 2. Far-left target-name panel area (excludes %100.0 digits right next to bar)
            (max(0, bx - 175), max(0, by - 7), max(0, bx - 55), min(h, by + bh + 7)),
            # 3. Classic 2-row Metin2 panel header above HP bar (only accepted if dark 2D UI, not bright sky)
            (max(0, bx - 10), max(0, by - 22), min(w, bx + min(bw, 120)), max(0, by - 2)),
        ]

        patches: list[tuple[np.ndarray, tuple[int, int, int, int]]] = []
        for x1, y1, x2, y2 in candidates:
            pw, ph = x2 - x1, y2 - y1
            if pw < 16 or ph < 10:
                continue
            patch = gray[y1:y2, x1:x2]
            if patch.size == 0:
                continue
            if float(np.mean(patch)) < 160.0 and float(np.std(patch)) >= 4.5:
                patches.append((patch.copy(), (x1, y1, pw, ph)))
                if len(patches) >= 2:
                    break

        self._static_patches = patches
        if patches:
            self._frame_patch, self._frame_patch_rect = patches[0]
        else:
            self._frame_patch = None
            self._frame_patch_rect = None

    def extract_name_crop(self, frame_bgr: np.ndarray) -> Optional[np.ndarray]:
        """Extract 3.5x upscaled black-on-white crop of the target name box (reads short & long Alfa2 names accurately)."""
        with self._lock:
            if not self._locked or self._bar_rect is None or frame_bgr is None or frame_bgr.size == 0:
                return None
            bx, by, _bw, bh = self._bar_rect
            s = self._ix_scale if self._locked_via_ix else 1.0
        h, w = frame_bgr.shape[:2]
        y1 = max(0, by - int(round(7 * s)))
        y2 = min(h, by + bh + int(round(7 * s)))
        x1 = max(0, bx - int(round(255 * s)))
        x2 = max(x1 + 1, bx - int(round(12 * s)))
        if (x2 - x1) < 30 or (y2 - y1) < 12:
            return None
        crop = frame_bgr[y1:y2, x1:x2]
        up = cv2.resize(crop, None, fx=3.5, fy=3.5, interpolation=cv2.INTER_CUBIC)
        # Threshold tuned on real Alfa2 panels (reads 'Lv.55 Şeytan Metini', 'Lv.66 Yeti', 'Lv.58 Kızgın Hastal. Mızrakçı', etc.)
        b, g, r = cv2.split(up)
        min_c = np.minimum(np.minimum(r, g), b)
        max_c = np.maximum(np.maximum(r, g), b)
        is_text = (min_c >= 175) & ((max_c - min_c) <= 55)
        out = np.full(up.shape[:2], 255, dtype=np.uint8)
        out[is_text] = 0
        out = cv2.copyMakeBorder(out, 8, 8, 10, 10, cv2.BORDER_CONSTANT, value=255)
        return cv2.cvtColor(out, cv2.COLOR_GRAY2BGR)

    def update(self, frame_bgr: np.ndarray, ix_only: bool = False) -> TargetStatus:
        with self._lock:
            return self._update_locked(frame_bgr, ix_only=ix_only)

    def _update_locked(self, frame_bgr: np.ndarray, ix_only: bool = False) -> TargetStatus:
        if frame_bgr is None or frame_bgr.size == 0:
            return TargetStatus()

        now = time.time()
        h, w = frame_bgr.shape[:2]

        if not self._locked:
            rect = self._try_lock(frame_bgr, ix_only=ix_only)
            if rect is None:
                return TargetStatus(locked=False, panel_alive=False)
            bx, by, bw, bh = rect
            roi = frame_bgr[max(0, by - 1) : min(h, by + bh + 1), max(0, bx) : min(w, bx + bw)]
            red_mask = self._red_mask(roi, sat_min=80, val_min=65)
            red_cols = int(np.sum(np.any(red_mask > 0, axis=0)))
            self._locked = True
            self._bar_rect = rect
            self._initial_red_cols = max(1, red_cols)
            self._full_bar_cols = self._measure_full_bar_cols(frame_bgr, rect, red_cols, self._locked_via_template)
            self._min_red_cols = max(1, red_cols)
            self._prev_red_cols = max(1, red_cols)
            self._last_damage_ts = now
            self._zero_red_since_ts = now if red_cols == 0 else 0.0
            self._ever_damaged = False
            self._capture_static_patch(frame_bgr, rect)
            inner_pct = self._measure_ix_inner_bar_pct(frame_bgr, bx, by, scale=self._ix_scale) if self._locked_via_ix else None
            self._last_inner_bar_pct = inner_pct
            hp_pct = self._pct_reader.read(frame_bgr, bx, by, ref_bar_pct=inner_pct, scale=self._ix_scale) if self._locked_via_ix else None
            self._initial_hp_pct = hp_pct
            self._min_hp_pct = hp_pct
            if hp_pct is not None:
                abs_hp = hp_pct / 100.0
            elif inner_pct is not None:
                abs_hp = inner_pct / 100.0
            else:
                abs_hp = min(1.0, red_cols / float(max(1, self._full_bar_cols)))
            return TargetStatus(
                locked=True,
                panel_alive=True,
                hp_ratio=1.0,
                damage_progressed=False,
                last_damage_age_sec=0.0,
                abs_hp_ratio=abs_hp,
                hp_pct_ocr=hp_pct,
                target_shifted=False,
                zero_hp_age_sec=0.0,
            )

        if self._bar_rect is None:
            self._locked = False
            return TargetStatus(locked=False, panel_alive=False)
        bx, by, bw, bh = self._bar_rect
        target_shifted = False

        # 2B + 1A: If anchored via [i][X], verify panel liveness and track real panel shift (>=14*s px ignores centering jitter)
        ix_alive = False
        if self._locked_via_ix and self._ix_pos is not None and self._ix_tmpl_gray is not None:
            s = self._ix_scale
            th_ix = int(round(self._ix_tmpl_gray.shape[0] * s))
            tw_ix = int(round(self._ix_tmpl_gray.shape[1] * s))
            ox, oy = self._ix_pos
            pad_x, pad_y = int(round(42 * s)), int(round(6 * s))
            ix_sc, nx, ny = self._match_ix_anchor(
                frame_bgr,
                (ox - pad_x, oy - pad_y, ox + tw_ix + pad_x, oy + th_ix + pad_y),
                locked_scale_only=True,
            )
            # Measured: real [i][X] is 0.879-0.900 (100%), 0.789-0.807 (125%), 0.850-0.874 (150%); empty bg max 0.557
            if ix_sc >= 0.66:
                ix_alive = True
                s = self._ix_scale
                shift_thr = max(10, int(round(14 * s)))
                if abs(nx - ox) >= shift_thr:
                    target_shifted = True
                    self._ix_pos = (nx, ny)
                    bw = int(round(129 * s))
                    bh = max(6, int(round(10 * s)))
                    bx = max(0, nx - int(round(5 * s)) - bw)
                    by = max(0, ny + int(round(5 * s)))
                    self._bar_rect = (bx, by, bw, bh)
                elif abs(nx - ox) >= 2:
                    # Quietly follow small centering shift as digits change ('100.0' -> '99.8') without resetting!
                    self._ix_pos = (nx, ny)
                    bw = int(round(129 * s))
                    bh = max(6, int(round(10 * s)))
                    bx = max(0, nx - int(round(5 * s)) - bw)
                    by = max(0, ny + int(round(5 * s)))
                    self._bar_rect = (bx, by, bw, bh)

        ry1 = max(0, by - 2)
        ry2 = min(h, by + bh + 2)
        rx1 = max(0, bx)
        rx2 = min(w, bx + bw)
        if rx2 <= rx1 or ry2 <= ry1:
            return TargetStatus(locked=True, panel_alive=False)

        bar_roi = frame_bgr[ry1:ry2, rx1:rx2]
        red_mask = self._red_mask(bar_roi, sat_min=80, val_min=65)
        red_cols = int(np.sum(np.any(red_mask > 0, axis=0)))
        hp_ratio = min(1.0, red_cols / float(max(1, self._initial_red_cols)))

        # Read exact side '%XX.X' BEFORE updating damage tracking so even a 0.2% drop counts immediately!
        inner_pct = self._measure_ix_inner_bar_pct(frame_bgr, bx, by, scale=self._ix_scale) if (self._locked_via_ix and ix_alive) else None
        self._last_inner_bar_pct = inner_pct
        hp_pct = (
            self._pct_reader.read(frame_bgr, bx, by, ref_bar_pct=inner_pct, scale=self._ix_scale)
            if (self._locked_via_ix and ix_alive)
            else None
        )
        pct_damaged_now = False
        if hp_pct is not None:
            if self._initial_hp_pct is None:
                self._initial_hp_pct = hp_pct
            if self._min_hp_pct is None:
                self._min_hp_pct = hp_pct
            else:
                if hp_pct <= self._min_hp_pct - 0.15:
                    self._min_hp_pct = hp_pct
                    pct_damaged_now = True
                # Real target swap: stone dropped <50% then jumped >=95%, OR dropped <=35% then jumped +25% (AoE-damaged mob)
                elif (self._min_hp_pct < 50.0 and hp_pct >= 95.0) or (
                    self._min_hp_pct <= 35.0 and hp_pct >= (self._min_hp_pct + 25.0)
                ):
                    target_shifted = True
            hp_ratio = min(1.0, hp_pct / max(0.1, float(self._initial_hp_pct)))

        # 1A: Pixel-bar fallback jump check (only if bitmap %XX.X unreadable)
        if hp_pct is None and self._ever_damaged and red_cols >= self._min_red_cols + 18:
            target_shifted = True

        # Treat empty inner bar (0.0%) as empty too so stray red forest leaves near the bezel never freeze zero_hp_age
        bar_effectively_empty = (red_cols == 0) or (
            self._locked_via_ix and inner_pct is not None and inner_pct <= 0.0 and (hp_pct is None or hp_pct <= 0.0)
        )
        if bar_effectively_empty:
            if self._zero_red_since_ts == 0.0:
                self._zero_red_since_ts = now
        else:
            self._zero_red_since_ts = 0.0
        zero_hp_age = (now - self._zero_red_since_ts) if self._zero_red_since_ts > 0.0 else 0.0

        bar_damaged_now = (
            red_cols <= self._min_red_cols - 2 or max(red_cols, self._prev_red_cols) <= self._min_red_cols - 1
        )
        # Trust exact bitmap %XX.X when readable so 1-px red_cols jitter never logs a false hit at %100.0
        real_damage_now = pct_damaged_now if hp_pct is not None else bar_damaged_now
        if bar_damaged_now:
            self._min_red_cols = min(self._min_red_cols, red_cols)
        if real_damage_now:
            self._last_damage_ts = now
            self._ever_damaged = True
        self._prev_red_cols = red_cols

        if self._locked_via_ix and ix_alive:
            panel_alive = True
        elif self._locked_via_ix:
            # Panel was anchored to constant [i][X] buttons — if they vanished, the target panel is genuinely closed!
            panel_alive = False
        else:
            # Fallback static dark-UI bezel/name patches (used for synthetic bars & non-[i][X] themes)
            header_alive = False
            best_patch_val = 0.0
            if self._static_patches:
                for patch, (px, py, pw, ph) in self._static_patches:
                    sy1 = max(0, py - 4)
                    sy2 = min(h, py + ph + 4)
                    sx1 = max(0, px - 10)
                    sx2 = min(w, px + pw + 10)
                    if (sy2 - sy1) >= ph and (sx2 - sx1) >= pw:
                        search_gray = cv2.cvtColor(frame_bgr[sy1:sy2, sx1:sx2], cv2.COLOR_BGR2GRAY)
                        res = cv2.matchTemplate(search_gray, patch, cv2.TM_CCOEFF_NORMED)
                        _, max_val, _, _ = cv2.minMaxLoc(res)
                        if max_val > best_patch_val:
                            best_patch_val = float(max_val)
                        if max_val >= 0.56:
                            header_alive = True
                            break

            if self._static_patches:
                panel_alive = header_alive or (red_cols >= 3 and best_patch_val >= 0.50)
                if not panel_alive:
                    col_solid = np.sum(red_mask > 0, axis=0) >= max(3, int(bh * 0.45))
                    max_contig = 0
                    cur_run = 0
                    for is_solid in col_solid:
                        if is_solid:
                            cur_run += 1
                            if cur_run > max_contig:
                                max_contig = cur_run
                        else:
                            cur_run = 0
                    if max_contig >= max(10, int(bw * 0.08)):
                        panel_alive = True
                if not panel_alive:
                    re_rect = self._try_lock(frame_bgr)
                    if re_rect is not None and abs(re_rect[0] - bx) <= 35 and abs(re_rect[1] - by) <= 12:
                        self._bar_rect = re_rect
                        self._capture_static_patch(frame_bgr, re_rect)
                        target_shifted = True
                        panel_alive = True
            else:
                panel_alive = red_cols >= 2

        # 1B: Hard cap — if red bar stays completely empty for >= 2.5s, panel is dead!
        if zero_hp_age >= 2.5:
            panel_alive = False

        if not panel_alive:
            hp_pct = None
            self._last_inner_bar_pct = None
        elif hp_pct is None and self._locked_via_ix:
            hp_pct = self._pct_reader.read(frame_bgr, bx, by, ref_bar_pct=inner_pct, scale=self._ix_scale)
        if hp_pct is not None:
            abs_hp = hp_pct / 100.0
        elif inner_pct is not None:
            abs_hp = inner_pct / 100.0
        else:
            abs_hp = min(1.0, red_cols / float(max(1, self._full_bar_cols)))
        return TargetStatus(
            locked=True,
            panel_alive=panel_alive,
            hp_ratio=hp_ratio,
            damage_progressed=self._ever_damaged,
            last_damage_age_sec=now - self._last_damage_ts,
            abs_hp_ratio=abs_hp,
            hp_pct_ocr=hp_pct,
            target_shifted=target_shifted,
            zero_hp_age_sec=zero_hp_age,
        )

    def is_visible(self, frame_bgr: np.ndarray) -> bool:
        return self.update(frame_bgr).panel_alive


# Backward-compatible alias
TargetHpBarDetector = TargetPanelTracker


class MotionTracker:
    """Fast (~0.15ms) ROI-only grayscale frame-diff tracker detecting world scrolling and center melee combat."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._prev_rois: Optional[tuple[np.ndarray, np.ndarray, np.ndarray]] = None
        self._prev_shape: Optional[tuple[int, int]] = None

    def reset(self) -> None:
        with self._lock:
            self._prev_rois = None
            self._prev_shape = None

    def update(self, frame_bgr: np.ndarray) -> tuple[bool, bool]:
        if frame_bgr is None or frame_bgr.size == 0:
            return False, False
        h, w = frame_bgr.shape[:2]
        y1, y2 = int(h * 0.30), int(h * 0.45)
        u = max(0.55, min(w / 1920.0, h / 1032.0))
        cx, cy = w // 2, h // 2
        cy1, cy2 = max(0, cy - int(round(145 * u))), min(h, cy + int(round(115 * u)))
        cx1, cx2 = max(0, cx - int(round(135 * u))), min(w, cx + int(round(135 * u)))

        left_g = cv2.cvtColor(frame_bgr[y1:y2, int(w * 0.08) : int(w * 0.22)], cv2.COLOR_BGR2GRAY)
        right_g = cv2.cvtColor(frame_bgr[y1:y2, int(w * 0.78) : int(w * 0.92)], cv2.COLOR_BGR2GRAY)
        center_g = cv2.cvtColor(frame_bgr[cy1:cy2, cx1:cx2], cv2.COLOR_BGR2GRAY)

        with self._lock:
            if self._prev_rois is None or self._prev_shape != (h, w):
                self._prev_rois = (left_g, right_g, center_g)
                self._prev_shape = (h, w)
                return False, False

            prev_l, prev_r, prev_c = self._prev_rois
            self._prev_rois = (left_g, right_g, center_g)

        scroll_mean = 0.5 * (
            float(np.mean(cv2.absdiff(left_g, prev_l))) + float(np.mean(cv2.absdiff(right_g, prev_r)))
        )
        world_scrolling = scroll_mean > 4.0

        center_diff = cv2.absdiff(center_g, prev_c)
        combat_frac = float(np.mean(center_diff > 18)) if center_diff.size > 0 else 0.0
        center_combat_active = combat_frac >= 0.035

        return world_scrolling, center_combat_active
