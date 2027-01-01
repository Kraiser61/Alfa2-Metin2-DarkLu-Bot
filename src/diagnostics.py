"""Read-only GPU/CUDA/ONNX/OCR diagnostic report exporter for DarkLu."""
from __future__ import annotations

import ctypes
from ctypes import wintypes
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


def _is_current_process_admin() -> bool:
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def _is_hwnd_elevated(hwnd: int) -> bool | None:
    """Check whether the process owning hwnd is elevated (admin). Returns None if unknown."""
    try:
        u32 = ctypes.windll.user32
        k32 = ctypes.windll.kernel32
        adv = ctypes.windll.advapi32
        pid = wintypes.DWORD(0)
        u32.GetWindowThreadProcessId(wintypes.HWND(int(hwnd)), ctypes.byref(pid))
        if not pid.value:
            return None
        PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
        TOKEN_QUERY = 0x0008
        TokenElevation = 20
        hproc = k32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid.value)
        if not hproc:
            err = ctypes.get_last_error()
            # Access denied on a visible window when we are non-admin usually indicates elevation/UIPI
            return True if err == 5 else None
        try:
            htok = wintypes.HANDLE()
            if not adv.OpenProcessToken(hproc, TOKEN_QUERY, ctypes.byref(htok)):
                return None
            try:
                elev = wintypes.DWORD(0)
                ret_len = wintypes.DWORD(0)
                ok = adv.GetTokenInformation(
                    htok,
                    TokenElevation,
                    ctypes.byref(elev),
                    ctypes.sizeof(elev),
                    ctypes.byref(ret_len),
                )
                return bool(elev.value) if ok else None
            finally:
                k32.CloseHandle(htok)
        finally:
            k32.CloseHandle(hproc)
    except Exception:
        return None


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
    """Collect read-only environment, GPU, CUDA, ONNX, OCR, config, and live state details."""
    lines: list[str] = []
    add = lines.append

    add("=== DARKLU SISTEM & GPU TANI RAPORU ===")
    add(f"Tarih       : {datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")

    ver_summary = "Bulunamadi"
    ver_path = BASE_DIR / "version.json"
    if ver_path.exists():
        try:
            vj = json.loads(ver_path.read_text(encoding="utf-8-sig", errors="replace"))
            ver_summary = f"{vj.get('version', '?')} (deps_changed={vj.get('deps_changed', False)})"
        except Exception as exc:
            ver_summary = f"Okunamadi ({exc})"
    add(f"Surum       : {ver_summary}")
    add(f"Windows     : {platform.platform()}")
    add(f"Klasor      : {BASE_DIR}")
    add(f"Python      : {sys.executable} ({sys.version.split()[0]})")

    dpi_info = "Bilinmiyor"
    win_info = "Secili degil"
    mon_info = "Bilinmiyor"
    bot_admin = _is_current_process_admin()
    game_admin: bool | None = None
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
            game_admin = _is_hwnd_elevated(int(target_hwnd))
    except Exception:
        pass

    uac_note = ""
    if game_admin is True and not bot_admin:
        uac_note = " [UYARI: Oyun yonetici, bot degil — tiklamalar engellenebilir!]"
    game_admin_s = "Bilinmiyor" if game_admin is None else str(game_admin)
    add(f"Oyun DPI    : {dpi_info}")
    add(f"Oyun Pencere: {win_info}")
    add(f"Monitorler  : {mon_info}")
    add(f"Yonetici    : Bot={bot_admin}, Oyun={game_admin_s}{uac_note}")

    vc_dll = Path(os.environ.get("WINDIR", r"C:\Windows")) / "System32" / "vcruntime140_1.dll"
    add(f"VC++ DLL    : {vc_dll.exists()}")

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

    add("\n--- GPU / CUDA / ONNX OTURUM TESTI ---")
    try:
        sp = importlib.util.find_spec("torch")
        torch_lib = (
            pathlib.Path(next(iter(sp.submodule_search_locations))) / "lib"
            if (sp and sp.submodule_search_locations)
            else None
        )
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
            missing = [n for n in check_dlls if not (torch_lib / n).exists()]
            if not missing:
                add(f"CUDA DLL    : Tam ({len(check_dlls)}/{len(check_dlls)})")
            else:
                add(f"CUDA DLL    : EKSIK -> {missing}")
        else:
            add("CUDA DLL    : torch/lib bulunamadi (CPU kurulum)")

        import onnxruntime as ort  # type: ignore

        disk_models = sorted(p.name for p in MODELS_DIR.glob("*.onnx")) if MODELS_DIR.is_dir() else []
        add(f"ort_ver     : {ort.__version__}")
        add(f"ort_avail   : {ort.get_available_providers()}")
        add(f"disk_models : {disk_models}")

        model_path = MODELS_DIR / "genel.onnx"
        if model_path.exists():
            # Run torch + ORT InferenceSession check in a short-lived subprocess so main bot RAM stays lean
            sub_code = (
                "import os,pathlib,importlib.util,onnxruntime as o;"
                "sp=importlib.util.find_spec('torch');"
                "tl=(pathlib.Path(next(iter(sp.submodule_search_locations)))/'lib') if (sp and sp.submodule_search_locations) else None;"
                "((os.add_dll_directory(str(tl)),os.environ.__setitem__('PATH',str(tl)+os.pathsep+os.environ.get('PATH',''))) if (tl and tl.is_dir()) else None);"
                "s=o.InferenceSession(" + repr(str(model_path)) + ",providers=['CUDAExecutionProvider','CPUExecutionProvider']);"
                "print('ACTIVE_PROVIDERS:',s.get_providers());"
                "exec(\"try:\\n import torch\\n print('TORCH:',torch.__version__,'cuda_build=',torch.version.cuda,'cuda_avail=',torch.cuda.is_available())\\nexcept Exception as e:\\n print('TORCH_ERR:',e)\")"
            )
            add("session_test:\n" + _run_text([sys.executable, "-c", sub_code], timeout_sec=30.0))
        else:
            add("session_test: genel.onnx bulunamadi")
    except Exception:
        add("ORT HATA:\n" + traceback.format_exc().strip())

    add("\n--- OCR DURUMU ---")
    try:
        from .captcha_qa.ocr_engine import OCREngine

        inst = getattr(OCREngine, "_instance", None)
        if inst is None:
            add("RapidOCR    : Henuz yuklenmedi (beklemede)")
        else:
            add(f"RapidOCR    : kind={inst.kind}, device={inst.device}, using_cuda={inst.using_cuda}")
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

    upd_log = LOGS_DIR / "update.log"
    if upd_log.exists():
        try:
            upd_lines = [ln for ln in upd_log.read_text(encoding="utf-8", errors="replace").splitlines() if ln.strip()]
            if upd_lines:
                add("\n--- UPDATE.LOG (SON 15 SATIR) ---")
                add("\n".join(upd_lines[-15:]))
        except Exception:
            pass

    add("\n--- APP.LOG (SON 100 SATIR) ---")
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
