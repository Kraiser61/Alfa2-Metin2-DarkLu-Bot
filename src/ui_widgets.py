"""Hand-crafted Metin2-inspired dark crimson, obsidian-iron & antique-gold Tkinter widgets.

All beveled/notched panels, 3D push-down buttons, segmented bars, checkboxes, and
recessed input wells are supersampled (2x PIL LANCZOS) and cached by geometry/state
so rendering is crisp on any DPI while keeping runtime overhead near zero.
"""
from __future__ import annotations

import tkinter as tk
from typing import Callable, Optional

from PIL import Image, ImageDraw, ImageTk

# =============================================================================
# Metin2 Forged Obsidian-Iron, Imperial Crimson & Antique Gold Palette
# =============================================================================
BG_APP = "#0E0A0C"           # Deep volcanic obsidian-iron backdrop
BG_CARD = "#171114"          # Forged dark ironstone panel surface
BG_CARD_TOP = "#191216"      # Subtle upper light catch on panels (seamless with body)
BG_CARD_BOT = "#150F12"      # Subtle lower shadow on panels (seamless with body)
BG_INSET = "#100B0E"         # Recessed stone tablet well
BG_PREVIEW = "#080607"       # Deep preview viewport black

BG_CONTROL = "#23191E"       # Dark forged steel control fill
BG_CONTROL_HOV = "#2E2127"   # Warm hover steel
BG_CONTROL_ACT = "#181115"   # Recessed pressed steel

BORDER_DARK = "#070506"      # Outer carved groove shadow
BORDER_IRON = "#35252A"      # Structural forged iron edge
BORDER_SUBTLE = "#2B1E23"    # Quiet hairline divider
BORDER_GOLD_DIM = "#674E2D"  # Tarnished bronze filigree
BORDER_GOLD = "#B38A4C"      # Antique ornate gold rim
BORDER_GOLD_HI = "#E2BE7C"   # Luminous gilded highlight

TEXT_PRIMARY = "#F2E9DF"     # Warm parchment off-white
TEXT_SECONDARY = "#B9A89C"   # Aged stone secondary copy
TEXT_MUTED = "#82726A"       # Quiet bronze-ash micro label
TEXT_GOLD = "#D9B372"        # Header / accent antique gold

# Semantic accents (authentic Metin2 lacquer & status tones)
CRIMSON_TOP = "#9C212C"
CRIMSON_BOT = "#631119"
CRIMSON_HOV_TOP = "#B62936"
CRIMSON_HOV_BOT = "#78151F"
CRIMSON_ACT_TOP = "#540E15"
CRIMSON_ACT_BOT = "#3D090E"

STOP_TOP = "#4B1B20"
STOP_BOT = "#2B0E12"
STOP_HOV_TOP = "#632229"
STOP_HOV_BOT = "#3B1318"
STOP_ACT_TOP = "#2A0C10"
STOP_ACT_BOT = "#1D080A"

ALARM_TOP = "#C42228"
ALARM_BOT = "#821116"
ALARM_HOV_TOP = "#DC2B32"
ALARM_HOV_BOT = "#99161C"
ALARM_ACT_TOP = "#720F14"
ALARM_ACT_BOT = "#520A0D"

AMBER_TOP = "#9A591B"
AMBER_BOT = "#64370E"
AMBER_HOV_TOP = "#B36922"
AMBER_HOV_BOT = "#7A4412"
AMBER_ACT_TOP = "#57300C"
AMBER_ACT_BOT = "#402208"

STEEL_TOP = "#2B2025"
STEEL_BOT = "#1B1418"
STEEL_HOV_TOP = "#382930"
STEEL_HOV_BOT = "#241A1F"
STEEL_ACT_TOP = "#181115"
STEEL_ACT_BOT = "#120C0F"

SUBTLE_TOP = "#22191D"
SUBTLE_BOT = "#171114"
SUBTLE_HOV_TOP = "#2E2228"
SUBTLE_HOV_BOT = "#20171B"
SUBTLE_ACT_TOP = "#140E11"
SUBTLE_ACT_BOT = "#100B0D"

DOT_IDLE = "#7A6B64"
DOT_RUN = "#34D399"
DOT_WATCH = "#E2A84B"
DOT_QA = "#FBBF24"
DOT_ALARM = "#F87171"

PILL_IDLE_BG = "#231A1E"
PILL_IDLE_FG = "#B5A59A"
PILL_RUN_BG = "#143526"
PILL_RUN_FG = "#6EE7B7"
PILL_WATCH_BG = "#3A2611"
PILL_WATCH_FG = "#F3C376"
PILL_QA_BG = "#422C0F"
PILL_QA_FG = "#FCD34D"
PILL_ALARM_BG = "#5C1217"
PILL_ALARM_FG = "#FCA5A5"

SEG_TRACK_BG = "#0D090B"


# =============================================================================
# Low-level PIL Supersampled Drawing Helpers
# =============================================================================

def _hex_to_rgb(color: str) -> tuple[int, int, int]:
    c = color.lstrip("#")
    return int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16)


def _lerp_rgb(c1: tuple[int, int, int], c2: tuple[int, int, int], t: float) -> tuple[int, int, int]:
    t = max(0.0, min(1.0, t))
    return (
        int(round(c1[0] + (c2[0] - c1[0]) * t)),
        int(round(c1[1] + (c2[1] - c1[1]) * t)),
        int(round(c1[2] + (c2[2] - c1[2]) * t)),
    )


def _chamfer_poly(x0: int, y0: int, x1: int, y1: int, cut: int) -> list[tuple[int, int]]:
    c = max(0, min(cut, (x1 - x0) // 3, (y1 - y0) // 3))
    return [
        (x0 + c, y0),
        (x1 - c, y0),
        (x1, y0 + c),
        (x1, y1 - c),
        (x1 - c, y1),
        (x0 + c, y1),
        (x0, y1 - c),
        (x0, y0 + c),
    ]


def _notched_poly(x0: int, y0: int, x1: int, y1: int, cut: int, step: int) -> list[tuple[int, int]]:
    """Double-stepped architectural notch corners (distinctive forged-frame silhouette)."""
    c = max(2, min(cut, (x1 - x0) // 4, (y1 - y0) // 4))
    s = max(1, min(step, c // 2))
    return [
        (x0 + c, y0),
        (x1 - c, y0),
        (x1 - c + s, y0 + s),
        (x1 - s, y0 + s),
        (x1 - s, y0 + c - s),
        (x1, y0 + c),
        (x1, y1 - c),
        (x1 - s, y1 - c + s),
        (x1 - s, y1 - s),
        (x1 - c + s, y1 - s),
        (x1 - c, y1),
        (x0 + c, y1),
        (x0 + c - s, y1 - s),
        (x0 + s, y1 - s),
        (x0 + s, y1 - c + s),
        (x0, y1 - c),
        (x0, y0 + c),
        (x0 + s, y0 + c - s),
        (x0 + s, y0 + s),
        (x0 + c - s, y0 + s),
    ]


def _vertical_gradient(
    w: int,
    h: int,
    top_hex: str,
    bot_hex: str,
    sheen_alpha: int = 0,
) -> Image.Image:
    c1 = _hex_to_rgb(top_hex)
    c2 = _hex_to_rgb(bot_hex)
    h = max(1, h)
    strip = Image.new("RGB", (1, h))
    px = strip.load()
    denom = max(1, h - 1)
    sheen_h = max(2, int(h * 0.42)) if sheen_alpha > 0 else 0
    for y in range(h):
        r, g, b = _lerp_rgb(c1, c2, y / denom)
        if sheen_alpha > 0 and y < sheen_h:
            a = int(sheen_alpha * (1.0 - y / max(1, sheen_h))) / 255.0
            inv = 1.0 - a
            r = int(round(r * inv + 255.0 * a))
            g = int(round(g * inv + 240.0 * a))
            b = int(round(b * inv + 220.0 * a))
        px[0, y] = (r, g, b)
    return strip.resize((max(1, w), h), Image.Resampling.NEAREST)


def _draw_chamfer_gradient(
    base: Image.Image,
    poly: list[tuple[int, int]],
    top_hex: str,
    bot_hex: str,
    sheen_alpha: int = 0,
) -> None:
    w, h = base.size
    mask = Image.new("L", (w, h), 0)
    ImageDraw.Draw(mask).polygon(poly, fill=255)
    grad = _vertical_gradient(w, h, top_hex, bot_hex, sheen_alpha=sheen_alpha)
    base.paste(grad, (0, 0), mask)


def _draw_poly_outline(draw: ImageDraw.ImageDraw, poly: list[tuple[int, int]], color: tuple, width: int = 2) -> None:
    pts = poly + [poly[0]]
    draw.line(pts, fill=color, width=width, joint="curve")


# =============================================================================
# 1. NotchedPanel — Ornate Chamfered / Stepped-Notch Forged Iron Panel
# =============================================================================

class NotchedPanel(tk.Frame):
    """Architectural Metin2-style panel with stepped/notched corners and antique-bronze clasps."""

    def __init__(
        self,
        parent: tk.Misc,
        *,
        parent_bg: str = BG_APP,
        fill_top: str = BG_CARD_TOP,
        fill_bot: str = BG_CARD_BOT,
        body_bg: str = BG_CARD,
        border_outer: str = BORDER_IRON,
        border_inner: str = BORDER_GOLD_DIM,
        accent_gold: str = BORDER_GOLD,
        notch_cut: int = 10,
        pad_x: int = 12,
        pad_y: int = 10,
        ornate_corners: bool = True,
        recessed: bool = False,
    ) -> None:
        super().__init__(parent, bg=parent_bg, bd=0, highlightthickness=0)
        self._parent_bg = parent_bg
        self._fill_top = fill_top
        self._fill_bot = fill_bot
        self._body_bg = body_bg
        self._border_outer = border_outer
        self._border_inner = border_inner
        self._accent_gold = accent_gold
        self._notch_cut = notch_cut
        self._pad_x = pad_x
        self._pad_y = pad_y
        self._ornate_corners = ornate_corners
        self._recessed = recessed

        self._bg_canvas = tk.Canvas(self, bg=parent_bg, bd=0, highlightthickness=0)
        self._bg_canvas.place(relx=0.0, rely=0.0, relwidth=1.0, relheight=1.0)
        self._bg_photo: Optional[ImageTk.PhotoImage] = None
        self._bg_img_id: Optional[int] = None
        self._last_size: tuple[int, int] = (0, 0)
        self._fast_size: tuple[int, int] = (0, 0)
        self._resize_after: Optional[str] = None
        self._has_rendered_hq: bool = False

        self.body = tk.Frame(self, bg=body_bg, bd=0, highlightthickness=0)
        self.body.pack(fill=tk.BOTH, expand=True, padx=pad_x, pady=pad_y)
        self.body.lift()

        self.bind("<Configure>", self._on_configure)

    def set_theme(
        self,
        *,
        border_outer: Optional[str] = None,
        border_inner: Optional[str] = None,
        accent_gold: Optional[str] = None,
        fill_top: Optional[str] = None,
        fill_bot: Optional[str] = None,
        body_bg: Optional[str] = None,
    ) -> None:
        changed = False
        for attr, val in (
            ("_border_outer", border_outer),
            ("_border_inner", border_inner),
            ("_accent_gold", accent_gold),
            ("_fill_top", fill_top),
            ("_fill_bot", fill_bot),
            ("_body_bg", body_bg),
        ):
            if val is not None and getattr(self, attr) != val:
                setattr(self, attr, val)
                changed = True
        if changed:
            if body_bg is not None:
                self.body.configure(bg=body_bg)
            self._last_size = (0, 0)
            self._render_bg()

    def _draw_fast_vector(self, w: int, h: int) -> None:
        """Ultra-fast (<0.3ms) native Canvas vector frame used during active window drag."""
        if (w, h) == self._fast_size:
            return
        self._fast_size = (w, h)
        c = self._bg_canvas
        if self._bg_img_id is not None:
            c.itemconfigure(self._bg_img_id, state="hidden")
        c.delete("fast_vec")

        cut = self._notch_cut
        step = max(2, int(self._notch_cut * 0.42))
        outer_poly = _notched_poly(1, 1, w - 2, h - 2, cut, step)
        flat_outer = [coord for pt in outer_poly for coord in pt]
        c.create_polygon(
            flat_outer,
            fill=self._fill_top if self._recessed else self._body_bg,
            outline=self._border_outer,
            width=1,
            tags="fast_vec",
        )

        in_cut = max(2, cut - 2)
        in_poly = _chamfer_poly(3, 3, w - 4, h - 4, in_cut)
        flat_in = [coord for pt in in_poly for coord in pt]
        c.create_polygon(
            flat_in,
            fill="",
            outline="#100A0C" if self._recessed else self._border_inner,
            width=1,
            tags="fast_vec",
        )

        if self._ornate_corners and w >= 80 and h >= 50:
            arm = min(11, max(6, cut // 2 + 2))
            gold = self._accent_gold
            c.create_line(cut + 1, 3, cut + arm, 3, fill=gold, width=1, tags="fast_vec")
            c.create_line(3, cut + 1, 3, cut + arm, fill=gold, width=1, tags="fast_vec")
            c.create_line(w - 1 - cut - arm, 3, w - 1 - cut - 1, 3, fill=gold, width=1, tags="fast_vec")
            c.create_line(w - 4, cut + 1, w - 4, cut + arm, fill=gold, width=1, tags="fast_vec")
            c.create_line(cut + 1, h - 4, cut + arm, h - 4, fill=gold, width=1, tags="fast_vec")
            c.create_line(3, h - 1 - cut - arm, 3, h - 1 - cut - 1, fill=gold, width=1, tags="fast_vec")
            c.create_line(w - 1 - cut - arm, h - 4, w - 1 - cut - 1, h - 4, fill=gold, width=1, tags="fast_vec")
            c.create_line(w - 4, h - 1 - cut - arm, w - 4, h - 1 - cut - 1, fill=gold, width=1, tags="fast_vec")
            rv = max(2, step + 1)
            for rx, ry in ((rv, rv), (w - 1 - rv, rv), (rv, h - 1 - rv), (w - 1 - rv, h - 1 - rv)):
                c.create_oval(rx - 1, ry - 1, rx + 1, ry + 1, fill=gold, outline="", tags="fast_vec")

    def _on_configure(self, event=None) -> None:
        w = self.winfo_width()
        h = self.winfo_height()
        if w < 12 or h < 12 or (w, h) == self._last_size:
            return
        self._draw_fast_vector(w, h)
        if self._resize_after is not None:
            try:
                self.after_cancel(self._resize_after)
            except Exception:
                pass
        # Fast initial HQ settle on first mount; debounced settle during active resize drag
        delay_ms = 140 if self._has_rendered_hq else 20
        self._resize_after = self.after(delay_ms, self._render_bg)

    def _render_bg(self) -> None:
        self._resize_after = None
        w = self.winfo_width()
        h = self.winfo_height()
        if w < 12 or h < 12 or (w, h) == self._last_size:
            return
        self._last_size = (w, h)
        self._fast_size = (0, 0)
        self._has_rendered_hq = True

        S = 2  # 2x supersampling for crisp anti-aliased bevels
        W, H = w * S, h * S
        cut = self._notch_cut * S
        step = max(3, int(self._notch_cut * 0.42) * S)

        img = Image.new("RGBA", (W, H), _hex_to_rgb(self._parent_bg) + (255,))
        d = ImageDraw.Draw(img)

        outer_poly = _notched_poly(2, 2, W - 3, H - 3, cut, step)
        if not self._recessed:
            # Subtle bottom cast shadow
            shad_poly = [(x, min(H - 1, y + 2)) for x, y in outer_poly]
            d.polygon(shad_poly, fill=(4, 2, 3, 210))

        _draw_chamfer_gradient(
            img,
            outer_poly,
            self._fill_top,
            self._fill_bot,
            sheen_alpha=0 if self._recessed else 10,
        )

        # Outer forged bevel & inner filigree line
        outer_rgb = _hex_to_rgb(self._border_outer)
        inner_rgb = _hex_to_rgb(self._border_inner)
        gold_rgb = _hex_to_rgb(self._accent_gold)

        _draw_poly_outline(d, outer_poly, outer_rgb + (255,), width=2)

        in_poly = _chamfer_poly(6, 6, W - 7, H - 7, max(4, cut - 4))
        if self._recessed:
            # Recessed inner top/left shadow & bottom catchlight
            _draw_poly_outline(d, in_poly, (6, 4, 5, 220), width=2)
            d.line([(6 + max(4, cut - 4), H - 7), (W - 7 - max(4, cut - 4), H - 7)], fill=inner_rgb + (130,), width=2)
        else:
            _draw_poly_outline(d, in_poly, inner_rgb + (155,), width=2)
            # Subtle top inner metallic catchlight
            c_in = max(4, cut - 4)
            d.line([(6 + c_in + 6, 8), (W - 7 - c_in - 6, 8)], fill=(255, 228, 190, 32), width=2)

        # Decorative antique-gold corner clasps & micro-rivets
        if self._ornate_corners and w >= 80 and h >= 50:
            arm = min(22, max(12, cut + 4))
            # Top-left, Top-right, Bottom-left, Bottom-right gold L-brackets inside notch
            d.line([(cut + 2, 6), (cut + arm, 6)], fill=gold_rgb + (210,), width=2)
            d.line([(6, cut + 2), (6, cut + arm)], fill=gold_rgb + (210,), width=2)

            d.line([(W - 1 - cut - arm, 6), (W - 1 - cut - 2, 6)], fill=gold_rgb + (210,), width=2)
            d.line([(W - 7, cut + 2), (W - 7, cut + arm)], fill=gold_rgb + (210,), width=2)

            d.line([(cut + 2, H - 7), (cut + arm, H - 7)], fill=gold_rgb + (170,), width=2)
            d.line([(6, H - 1 - cut - arm), (6, H - 1 - cut - 2)], fill=gold_rgb + (170,), width=2)

            d.line([(W - 1 - cut - arm, H - 7), (W - 1 - cut - 2, H - 7)], fill=gold_rgb + (170,), width=2)
            d.line([(W - 7, H - 1 - cut - arm), (W - 7, H - 1 - cut - 2)], fill=gold_rgb + (170,), width=2)

            # Tiny hammered gold corner rivets inside each stepped notch
            rv = max(4, step + 2)
            for rx, ry in ((rv, rv), (W - 1 - rv, rv), (rv, H - 1 - rv), (W - 1 - rv, H - 1 - rv)):
                d.ellipse([rx - 2, ry - 2, rx + 2, ry + 2], fill=gold_rgb + (225,))

        # Exact 2x->1x supersampling box average: crisp thin borders without Lanczos ringing, ~3x faster
        final = img.resize((w, h), Image.Resampling.BOX)
        self._bg_photo = ImageTk.PhotoImage(final)
        self._bg_canvas.delete("fast_vec")
        if self._bg_img_id is None:
            self._bg_img_id = self._bg_canvas.create_image(0, 0, anchor="nw", image=self._bg_photo)
        else:
            self._bg_canvas.itemconfigure(self._bg_img_id, image=self._bg_photo, state="normal")


# =============================================================================
# 2. CraftButton — Tactile 3D Beveled Chamfered Push-Down Button
# =============================================================================

_BUTTON_STYLES: dict[str, dict[str, tuple[str, ...]]] = {
    # state -> (top_fill, bot_fill, border_outer, border_inner, text_fg, accent_rivet)
    "crimson": {
        "idle": (CRIMSON_TOP, CRIMSON_BOT, "#C59A53", "#E8C684", "#FDF6EA", "#E6C17A"),
        "hover": (CRIMSON_HOV_TOP, CRIMSON_HOV_BOT, "#E3BC74", "#F7DFAB", "#FFFFFF", "#F8E0A8"),
        "pressed": (CRIMSON_ACT_TOP, CRIMSON_ACT_BOT, "#8E6B35", "#32070B", "#E6D5C3", "#9F7B43"),
        "disabled": ("#2C1B1E", "#1F1316", "#4A3A3D", "#2E2225", "#7B6C67", "#4A3A3D"),
    },
    "stop": {
        "idle": (STOP_TOP, STOP_BOT, "#C95252", "#E67C73", "#FDECEB", "#E06B6B"),
        "hover": (STOP_HOV_TOP, STOP_HOV_BOT, "#E66767", "#F59C95", "#FFFFFF", "#F28585"),
        "pressed": (STOP_ACT_TOP, STOP_ACT_BOT, "#8A3636", "#1F0709", "#DEC3C1", "#8A3636"),
        "disabled": ("#281B1D", "#1C1315", "#4A3A3D", "#2A1F21", "#7B6C67", "#4A3A3D"),
    },
    "alarm": {
        "idle": (ALARM_TOP, ALARM_BOT, "#F2B866", "#FFD99C", "#FFFFFF", "#FFD99C"),
        "hover": (ALARM_HOV_TOP, ALARM_HOV_BOT, "#FFD08A", "#FFE8BD", "#FFFFFF", "#FFE8BD"),
        "pressed": (ALARM_ACT_TOP, ALARM_ACT_BOT, "#A6773B", "#3B070A", "#F2DDD8", "#A6773B"),
        "disabled": ("#331C1E", "#241315", "#5C423B", "#2D1D1E", "#8A7670", "#5C423B"),
    },
    "amber": {
        "idle": (AMBER_TOP, AMBER_BOT, "#CE9F54", "#ECC784", "#FFF8EC", "#E8C077"),
        "hover": (AMBER_HOV_TOP, AMBER_HOV_BOT, "#E6BA6E", "#F7DBA4", "#FFFFFF", "#F5D699"),
        "pressed": (AMBER_ACT_TOP, AMBER_ACT_BOT, "#8F6A31", "#2B1605", "#E5D2B5", "#8F6A31"),
        "disabled": ("#2B2118", "#1E1711", "#4A3F32", "#2A221B", "#7B6F63", "#4A3F32"),
    },
    "steel": {
        "idle": (STEEL_TOP, STEEL_BOT, "#705635", "#9B7847", "#EFE5D9", "#A8844F"),
        "hover": (STEEL_HOV_TOP, STEEL_HOV_BOT, "#B0894D", "#D6AF6E", "#FFFFFF", "#D4AC69"),
        "pressed": (STEEL_ACT_TOP, STEEL_ACT_BOT, "#584228", "#0E090B", "#CFC1B4", "#6E5332"),
        "disabled": ("#1D1619", "#151013", "#382C30", "#221A1D", "#6B5E58", "#382C30"),
    },
    "subtle": {
        "idle": (SUBTLE_TOP, SUBTLE_BOT, "#4B383B", "#6F5436", "#DFD2C6", "#87673F"),
        "hover": (SUBTLE_HOV_TOP, SUBTLE_HOV_BOT, "#9A7744", "#C2995A", "#FAF2E8", "#C2995A"),
        "pressed": (SUBTLE_ACT_TOP, SUBTLE_ACT_BOT, "#4E3A23", "#0C080A", "#BFB0A4", "#5A4428"),
        "disabled": ("#1A1417", "#140F12", "#312629", "#1E171A", "#685C56", "#312629"),
    },
}


class CraftButton(tk.Canvas):
    """3D chamfered button with metallic lacquer gradient, antique rivets, and tactile push-down sink."""

    def __init__(
        self,
        parent: tk.Misc,
        text: str = "",
        command: Optional[Callable[[], None]] = None,
        *,
        style: str = "steel",
        height: int = 34,
        width: Optional[int] = None,
        font: tuple = ("Segoe UI", 9, "bold"),
        cut: int = 7,
        parent_bg: str = BG_CARD,
        rivets: bool = True,
        state: str = tk.NORMAL,
    ) -> None:
        init_w = width if width is not None else 120
        super().__init__(
            parent,
            width=init_w,
            height=height,
            bg=parent_bg,
            bd=0,
            highlightthickness=0,
            cursor="hand2" if state != tk.DISABLED else "arrow",
        )
        self._text = text
        self._command = command
        self._style = style if style in _BUTTON_STYLES else "steel"
        self._height_px = height
        self._font = font
        self._cut = cut
        self._parent_bg = parent_bg
        self._rivets = rivets
        self._state = state
        self._hovered = False
        self._pressed = False

        self._cache: dict[tuple, ImageTk.PhotoImage] = {}
        self._img_id: Optional[int] = None
        self._shadow_txt_id: Optional[int] = None
        self._txt_id: Optional[int] = None
        self._cur_w = init_w
        self._cur_h = height
        self._resize_after: Optional[str] = None
        self._has_rendered_hq: bool = False

        self.bind("<Configure>", self._on_configure)
        self.bind("<Enter>", self._on_enter)
        self.bind("<Leave>", self._on_leave)
        self.bind("<ButtonPress-1>", self._on_press)
        self.bind("<ButtonRelease-1>", self._on_release)
        self.bind("<B1-Motion>", self._on_drag)

        self._redraw()

    def _visual_state(self) -> str:
        if self._state == tk.DISABLED:
            return "disabled"
        if self._pressed:
            return "pressed"
        if self._hovered:
            return "hover"
        return "idle"

    def set_style(self, style: str, text: Optional[str] = None, state: Optional[str] = None) -> None:
        changed = False
        if style in _BUTTON_STYLES and style != self._style:
            self._style = style
            changed = True
        if text is not None and text != self._text:
            self._text = text
            changed = True
        if state is not None and state != self._state:
            self._state = state
            self.configure(cursor="hand2" if state != tk.DISABLED else "arrow")
            if state == tk.DISABLED:
                self._pressed = False
                self._hovered = False
            changed = True
        if changed:
            self._redraw()

    def configure(self, cnf=None, **kw):  # type: ignore[override]
        # Intercept common tk.Button-like options cleanly
        text = kw.pop("text", None)
        style = kw.pop("style", None)
        state = kw.pop("state", None)
        command = kw.pop("command", None)
        if command is not None:
            self._command = command
        if kw or cnf:
            super().configure(cnf, **kw)
        if text is not None or style is not None or state is not None:
            self.set_style(style or self._style, text=text, state=state)

    config = configure

    def _draw_fast_vector(self, w: int, h: int) -> None:
        """Ultra-fast (<0.15ms) vector button preview while window/container is actively resizing."""
        vstate = self._visual_state()
        top_f, _bot_f, b_out, _b_in, fg, _rv = _BUTTON_STYLES[self._style][vstate]
        if self._img_id is not None:
            self.itemconfigure(self._img_id, state="hidden")
        self.delete("fast_vec")
        cut = min(self._cut, max(2, (h - 6) // 3))
        y_shift = 2 if vstate == "pressed" else 0
        bot_lip = 0 if vstate == "pressed" else 2
        cap_poly = _chamfer_poly(1, 1 + y_shift, w - 2, max(6, h - 1 - bot_lip), cut)
        flat = [c for pt in cap_poly for c in pt]
        self.create_polygon(flat, fill=top_f, outline=b_out, width=1, tags="fast_vec")
        ty = (h // 2 - 1) + (2 if vstate == "pressed" else 0)
        tx = w // 2
        if self._shadow_txt_id is not None and self._txt_id is not None:
            self.coords(self._shadow_txt_id, tx, ty + 1)
            self.coords(self._txt_id, tx, ty)
            self.itemconfigure(self._txt_id, fill=fg)
            self.tag_raise(self._shadow_txt_id)
            self.tag_raise(self._txt_id)

    def _on_configure(self, event) -> None:
        w, h = int(event.width), int(event.height)
        if w < 16 or h < 16:
            return
        if (w, h) != (self._cur_w, self._cur_h):
            self._cur_w, self._cur_h = w, h
            # Clear stale geometry cache to keep memory bounded
            if len(self._cache) > 16:
                self._cache.clear()
            key = (max(24, w), max(20, h), self._style, self._visual_state())
            if key in self._cache:
                self._redraw()
                return
            self._draw_fast_vector(max(24, w), max(20, h))
            if self._resize_after is not None:
                try:
                    self.after_cancel(self._resize_after)
                except Exception:
                    pass
            delay_ms = 65 if self._has_rendered_hq else 15
            self._resize_after = self.after(delay_ms, self._redraw)

    def _on_enter(self, _e=None) -> None:
        if self._state == tk.DISABLED:
            return
        self._hovered = True
        self._redraw()

    def _on_leave(self, _e=None) -> None:
        self._hovered = False
        if not self._pressed:
            self._redraw()

    def _on_press(self, _e=None) -> None:
        if self._state == tk.DISABLED:
            return
        self._pressed = True
        self._redraw()

    def _on_drag(self, event) -> None:
        if self._state == tk.DISABLED:
            return
        inside = 0 <= event.x <= self._cur_w and 0 <= event.y <= self._cur_h
        if inside != self._pressed:
            self._pressed = inside
            self._redraw()

    def _on_release(self, event) -> None:
        if self._state == tk.DISABLED:
            self._pressed = False
            return
        was_pressed = self._pressed
        inside = 0 <= event.x <= self._cur_w and 0 <= event.y <= self._cur_h
        self._pressed = False
        self._hovered = inside
        self._redraw()
        if was_pressed and inside and self._command is not None:
            self._command()

    def _get_cap_image(self, w: int, h: int, style: str, vstate: str) -> ImageTk.PhotoImage:
        key = (w, h, style, vstate)
        cached = self._cache.get(key)
        if cached is not None:
            return cached

        S = 2
        W, H = w * S, h * S
        cut = min(self._cut, max(3, (h - 6) // 3)) * S
        top_f, bot_f, b_out, b_in, _fg, rivet_hex = _BUTTON_STYLES[style][vstate]
        pressed = vstate == "pressed"
        hovered = vstate == "hover"

        img = Image.new("RGBA", (W, H), _hex_to_rgb(self._parent_bg) + (255,))
        d = ImageDraw.Draw(img)

        # Physical push-down geometry:
        # Idle/Hover sits elevated with a 2px bottom drop-lip; Pressed sinks +2px into the socket!
        y_shift = 4 if pressed else 0
        bot_lip = 0 if pressed else 4

        # Recessed socket groove behind the button
        sock_poly = _chamfer_poly(1, 2, W - 2, H - 1, cut)
        d.polygon(sock_poly, fill=(5, 3, 4, 240))

        # Button cap polygon
        cap_y0 = 1 + y_shift
        cap_y1 = H - 2 - bot_lip
        if cap_y1 <= cap_y0 + 6:
            cap_y1 = H - 2
        cap_poly = _chamfer_poly(2, cap_y0, W - 3, cap_y1, cut)

        # Bottom 3D thickness edge when raised
        if not pressed:
            lip_poly = _chamfer_poly(2, cap_y0 + 4, W - 3, H - 2, cut)
            d.polygon(lip_poly, fill=(10, 6, 7, 255))

        sheen = 0 if pressed else (28 if hovered else 18)
        _draw_chamfer_gradient(img, cap_poly, top_f, bot_f, sheen_alpha=sheen)

        out_rgb = _hex_to_rgb(b_out)
        in_rgb = _hex_to_rgb(b_in)
        rv_rgb = _hex_to_rgb(rivet_hex)

        if pressed:
            # Inverted bevel: dark top inner cavity shadow + faint bottom catchlight
            inner_poly = _chamfer_poly(5, cap_y0 + 3, W - 6, cap_y1 - 3, max(2, cut - 3))
            _draw_poly_outline(d, inner_poly, (6, 3, 4, 225), width=3)
            d.line([(5 + cut, cap_y0 + 4), (W - 6 - cut, cap_y0 + 4)], fill=(0, 0, 0, 175), width=3)
            d.line([(6 + cut, cap_y1 - 3), (W - 7 - cut, cap_y1 - 3)], fill=out_rgb + (90,), width=2)
            _draw_poly_outline(d, cap_poly, out_rgb + (210,), width=2)
        else:
            # Raised 3D bevel: glowing top specular rim + darker lower bevel
            _draw_poly_outline(d, cap_poly, out_rgb + (255,), width=2)
            inner_poly = _chamfer_poly(5, cap_y0 + 3, W - 6, cap_y1 - 3, max(2, cut - 3))
            _draw_poly_outline(d, inner_poly, in_rgb + (125 if hovered else 75,), width=2)
            # Crisp top specular edge
            d.line(
                [(3 + cut, cap_y0 + 3), (W - 4 - cut, cap_y0 + 3)],
                fill=(255, 240, 210, 105 if hovered else 65),
                width=2,
            )
            # Dark underside edge inside cap
            d.line(
                [(3 + cut, cap_y1 - 2), (W - 4 - cut, cap_y1 - 2)],
                fill=(0, 0, 0, 140),
                width=2,
            )

        # Subtle side rivets on wider buttons
        if self._rivets and w >= 92 and h >= 28:
            cy = (cap_y0 + cap_y1) // 2
            rx_l = 12
            rx_r = W - 13
            rv_a = 140 if pressed else (240 if hovered else 185)
            for rx in (rx_l, rx_r):
                d.ellipse([rx - 2, cy - 2, rx + 2, cy + 2], fill=rv_rgb + (rv_a,))

        photo = ImageTk.PhotoImage(img.resize((w, h), Image.Resampling.LANCZOS))
        self._cache[key] = photo
        return photo

    def _redraw(self) -> None:
        if self._resize_after is not None:
            try:
                self.after_cancel(self._resize_after)
            except Exception:
                pass
            self._resize_after = None
        w = max(24, self._cur_w)
        h = max(20, self._cur_h)
        vstate = self._visual_state()
        photo = self._get_cap_image(w, h, self._style, vstate)
        self._has_rendered_hq = True
        fg = _BUTTON_STYLES[self._style][vstate][4]

        self.delete("fast_vec")
        if self._img_id is None:
            self._img_id = self.create_image(0, 0, anchor="nw", image=photo)
        else:
            self.itemconfigure(self._img_id, image=photo, state="normal")

        # Text sinks +2px when physically pressed!
        ty = (h // 2 - 1) + (2 if vstate == "pressed" else 0)
        tx = w // 2
        if self._shadow_txt_id is None:
            self._shadow_txt_id = self.create_text(
                tx, ty + 1, text=self._text, fill="#090506", font=self._font, anchor="center"
            )
            self._txt_id = self.create_text(
                tx, ty, text=self._text, fill=fg, font=self._font, anchor="center"
            )
        else:
            self.coords(self._shadow_txt_id, tx, ty + 1)
            self.itemconfigure(self._shadow_txt_id, text=self._text)
            self.coords(self._txt_id, tx, ty)
            self.itemconfigure(self._txt_id, text=self._text, fill=fg)


# =============================================================================
# 3. CraftSegmentBar — Recessed Iron Track with Tactile Chamfered Segments
# =============================================================================

class CraftSegmentBar(tk.Canvas):
    """Recessed iron segmented bar with raised crimson-gold active tab and press-sink effect."""

    def __init__(
        self,
        parent: tk.Misc,
        items: list[tuple[object, str]],
        on_select: Callable[[object], None],
        *,
        selected: object = None,
        height: int = 26,
        width: int = 188,
        font: tuple = ("Segoe UI", 8, "bold"),
        parent_bg: str = BG_INSET,
    ) -> None:
        super().__init__(
            parent,
            width=width,
            height=height,
            bg=parent_bg,
            bd=0,
            highlightthickness=0,
            cursor="hand2",
        )
        self._items = list(items)
        self._on_select = on_select
        self._selected = selected if selected is not None else (items[0][0] if items else None)
        self._font = font
        self._parent_bg = parent_bg
        self._hovered_idx: int = -1
        self._pressed_idx: int = -1
        self._cur_w = width
        self._cur_h = height
        self._photo: Optional[ImageTk.PhotoImage] = None
        self._img_id: Optional[int] = None
        self._txt_ids: list[int] = []
        self._rects: list[tuple[int, int]] = []
        self._resize_after: Optional[str] = None
        self._has_rendered_hq: bool = False

        self.bind("<Configure>", self._on_configure)
        self.bind("<Motion>", self._on_motion)
        self.bind("<Leave>", self._on_leave)
        self.bind("<ButtonPress-1>", self._on_press)
        self.bind("<ButtonRelease-1>", self._on_release)
        self._redraw()

    def set_selected(self, key: object) -> None:
        if key != self._selected:
            self._selected = key
            self._redraw()

    def _hit_index(self, x: int) -> int:
        for i, (x0, x1) in enumerate(self._rects):
            if x0 <= x <= x1:
                return i
        return -1

    def _on_configure(self, event) -> None:
        w, h = int(event.width), int(event.height)
        if w >= 40 and h >= 18 and (w, h) != (self._cur_w, self._cur_h):
            self._cur_w, self._cur_h = w, h
            if self._resize_after is not None:
                try:
                    self.after_cancel(self._resize_after)
                except Exception:
                    pass
            delay_ms = 65 if self._has_rendered_hq else 15
            self._resize_after = self.after(delay_ms, self._redraw)

    def _on_motion(self, event) -> None:
        idx = self._hit_index(event.x)
        if idx != self._hovered_idx:
            self._hovered_idx = idx
            self._redraw()

    def _on_leave(self, _e=None) -> None:
        if self._hovered_idx != -1 or self._pressed_idx != -1:
            self._hovered_idx = -1
            self._pressed_idx = -1
            self._redraw()

    def _on_press(self, event) -> None:
        idx = self._hit_index(event.x)
        if idx != self._pressed_idx:
            self._pressed_idx = idx
            self._redraw()

    def _on_release(self, event) -> None:
        idx = self._hit_index(event.x)
        was = self._pressed_idx
        self._pressed_idx = -1
        self._hovered_idx = idx
        if idx >= 0 and idx == was:
            key = self._items[idx][0]
            self._selected = key
            self._redraw()
            self._on_select(key)
        else:
            self._redraw()

    def _redraw(self) -> None:
        if self._resize_after is not None:
            try:
                self.after_cancel(self._resize_after)
            except Exception:
                pass
            self._resize_after = None
        self._has_rendered_hq = True
        w, h = max(48, self._cur_w), max(20, self._cur_h)
        n = max(1, len(self._items))
        S = 2
        W, H = w * S, h * S
        img = Image.new("RGBA", (W, H), _hex_to_rgb(self._parent_bg) + (255,))
        d = ImageDraw.Draw(img)

        # Recessed outer track
        track_poly = _chamfer_poly(1, 1, W - 2, H - 2, 10)
        d.polygon(track_poly, fill=_hex_to_rgb(SEG_TRACK_BG) + (255,))
        _draw_poly_outline(d, track_poly, _hex_to_rgb("#3C2B2F") + (255,), width=2)

        # Compute proportional segment widths based on text length (fits 'Genel | Sohan | Kızıl Orman' cleanly)
        weights = [max(4.0, len(lbl) + 2.2) for _k, lbl in self._items]
        total_wt = sum(weights)
        pad_x = 3
        inner_w = w - pad_x * 2 - (n - 1) * 2
        rects: list[tuple[int, int]] = []
        cx = pad_x
        for i, wt in enumerate(weights):
            seg_w = int(round(inner_w * (wt / total_wt))) if i < n - 1 else (w - pad_x - cx)
            rects.append((cx, cx + max(16, seg_w)))
            cx += seg_w + 2
        self._rects = rects

        for i, (key, _lbl) in enumerate(self._items):
            x0, x1 = rects[i]
            is_sel = key == self._selected
            is_hov = i == self._hovered_idx
            is_prs = i == self._pressed_idx
            sx0, sx1 = x0 * S, x1 * S
            sy0 = (3 + (1 if is_prs else 0)) * S
            sy1 = (h - 3) * S
            poly = _chamfer_poly(sx0, sy0, sx1, sy1, 8)
            if is_sel:
                if is_prs:
                    _draw_chamfer_gradient(img, poly, CRIMSON_ACT_TOP, CRIMSON_ACT_BOT, sheen_alpha=0)
                    _draw_poly_outline(d, poly, _hex_to_rgb("#9A7742") + (220,), width=2)
                elif is_hov:
                    _draw_chamfer_gradient(img, poly, CRIMSON_HOV_TOP, CRIMSON_HOV_BOT, sheen_alpha=24)
                    _draw_poly_outline(d, poly, _hex_to_rgb("#E0B870") + (255,), width=2)
                else:
                    _draw_chamfer_gradient(img, poly, CRIMSON_TOP, CRIMSON_BOT, sheen_alpha=16)
                    _draw_poly_outline(d, poly, _hex_to_rgb("#C49A54") + (245,), width=2)
            elif is_prs:
                d.polygon(poly, fill=_hex_to_rgb("#191215") + (255,))
                _draw_poly_outline(d, poly, _hex_to_rgb("#5A4336") + (180,), width=2)
            elif is_hov:
                d.polygon(poly, fill=_hex_to_rgb("#261C21") + (255,))
                _draw_poly_outline(d, poly, _hex_to_rgb("#785B39") + (190,), width=2)

        self._photo = ImageTk.PhotoImage(img.resize((w, h), Image.Resampling.LANCZOS))
        if self._img_id is None:
            self._img_id = self.create_image(0, 0, anchor="nw", image=self._photo)
        else:
            self.itemconfigure(self._img_id, image=self._photo)

        for tid in self._txt_ids:
            self.delete(tid)
        self._txt_ids.clear()

        for i, (key, lbl) in enumerate(self._items):
            x0, x1 = rects[i]
            is_sel = key == self._selected
            is_hov = i == self._hovered_idx
            is_prs = i == self._pressed_idx
            fg = "#FFF8ED" if is_sel else (TEXT_PRIMARY if is_hov else TEXT_MUTED)
            ty = (h // 2) + (1 if is_prs else 0)
            tid = self.create_text((x0 + x1) // 2, ty, text=lbl, fill=fg, font=self._font, anchor="center")
            self._txt_ids.append(tid)


# =============================================================================
# 4. CraftCheckbox — Ornate Metin2 Crimson/Gold Check Toggle
# =============================================================================

class CraftCheckbox(tk.Frame):
    """Custom beveled Metin2 checkbox with crimson-gold checkmark, hover glow & press sink."""

    def __init__(
        self,
        parent: tk.Misc,
        text: str,
        checked: bool = True,
        command: Optional[Callable[[bool], None]] = None,
        *,
        font: tuple = ("Segoe UI", 8, "bold"),
        parent_bg: str = BG_CARD,
    ) -> None:
        super().__init__(parent, bg=parent_bg, bd=0, highlightthickness=0, cursor="hand2")
        self._checked = bool(checked)
        self._command = command
        self._parent_bg = parent_bg
        self._hovered = False
        self._pressed = False
        self._cache: dict[tuple[bool, bool, bool], ImageTk.PhotoImage] = {}

        self._box = tk.Canvas(
            self, width=20, height=20, bg=parent_bg, bd=0, highlightthickness=0, cursor="hand2"
        )
        self._box.pack(side=tk.LEFT, padx=(0, 7))
        self._img_id: Optional[int] = None

        self._lbl = tk.Label(
            self,
            text=text,
            bg=parent_bg,
            fg=TEXT_PRIMARY if checked else TEXT_SECONDARY,
            font=font,
            cursor="hand2",
        )
        self._lbl.pack(side=tk.LEFT)

        for w in (self, self._box, self._lbl):
            w.bind("<Enter>", self._on_enter)
            w.bind("<Leave>", self._on_leave)
            w.bind("<ButtonPress-1>", self._on_press)
            w.bind("<ButtonRelease-1>", self._on_release)

        self._redraw()

    def is_checked(self) -> bool:
        return self._checked

    def set_checked(self, value: bool) -> None:
        val = bool(value)
        if val != self._checked:
            self._checked = val
            self._redraw()

    def _on_enter(self, _e=None) -> None:
        self._hovered = True
        self._redraw()

    def _on_leave(self, _e=None) -> None:
        self._hovered = False
        self._pressed = False
        self._redraw()

    def _on_press(self, _e=None) -> None:
        self._pressed = True
        self._redraw()

    def _on_release(self, _e=None) -> None:
        if not self._pressed:
            return
        self._pressed = False
        self._checked = not self._checked
        self._redraw()
        if self._command is not None:
            self._command(self._checked)

    def _get_box_img(self, checked: bool, hovered: bool, pressed: bool) -> ImageTk.PhotoImage:
        key = (checked, hovered, pressed)
        cached = self._cache.get(key)
        if cached is not None:
            return cached

        S = 2
        W = H = 20 * S
        img = Image.new("RGBA", (W, H), _hex_to_rgb(self._parent_bg) + (255,))
        d = ImageDraw.Draw(img)

        y_off = 2 if pressed else 0
        poly = _chamfer_poly(3, 3 + y_off, W - 4, H - 4 + y_off // 2, 7)

        if checked:
            t_col = CRIMSON_ACT_TOP if pressed else (CRIMSON_HOV_TOP if hovered else CRIMSON_TOP)
            b_col = CRIMSON_ACT_BOT if pressed else (CRIMSON_HOV_BOT if hovered else CRIMSON_BOT)
            _draw_chamfer_gradient(img, poly, t_col, b_col, sheen_alpha=0 if pressed else 20)
            rim = BORDER_GOLD_HI if hovered else BORDER_GOLD
            _draw_poly_outline(d, poly, _hex_to_rgb(rim) + (255,), width=2)
            # Crisp hand-drawn gilded-ivory checkmark
            pts = [(11, 20 + y_off), (17, 27 + y_off), (29, 13 + y_off)]
            d.line([(x, y + 2) for x, y in pts], fill=(12, 4, 5, 210), width=4, joint="curve")
            d.line(pts, fill=(252, 236, 198, 255), width=4, joint="curve")
        else:
            fill = "#181115" if pressed else ("#20171C" if hovered else "#100B0E")
            d.polygon(poly, fill=_hex_to_rgb(fill) + (255,))
            rim = BORDER_GOLD if hovered else "#543E37"
            _draw_poly_outline(d, poly, _hex_to_rgb(rim) + (255,), width=2)
            # Subtle inner recessed shadow
            in_p = _chamfer_poly(6, 6 + y_off, W - 7, H - 7 + y_off // 2, 5)
            _draw_poly_outline(d, in_p, (5, 3, 4, 190), width=2)

        photo = ImageTk.PhotoImage(img.resize((20, 20), Image.Resampling.LANCZOS))
        self._cache[key] = photo
        return photo

    def _redraw(self) -> None:
        photo = self._get_box_img(self._checked, self._hovered, self._pressed)
        if self._img_id is None:
            self._img_id = self._box.create_image(0, 0, anchor="nw", image=photo)
        else:
            self._box.itemconfigure(self._img_id, image=photo)
        self._lbl.configure(
            fg="#FAF2E8" if self._hovered else (TEXT_PRIMARY if self._checked else TEXT_MUTED)
        )


# =============================================================================
# 5. Ornamental Divider & Section Header Helpers
# =============================================================================

def make_ornate_divider(
    parent: tk.Misc,
    *,
    bg: str = BG_CARD,
    line_color: str = "#38272C",
    gem_color: str = BORDER_GOLD_DIM,
    height: int = 9,
) -> tk.Canvas:
    """Thin bronze-iron horizontal divider with a tiny centered diamond filigree."""
    c = tk.Canvas(parent, width=1, height=height, bg=bg, bd=0, highlightthickness=0)
    cy = height // 2
    l_left = c.create_line(2, cy, 10, cy, fill=line_color)
    l_right = c.create_line(26, cy, 34, cy, fill=line_color)
    gem = c.create_polygon(18, cy - 3, 22, cy, 18, cy + 3, 14, cy, fill=gem_color, outline="")

    def _draw(event=None) -> None:
        w = max(20, int(event.width) if event is not None else c.winfo_width())
        cx = w // 2
        c.coords(l_left, 2, cy, max(2, cx - 8), cy)
        c.coords(l_right, min(w - 2, cx + 8), cy, w - 2, cy)
        c.coords(gem, cx, cy - 3, cx + 4, cy, cx, cy + 3, cx - 4, cy)

    c.bind("<Configure>", _draw)
    return c


def make_section_header(
    parent: tk.Misc,
    title: str,
    *,
    bg: str = BG_CARD,
    font: tuple = ("Segoe UI", 8, "bold"),
    accent: str = TEXT_GOLD,
) -> tk.Frame:
    """Metin2 micro-header with small diamond glyph and trailing subtle hairline."""
    row = tk.Frame(parent, bg=bg)
    gem = tk.Canvas(row, width=9, height=9, bg=bg, bd=0, highlightthickness=0)
    gem.pack(side=tk.LEFT, padx=(0, 6))
    gem.create_polygon(4, 1, 8, 4, 4, 8, 1, 4, fill=BORDER_GOLD, outline="")

    tk.Label(row, text=title, bg=bg, fg=accent, font=font, anchor="w").pack(side=tk.LEFT)

    rule = tk.Canvas(row, width=1, height=9, bg=bg, bd=0, highlightthickness=0)
    rule.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(8, 0))
    line_id = rule.create_line(0, 5, 10, 5, fill="#35252B")
    rule.bind("<Configure>", lambda e, r=rule, lid=line_id: r.coords(lid, 0, 5, max(2, e.width), 5))
    return row
