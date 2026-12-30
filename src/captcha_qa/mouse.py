"""Saf Win32 API (ctypes / user32.dll SendInput) insan benzeri fare kontrolcüsü.

Harici kütüphane gerektirmez (human-mouse / pyautogui kaldırıldı).
Çoklu monitör desteği için MOUSEEVENTF_VIRTUALDESK kullanır ve
kübik Bezier eğrisiyle doğal fare yolu üretir.
"""
from __future__ import annotations

import ctypes
import random
import time
from ctypes import wintypes
from dataclasses import dataclass, field

user32 = ctypes.windll.user32

INPUT_MOUSE = 0
MOUSEEVENTF_MOVE = 0x0001
MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004
MOUSEEVENTF_VIRTUALDESK = 0x4000
MOUSEEVENTF_ABSOLUTE = 0x8000

SM_XVIRTUALSCREEN = 76
SM_YVIRTUALSCREEN = 77
SM_CXVIRTUALSCREEN = 78
SM_CYVIRTUALSCREEN = 79


class _POINT(ctypes.Structure):
    _fields_ = [("x", wintypes.LONG), ("y", wintypes.LONG)]


class _MOUSEINPUT(ctypes.Structure):
    _fields_ = [
        ("dx", wintypes.LONG),
        ("dy", wintypes.LONG),
        ("mouseData", wintypes.DWORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.POINTER(ctypes.c_ulong)),
    ]


class _KEYBDINPUT(ctypes.Structure):
    _fields_ = [
        ("wVk", wintypes.WORD),
        ("wScan", wintypes.WORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.POINTER(ctypes.c_ulong)),
    ]


class _HARDWAREINPUT(ctypes.Structure):
    _fields_ = [
        ("uMsg", wintypes.DWORD),
        ("wParamL", wintypes.WORD),
        ("wParamH", wintypes.WORD),
    ]


class _INPUT_UNION(ctypes.Union):
    _fields_ = [("mi", _MOUSEINPUT), ("ki", _KEYBDINPUT), ("hi", _HARDWAREINPUT)]


class _INPUT(ctypes.Structure):
    _anonymous_ = ("u",)
    _fields_ = [("type", wintypes.DWORD), ("u", _INPUT_UNION)]


def _get_cursor_pos() -> tuple[int, int]:
    pt = _POINT()
    user32.GetCursorPos(ctypes.byref(pt))
    return int(pt.x), int(pt.y)


def _screen_to_abs(x: int, y: int) -> tuple[int, int]:
    vx = user32.GetSystemMetrics(SM_XVIRTUALSCREEN)
    vy = user32.GetSystemMetrics(SM_YVIRTUALSCREEN)
    vw = max(1, user32.GetSystemMetrics(SM_CXVIRTUALSCREEN))
    vh = max(1, user32.GetSystemMetrics(SM_CYVIRTUALSCREEN))
    ax = int(round(((x - vx) * 65535.0) / max(1, vw - 1)))
    ay = int(round(((y - vy) * 65535.0) / max(1, vh - 1)))
    return max(0, min(65535, ax)), max(0, min(65535, ay))


def _send_mouse(flags: int, abs_x: int = 0, abs_y: int = 0) -> None:
    inp = _INPUT(
        type=INPUT_MOUSE,
        mi=_MOUSEINPUT(
            dx=abs_x,
            dy=abs_y,
            mouseData=0,
            dwFlags=flags,
            time=0,
            dwExtraInfo=None,
        ),
    )
    user32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(_INPUT))


def _move_abs(x: int, y: int) -> None:
    ax, ay = _screen_to_abs(x, y)
    _send_mouse(MOUSEEVENTF_MOVE | MOUSEEVENTF_ABSOLUTE | MOUSEEVENTF_VIRTUALDESK, ax, ay)


def _cubic_bezier(
    p0: tuple[float, float],
    p1: tuple[float, float],
    p2: tuple[float, float],
    p3: tuple[float, float],
    t: float,
) -> tuple[float, float]:
    u = 1.0 - t
    x = (u**3) * p0[0] + 3 * (u**2) * t * p1[0] + 3 * u * (t**2) * p2[0] + (t**3) * p3[0]
    y = (u**3) * p0[1] + 3 * (u**2) * t * p1[1] + 3 * u * (t**2) * p2[1] + (t**3) * p3[1]
    return x, y


@dataclass
class ClickRecord:
    """Tek bir tıklamanın kaydı."""

    value: int
    target_x: int
    target_y: int
    actual_x: int
    actual_y: int
    offset_px: float
    timestamp: float
    latency_ms: int

    def as_dict(self) -> dict:
        return {
            "value": self.value,
            "target": [self.target_x, self.target_y],
            "actual": [self.actual_x, self.actual_y],
            "offset_px": round(self.offset_px, 2),
            "timestamp": round(self.timestamp, 3),
            "latency_ms": self.latency_ms,
        }


@dataclass
class HumanMouse:
    """Gerçek fareyi Win32 SendInput + kübik Bezier yoluyla hareket ettirip tıklayan kontrolcü."""

    jitter_px: float = 4.0
    min_delay: float = 0.35
    max_delay: float = 0.9
    speed_factor: float = 1.0
    backend: str = field(init=False, default="win32-sendinput-bezier")

    def move_to(self, tx: int, ty: int, duration: float | None = None) -> None:
        sx, sy = _get_cursor_pos()
        dist = ((tx - sx) ** 2 + (ty - sy) ** 2) ** 0.5
        if dist < 2.0:
            _move_abs(tx, ty)
            return

        if duration is None:
            base = min(0.55, max(0.14, dist / 1400.0))
            sf = max(0.25, float(self.speed_factor))
            duration = (base / sf) * random.uniform(0.85, 1.2)

        spread = min(80.0, max(12.0, dist * 0.22))
        dx, dy = tx - sx, ty - sy
        nx, ny = (-dy / dist), (dx / dist)  # yola dik birim vektör
        side1 = random.uniform(-spread, spread)
        side2 = random.uniform(-spread, spread)
        p1 = (sx + dx * random.uniform(0.2, 0.4) + nx * side1,
              sy + dy * random.uniform(0.2, 0.4) + ny * side1)
        p2 = (sx + dx * random.uniform(0.6, 0.8) + nx * side2,
              sy + dy * random.uniform(0.6, 0.8) + ny * side2)

        steps = max(8, int(duration / 0.010))
        step_dt = duration / steps
        for i in range(1, steps + 1):
            t = i / steps
            # smoothstep zamanlama (başta/sonda yavaşlama)
            eased = t * t * (3.0 - 2.0 * t)
            px, py = _cubic_bezier((sx, sy), p1, p2, (tx, ty), eased)
            _move_abs(int(round(px)), int(round(py)))
            time.sleep(step_dt)

    def click(self, value: int, x: int, y: int) -> ClickRecord:
        """(x, y) hedefine insanvari hareketle tıklar, sapmayı kaydeder."""
        dx = random.uniform(-self.jitter_px, self.jitter_px)
        dy = random.uniform(-self.jitter_px, self.jitter_px)
        actual_x = int(round(x + dx))
        actual_y = int(round(y + dy))
        offset = (dx * dx + dy * dy) ** 0.5

        started = time.perf_counter()
        self.move_to(actual_x, actual_y)
        time.sleep(random.uniform(0.05, 0.14))
        _send_mouse(MOUSEEVENTF_LEFTDOWN)
        time.sleep(random.uniform(0.035, 0.08))
        _send_mouse(MOUSEEVENTF_LEFTUP)

        latency_ms = int((time.perf_counter() - started) * 1000)
        return ClickRecord(
            value=value,
            target_x=x,
            target_y=y,
            actual_x=actual_x,
            actual_y=actual_y,
            offset_px=offset,
            timestamp=time.time(),
            latency_ms=latency_ms,
        )

    def drag(self, x1: int, y1: int, x2: int, y2: int) -> ClickRecord:
        """(x1,y1)'den (x2,y2)'ye insanvari sürükleme."""
        sx = int(round(x1 + random.uniform(-2, 2)))
        sy = int(round(y1 + random.uniform(-2, 2)))
        tx = int(round(x2 + random.uniform(-3, 3)))
        ty = int(round(y2 + random.uniform(-3, 3)))
        started = time.perf_counter()

        self.move_to(sx, sy)
        time.sleep(random.uniform(0.08, 0.18))
        _send_mouse(MOUSEEVENTF_LEFTDOWN)
        try:
            time.sleep(random.uniform(0.05, 0.12))
            self.move_to(tx, ty)
            time.sleep(random.uniform(0.08, 0.2))
        finally:
            _send_mouse(MOUSEEVENTF_LEFTUP)

        latency_ms = int((time.perf_counter() - started) * 1000)
        return ClickRecord(
            value=0,
            target_x=int(x2),
            target_y=int(y2),
            actual_x=tx,
            actual_y=ty,
            offset_px=float(((tx - x2) ** 2 + (ty - y2) ** 2) ** 0.5),
            timestamp=time.time(),
            latency_ms=latency_ms,
        )

    def human_pause(self) -> float:
        """İki tıklama arasındaki rastgele insan molası; süreyi döndürür."""
        seconds = random.uniform(self.min_delay, self.max_delay)
        if random.random() < 0.15:
            seconds += random.uniform(0.4, 1.0)
        time.sleep(seconds)
        return seconds
