"""Read-only GPU/CUDA/ONNX/OCR diagnostic report exporter for DarkLu."""
from __future__ import annotations

import ctypes
import datetime
import importlib.util
import json
import os
import pathlib
import platform
import subprocess
import sys
import traceback
from pathlib import Path

from .config import BASE_DIR, CONFIG_PATH, LOGS_DIR, MODELS_DIR


def get_real_desktop_dir() -> Path:
    """Resolve Windows' active Desktop directory (handles localized/redirected desktops)."""
    try:
        buf = ctypes.create_unicode_buffer(260)
        # CSIDL_DESKTOPDIRECTORY = 0x0010
        res = ctypes.windll.shell32.SHGetFolderPathW(0, 0x0010, 0, 0, buf)
        if res == 0 and buf.value:
            p = Path(buf.value)
            if p.is_dir():
                return p
    except Exception:
        pass
    p_def = Path(os.environ.get("USERPROFILE", str(Path.home()))) / "Desktop"
    return p_def if p_def.is_dir() else Path.home()


def _run_text(cmd: list[str], timeout_sec: float = 15.0) -> str:
    try:
        creationflags = int(getattr(subprocess, "CREATE_NO_WINDOW", 0))
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout_sec,
            creationflags=creationflags,
        )
        out = (proc.stdout or "") + (("\n[STDERR]\n" + proc.stderr) if (proc.stderr or "").strip() else "")
        return f"(exit={proc.returncode})\n{out.strip()}"
    except Exception as exc:
        return f"HATA: {exc}"


def collect_diagnostics_text(
    target_hwnd: int | None = None,
    recent_events: list[str] | None = None,
    recent_bot_events: list[str] | None = None,
    engine_state: dict[str, object] | None = None,
) -> str:
    """Collect read-only environment, GPU, CUDA, ONNX, RapidOCR, and log details."""
    lines: list[str] = []
    add = lines.append

    add("=== DARKLU SISTEM & GPU TANI RAPORU ===")
    add(f"Tarih       : {datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    add(f"Windows     : {platform.platform()}")
    add(f"Klasor      : {BASE_DIR}")
    add(f"Python      : {sys.executable} ({sys.version.split()[0]})")

    dpi_info = "Bilinmiyor"
    win_info = "Secili degil"
    mon_info = "Bilinmiyor"
    try:
        u32 = ctypes.windll.user32
        mon_cnt = int(u32.GetSystemMetrics(80))  # SM_CMONITORS
        vx = int(u32.GetSystemMetrics(76))
        vy = int(u32.GetSystemMetrics(77))
        vw = int(u32.GetSystemMetrics(78))
        vh = int(u32.GetSystemMetrics(79))
        mon_info = f"{mon_cnt} monitor (sanal={vw}x{vh} @ {vx},{vy})"
        if target_hwnd:
            raw_dpi = int(u32.GetDpiForWindow(int(target_hwnd)))
            if raw_dpi > 0:
                dpi_info = f"%{int(round((raw_dpi / 96.0) * 100.0))} (dpi={raw_dpi})"
            from .window_capture import get_client_screen_rect, get_window_title

            rect = get_client_screen_rect(int(target_hwnd))
            title = get_window_title(int(target_hwnd))
            if rect is not None:
                rl, rt, rw, rh = rect
                win_info = f"{rw}x{rh} @ ({rl},{rt}) | baslik={title!r}"
            else:
                win_info = f"Konum alinamadi | baslik={title!r}"
    except Exception:
        pass
    add(f"Oyun DPI    : {dpi_info}")
    add(f"Oyun Pencere: {win_info}")
    add(f"Monitorler  : {mon_info}")

    vc_dll = Path(os.environ.get("WINDIR", r"C:\Windows")) / "System32" / "vcruntime140_1.dll"
    add(f"VC++ DLL    : {vc_dll.exists()} ({vc_dll})")

    add("\n--- VERSION.JSON ---")
    ver_path = BASE_DIR / "version.json"
    if ver_path.exists():
        try:
            add(ver_path.read_text(encoding="utf-8-sig", errors="replace").strip())
        except Exception as exc:
            add(f"Okunamadi: {exc}")
    else:
        add("Bulunamadi")

    add("\n--- NVIDIA-SMI ---")
    nv_smi = "nvidia-smi"
    nv_prog = Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "NVIDIA Corporation" / "NVSMI" / "nvidia-smi.exe"
    if nv_prog.exists():
        nv_smi = str(nv_prog)
    add(_run_text([nv_smi, "--query-gpu=name,driver_version,memory.total", "--format=csv"], timeout_sec=10.0))

    add("\n--- PIP PAKETLERI ---")
    pip_out = _run_text([sys.executable, "-m", "pip", "list"], timeout_sec=20.0)
    keep_keys = ("onnx", "torch", "rapid", "nvidia", "cuda", "numpy", "opencv", "pillow", "mss")
    filtered = [ln for ln in pip_out.splitlines() if any(k in ln.lower() for k in keep_keys) or ln.startswith("(exit=")]
    add("\n".join(filtered) if filtered else pip_out)

    add("\n--- TORCH & CUDA DLL KONTROLU ---")
    try:
        sp = importlib.util.find_spec("torch")
        add(f"torch_spec  : {bool(sp)}")
        torch_lib = None
        if sp and sp.submodule_search_locations:
            torch_lib = pathlib.Path(next(iter(sp.submodule_search_locations))) / "lib"
        add(f"torch_lib   : {torch_lib}")
        if torch_lib and torch_lib.is_dir():
            check_dlls = [
                "cublasLt64_12.dll",
                "cublas64_12.dll",
                "cudart64_12.dll",
                "cudnn64_9.dll",
                "cudnn_ops64_9.dll",
                "cusparse64_12.dll",
                "cufft64_11.dll",
                "nvrtc64_120_0.dll",
            ]
            dll_map = {n: (torch_lib / n).exists() for n in check_dlls}
            add(f"dlls        : {dll_map}")
            try:
                os.add_dll_directory(str(torch_lib))
                os.environ["PATH"] = str(torch_lib) + os.pathsep + os.environ.get("PATH", "")
            except Exception as exc:
                add(f"add_dll_dir err: {exc}")
        import torch  # type: ignore

        add(f"torch_ver   : {torch.__version__}")
        add(f"cuda_build  : {torch.version.cuda}")
        add(f"cuda_avail  : {torch.cuda.is_available()}")
        if torch.cuda.is_available():
            add(f"gpu_name    : {torch.cuda.get_device_name(0)}")
    except Exception:
        add("TORCH HATA:\n" + traceback.format_exc().strip())

    add("\n--- ONNX RUNTIME & MODEL OTURUM TESTI ---")
    try:
        import onnxruntime as ort  # type: ignore

        add(f"ort_ver     : {ort.__version__}")
        add(f"ort_file    : {ort.__file__}")
        add(f"ort_avail   : {ort.get_available_providers()}")
        model_path = MODELS_DIR / "genel.onnx"
        add(f"model_exists: {model_path.exists()} ({model_path})")
        if model_path.exists():
            sub_code = (
                "import os,pathlib,importlib.util,onnxruntime as o;"
                "sp=importlib.util.find_spec('torch');"
                "tl=(pathlib.Path(next(iter(sp.submodule_search_locations)))/'lib') if (sp and sp.submodule_search_locations) else None;"
                "((os.add_dll_directory(str(tl)),os.environ.__setitem__('PATH',str(tl)+os.pathsep+os.environ.get('PATH',''))) if (tl and tl.is_dir()) else None);"
                "s=o.InferenceSession(" + repr(str(model_path)) + ",providers=['CUDAExecutionProvider','CPUExecutionProvider']);"
                "print('ACTIVE_PROVIDERS:',s.get_providers())"
            )
            add("session_test:\n" + _run_text([sys.executable, "-c", sub_code], timeout_sec=30.0))
    except Exception:
        add("ORT HATA:\n" + traceback.format_exc().strip())

    add("\n--- RAPIDOCR DURUMU ---")
    try:
        from .captcha_qa.ocr_engine import OCREngine

        inst = getattr(OCREngine, "_instance", None)
        if inst is None:
            add("OCREngine   : Henuz yuklenmedi (beklemede)")
        else:
            add(f"OCREngine   : kind={inst.kind}, device={inst.device}, using_cuda={inst.using_cuda}")
        add(f"can_use_cuda: {OCREngine._can_use_cuda()}")
    except Exception:
        add("OCR HATA:\n" + traceback.format_exc().strip())

    add("\n--- CONFIG (TUM AYARLAR) ---")
    if CONFIG_PATH.exists():
        try:
            cfg = json.loads(CONFIG_PATH.read_text(encoding="utf-8-sig"))
            out_cfg = {}
            for k, v in cfg.items():
                if k == "bot_check_keywords" and isinstance(v, list):
                    out_cfg[k] = f"({len(v)} kelime)"
                else:
                    out_cfg[k] = v
            add(json.dumps(out_cfg, ensure_ascii=False, indent=2))
        except Exception as exc:
            add(f"Okunamadi: {exc}")
    else:
        add("Bulunamadi")

    if engine_state:
        add("\n--- MOTOR & HEDEF PANEL ANLIK DURUMU ---")
        add(json.dumps(engine_state, ensure_ascii=False, indent=2, default=str))

    if recent_bot_events is not None:
        add(f"\n--- CANLI DEBUGGER: BOT KONTROL ({len(recent_bot_events[-200:])} satir) ---")
        add("\n".join(recent_bot_events[-200:]) if recent_bot_events else "(bos)")

    if recent_events is not None:
        add(f"\n--- CANLI DEBUGGER: OLAY GUNLUGU ({len(recent_events[-200:])} satir) ---")
        add("\n".join(recent_events[-200:]) if recent_events else "(bos)")

    add("\n--- LOG (SON 100 SATIR) ---")
    log_path = LOGS_DIR / "app.log"
    if log_path.exists():
        try:
            raw_lines = log_path.read_text(encoding="utf-8", errors="replace").splitlines()
            add("\n".join(raw_lines[-100:]))
        except Exception as exc:
            add(f"Okunamadi: {exc}")
    else:
        add("app.log bulunamadi")

    return "\n".join(lines) + "\n"


def save_diagnostics_to_path(
    out_path: Path | str,
    target_hwnd: int | None = None,
    recent_events: list[str] | None = None,
    recent_bot_events: list[str] | None = None,
    engine_state: dict[str, object] | None = None,
) -> Path:
    """Write diagnostic report to the user-selected file path."""
    dest = Path(out_path)
    dest.parent.mkdir(parents=True, exist_ok=True)
    report = collect_diagnostics_text(
        target_hwnd=target_hwnd,
        recent_events=recent_events,
        recent_bot_events=recent_bot_events,
        engine_state=engine_state,
    )
    dest.write_text(report, encoding="utf-8")
    return dest


def save_diagnostics_to_desktop(target_hwnd: int | None = None, filename: str = "DarkLu_Tani.txt") -> Path:
    """Write diagnostic report directly to the active Windows Desktop."""
    return save_diagnostics_to_path(get_real_desktop_dir() / filename, target_hwnd=target_hwnd)
