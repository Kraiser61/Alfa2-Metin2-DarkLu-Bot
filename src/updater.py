"""GitHub Release updater for Alfa2 / Metin2 DarkLu Bot."""
from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional

from .config import BASE_DIR

logger = logging.getLogger(__name__)

DEFAULT_REPO = "Kraiser61/Alfa2-Metin2-DarkLu-Bot"
DEFAULT_VERSION_URL = f"https://github.com/{DEFAULT_REPO}/releases/latest/download/version.json"
ALLOWED_UPDATE_HOSTS = {"github.com", "objects.githubusercontent.com", "codeload.github.com"}
USER_AGENT = "DarkLu-Updater/1.0"
VERSION_FILE = BASE_DIR / "version.json"


@dataclass
class LocalManifest:
    version: str = "0.0.0"
    repo: str = DEFAULT_REPO
    version_url: str = DEFAULT_VERSION_URL


@dataclass
class UpdateCheckResult:
    has_update: bool
    local_version: str
    remote_version: str = ""
    zip_url: str = ""
    sha256: str = ""
    notes: str = ""
    deps_changed: bool = False
    manifest_raw: str = ""
    error: Optional[str] = None


def parse_version_tuple(ver: str) -> tuple[int, ...]:
    """Parse a version string like 'v4.0.8' into a comparable integer tuple (4, 0, 8)."""
    cleaned = (ver or "").strip().lstrip("vV")
    nums = [int(x) for x in re.findall(r"\d+", cleaned)]
    return tuple(nums) if nums else (0,)


def is_remote_newer(local_ver: str, remote_ver: str) -> bool:
    """Return True if remote_ver is strictly greater than local_ver."""
    loc = list(parse_version_tuple(local_ver))
    rem = list(parse_version_tuple(remote_ver))
    max_len = max(len(loc), len(rem))
    loc.extend([0] * (max_len - len(loc)))
    rem.extend([0] * (max_len - len(rem)))
    return tuple(rem) > tuple(loc)


def load_local_manifest(path: Path = VERSION_FILE) -> LocalManifest:
    """Read local version.json if available, falling back to repository defaults."""
    if not path.exists():
        return LocalManifest()
    try:
        raw = json.loads(path.read_text(encoding="utf-8-sig"))
        ver = str(raw.get("version") or "0.0.0").strip().lstrip("vV")
        repo = str(raw.get("repo") or DEFAULT_REPO).strip()
        ver_url = str(raw.get("version_url") or DEFAULT_VERSION_URL).strip()
        if not _is_allowed_https_url(ver_url):
            ver_url = DEFAULT_VERSION_URL
        return LocalManifest(version=ver or "0.0.0", repo=repo or DEFAULT_REPO, version_url=ver_url)
    except Exception as exc:
        logger.warning("Failed to read local version.json: %s", exc)
        return LocalManifest()


def _is_allowed_https_url(url: str) -> bool:
    try:
        parsed = urllib.parse.urlparse(url)
        if parsed.scheme.lower() != "https":
            return False
        host = (parsed.hostname or "").lower()
        return host in ALLOWED_UPDATE_HOSTS
    except Exception:
        return False


def _with_cache_buster(url: str) -> str:
    sep = "&" if "?" in url else "?"
    return f"{url}{sep}_cb={int(time.time())}"


def check_for_updates(timeout_sec: float = 15.0) -> UpdateCheckResult:
    """Fetch latest version.json from GitHub Releases and compare with local version."""
    local = load_local_manifest()
    req_url = _with_cache_buster(local.version_url)
    req = urllib.request.Request(req_url, headers={"User-Agent": USER_AGENT, "Cache-Control": "no-cache"})
    try:
        with urllib.request.urlopen(req, timeout=timeout_sec) as resp:
            raw_bytes = resp.read()
    except urllib.error.HTTPError as exc:
        return UpdateCheckResult(
            has_update=False,
            local_version=local.version,
            error=f"Sunucu hatası (HTTP {exc.code}). Daha sonra tekrar deneyin.",
        )
    except urllib.error.URLError:
        return UpdateCheckResult(
            has_update=False,
            local_version=local.version,
            error="GitHub sunucusuna bağlanılamadı. İnternet bağlantınızı kontrol edin.",
        )
    except Exception as exc:
        return UpdateCheckResult(
            has_update=False,
            local_version=local.version,
            error=f"Bağlantı hatası: {exc}",
        )

    try:
        manifest_raw = raw_bytes.decode("utf-8-sig")
        data = json.loads(manifest_raw)
    except Exception:
        return UpdateCheckResult(
            has_update=False,
            local_version=local.version,
            error="Sürüm bilgisi okunamadı (geçersiz JSON).",
        )

    remote_ver = str(data.get("version") or "").strip().lstrip("vV")
    zip_url = str(data.get("zip_url") or "").strip()
    sha256 = str(data.get("sha256") or "").strip().upper()
    notes = str(data.get("notes") or "").strip()
    deps_changed = bool(data.get("deps_changed", False))

    if not remote_ver:
        return UpdateCheckResult(
            has_update=False,
            local_version=local.version,
            error="Uzak sürüm numarası bulunamadı.",
        )

    newer = is_remote_newer(local.version, remote_ver)
    if newer and not _is_allowed_https_url(zip_url):
        return UpdateCheckResult(
            has_update=False,
            local_version=local.version,
            remote_version=remote_ver,
            error="Güncelleme indirme bağlantısı geçersiz veya güvensiz.",
        )

    return UpdateCheckResult(
        has_update=newer,
        local_version=local.version,
        remote_version=remote_ver,
        zip_url=zip_url,
        sha256=sha256,
        notes=notes,
        deps_changed=deps_changed,
        manifest_raw=manifest_raw,
    )


def _compute_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest().upper()


def _safe_extract_zip(zip_path: Path, stage_dir: Path, cancel_event: Optional[threading.Event] = None) -> None:
    stage_root = stage_dir.resolve()
    with zipfile.ZipFile(zip_path, "r") as zf:
        for info in zf.infolist():
            if cancel_event is not None and cancel_event.is_set():
                raise InterruptedError("İptal edildi.")
            dest = (stage_root / info.filename).resolve()
            try:
                dest.relative_to(stage_root)
            except ValueError as exc:
                raise ValueError(f"Arşivde geçersiz dosya yolu: {info.filename}") from exc
            if info.is_dir():
                dest.mkdir(parents=True, exist_ok=True)
                continue
            dest.parent.mkdir(parents=True, exist_ok=True)
            with zf.open(info, "r") as src_f, dest.open("wb") as out_f:
                shutil.copyfileobj(src_f, out_f, length=65536)


def download_and_stage_update(
    info: UpdateCheckResult,
    on_progress: Optional[Callable[[int, int, str], None]] = None,
    cancel_event: Optional[threading.Event] = None,
    target_dir: Path = BASE_DIR,
) -> tuple[Path, Path]:
    """Download, verify SHA-256, and extract patch zip to a temporary stage directory.

    Returns (temp_dir, stage_dir). Caller is responsible for cleaning up temp_dir on failure/cancel.
    """
    if not _is_allowed_https_url(info.zip_url):
        raise ValueError("Güncelleme indirme bağlantısı geçersiz.")

    temp_dir = Path(tempfile.mkdtemp(prefix="darklu_upd_"))
    try:
        zip_path = temp_dir / "darklu_patch.zip"
        stage_dir = temp_dir / "stage"
        stage_dir.mkdir(parents=True, exist_ok=True)

        req = urllib.request.Request(info.zip_url, headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(req, timeout=30) as resp, zip_path.open("wb") as out_f:
            total_hdr = resp.headers.get("Content-Length")
            total = int(total_hdr) if total_hdr and total_hdr.isdigit() else 0
            downloaded = 0
            last_cb = 0.0
            while True:
                if cancel_event is not None and cancel_event.is_set():
                    raise InterruptedError("İptal edildi.")
                chunk = resp.read(32768)
                if not chunk:
                    break
                out_f.write(chunk)
                downloaded += len(chunk)
                now = time.monotonic()
                if on_progress is not None and (now - last_cb >= 0.06 or (total > 0 and downloaded >= total)):
                    last_cb = now
                    on_progress(downloaded, total, "İndiriliyor...")

        if cancel_event is not None and cancel_event.is_set():
            raise InterruptedError("İptal edildi.")

        if info.sha256:
            if on_progress is not None:
                on_progress(1, 1, "Dosya doğrulanıyor...")
            actual_hash = _compute_sha256(zip_path)
            if actual_hash != info.sha256.upper():
                raise ValueError("İndirilen dosyanın doğrulama özeti (SHA-256) eşleşmedi.")

        if on_progress is not None:
            on_progress(1, 1, "Dosyalar hazırlanıyor...")
        _safe_extract_zip(zip_path, stage_dir, cancel_event=cancel_event)

        # Preserve existing user config.json and maps/ just like DarkLu_Setup.exe
        staged_cfg = stage_dir / "config.json"
        if staged_cfg.exists() and (target_dir / "config.json").exists():
            staged_cfg.unlink()
        staged_maps = stage_dir / "maps"
        if staged_maps.exists() and (target_dir / "maps").exists():
            shutil.rmtree(staged_maps, ignore_errors=True)

        # Persist the exact remote manifest (with pinned sha256) into staged version.json
        if info.manifest_raw:
            (stage_dir / "version.json").write_text(info.manifest_raw, encoding="utf-8")

        return temp_dir, stage_dir
    except Exception:
        shutil.rmtree(temp_dir, ignore_errors=True)
        raise


def _ps_single_quote(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


def _resolve_relaunch_python(target_dir: Path) -> Path:
    venv_pyw = target_dir / ".venv" / "Scripts" / "pythonw.exe"
    if venv_pyw.exists():
        return venv_pyw
    venv_py = target_dir / ".venv" / "Scripts" / "python.exe"
    if venv_py.exists():
        return venv_py
    exe = Path(sys.executable)
    if exe.name.lower() == "python.exe":
        sibling_pyw = exe.with_name("pythonw.exe")
        if sibling_pyw.exists():
            return sibling_pyw
    return exe


def launch_apply_and_restart(
    temp_dir: Path,
    stage_dir: Path,
    deps_changed: bool = False,
    target_dir: Path = BASE_DIR,
    parent_pid: Optional[int] = None,
) -> Path:
    """Spawn a detached hidden PowerShell helper that waits for exit, applies files, and relaunches DarkLu."""
    pid = os.getpid() if parent_pid is None else int(parent_pid)
    relaunch_py = _resolve_relaunch_python(target_dir)
    venv_py = target_dir / ".venv" / "Scripts" / "python.exe"
    main_py = target_dir / "main.py"
    log_dir = target_dir / "logs"
    log_path = log_dir / "update.log"
    log_dir.mkdir(parents=True, exist_ok=True)

    ps_script_path = temp_dir / "apply_update.ps1"
    ps_content = f"""$ErrorActionPreference = "Stop"
$parentPid   = {pid}
$stageDir    = {_ps_single_quote(str(stage_dir))}
$targetDir   = {_ps_single_quote(str(target_dir))}
$tempDir     = {_ps_single_quote(str(temp_dir))}
$relaunchPy  = {_ps_single_quote(str(relaunch_py))}
$venvPy      = {_ps_single_quote(str(venv_py))}
$mainPy      = {_ps_single_quote(str(main_py))}
$logPath     = {_ps_single_quote(str(log_path))}
$depsChanged = {'$true' if deps_changed else '$false'}

function Write-Log([string]$msg) {{
    try {{
        $ts = Get-Date -Format "yyyy-MM-dd HH:mm:ss"
        $dir = Split-Path -Parent $logPath
        if (-not (Test-Path -LiteralPath $dir)) {{ New-Item -ItemType Directory -Path $dir -Force | Out-Null }}
        Add-Content -LiteralPath $logPath -Value "[$ts] $msg" -Encoding UTF8
    }} catch {{ }}
}}

try {{
    Write-Log "Guncelleme uygulayici basladi (PID bekleniyor: $parentPid)."
    $deadline = (Get-Date).AddSeconds(20)
    while ((Get-Date) -lt $deadline) {{
        $p = Get-Process -Id $parentPid -ErrorAction SilentlyContinue
        if ($null -eq $p) {{ break }}
        Start-Sleep -Milliseconds 200
    }}
    Start-Sleep -Milliseconds 350

    # Copy all staged files over targetDir with brief retries for lingering locks
    $files = Get-ChildItem -LiteralPath $stageDir -Recurse -File
    foreach ($f in $files) {{
        $rel = $f.FullName.Substring($stageDir.Length).TrimStart('\\', '/')
        $dst = Join-Path $targetDir $rel
        # Preserve existing user configuration and learned map data on updates
        $relNorm = $rel.Replace('/', '\\').ToLowerInvariant()
        if ((($relNorm -eq 'config.json') -or $relNorm.StartsWith('maps\\')) -and (Test-Path -LiteralPath $dst)) {{
            continue
        }}
        $dstDir = Split-Path -Parent $dst
        if (-not (Test-Path -LiteralPath $dstDir)) {{
            New-Item -ItemType Directory -Path $dstDir -Force | Out-Null
        }}
        $copied = $false
        for ($i = 0; $i -lt 6; $i++) {{
            try {{
                Copy-Item -LiteralPath $f.FullName -Destination $dst -Force
                $copied = $true
                break
            }} catch {{
                Start-Sleep -Milliseconds 300
            }}
        }}
        if (-not $copied) {{
            throw "Dosya kopyalanamadi: $rel"
        }}
    }}
    Write-Log "Tum dosyalar kopyalandi ($($files.Count) dosya)."

    if ($depsChanged -and (Test-Path -LiteralPath $venvPy)) {{
        try {{
            $hasGpu = $false
            & $venvPy -c "import importlib.metadata as m; m.version('onnxruntime-gpu')" *> $null
            if ($LASTEXITCODE -eq 0) {{ $hasGpu = $true }}
            $reqFile = if ($hasGpu) {{ Join-Path $targetDir "requirements-cuda.txt" }} else {{ Join-Path $targetDir "requirements-cpu.txt" }}
            if (Test-Path -LiteralPath $reqFile) {{
                Write-Log "Bagimliliklar guncelleniyor: $reqFile"
                & $venvPy -m pip install --no-cache-dir -r $reqFile *> $null
            }}
        }} catch {{
            Write-Log "Bagimlilik guncelleme uyarisi: $($_.Exception.Message)"
        }}
    }}

    $env:YOLO_CONFIG_DIR = Join-Path $targetDir ".config\\ultralytics"
    $env:TORCH_HOME      = Join-Path $targetDir ".config\\torch"
    Start-Process -FilePath $relaunchPy -ArgumentList ('"' + $mainPy + '"') -WorkingDirectory $targetDir
    Write-Log "Uygulama yeniden baslatildi."
}} catch {{
    Write-Log "HATA: $($_.Exception.Message)"
}} finally {{
    try {{
        if (Test-Path -LiteralPath $tempDir) {{
            Remove-Item -LiteralPath $tempDir -Recurse -Force -ErrorAction SilentlyContinue
        }}
    }} catch {{ }}
}}
"""
    ps_script_path.write_text(ps_content, encoding="utf-8-sig")

    creationflags = int(getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)) | int(
        getattr(subprocess, "CREATE_NO_WINDOW", 0)
    )

    subprocess.Popen(
        [
            "powershell.exe",
            "-NoProfile",
            "-NonInteractive",
            "-ExecutionPolicy",
            "Bypass",
            "-WindowStyle",
            "Hidden",
            "-File",
            str(ps_script_path),
        ],
        cwd=str(target_dir),
        close_fds=True,
        creationflags=creationflags,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    return ps_script_path
