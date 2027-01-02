"""Metin2-Inspired Forged Obsidian-Iron, Imperial Crimson & Antique Gold Tkinter UI for DarkLu."""
from __future__ import annotations

import ctypes
from ctypes import wintypes
import queue
import threading
import tkinter as tk
from tkinter import font as tkfont
from tkinter import filedialog, messagebox, ttk
from typing import Optional

import cv2
from PIL import Image, ImageTk

from .config import AppConfig, MAP_PROFILE_LABELS, TEMPLATES_DIR, models_for_map_profile
from .input_controller import has_modifier_pressed, is_key_pressed
from .state_machine import BotEngine, EngineSnapshot
from .ui_widgets import (
    BG_APP,
    BG_CARD,
    BG_CONTROL,
    BG_CONTROL_ACT,
    BG_CONTROL_HOV,
    BG_INSET,
    BG_PREVIEW,
    BORDER_GOLD,
    BORDER_GOLD_DIM,
    BORDER_GOLD_HI,
    BORDER_IRON,
    BORDER_SUBTLE,
    CRIMSON_BOT,
    CRIMSON_TOP,
    DOT_ALARM,
    DOT_IDLE,
    DOT_QA,
    DOT_RUN,
    DOT_WATCH,
    PILL_ALARM_BG,
    PILL_ALARM_FG,
    PILL_IDLE_BG,
    PILL_IDLE_FG,
    PILL_QA_BG,
    PILL_QA_FG,
    PILL_RUN_BG,
    PILL_RUN_FG,
    PILL_WATCH_BG,
    PILL_WATCH_FG,
    SEG_TRACK_BG,
    TEXT_GOLD,
    TEXT_MUTED,
    TEXT_PRIMARY,
    TEXT_SECONDARY,
    CraftButton,
    CraftCheckbox,
    CraftSegmentBar,
    NotchedPanel,
    make_ornate_divider,
    make_section_header,
)
from .updater import (
    UpdateCheckResult,
    check_for_updates,
    download_and_stage_update,
    launch_apply_and_restart,
    load_local_manifest,
)
from .window_capture import WindowInfo, choose_best_window_index, is_window_foreground, list_open_windows

_user32 = ctypes.windll.user32
_GA_ROOT = 2

ALLOWED_MAX_DISTANCES: tuple[int, ...] = (20, 25, 30)
ALLOWED_MAP_PROFILES: tuple[str, ...] = ("genel", "sohan", "kizil_orman")

BANNER_ALARM_BG = "#541117"
BANNER_ALARM_DIM = "#380C10"
BANNER_QA_BG = "#291B0E"


def _apply_win11_dark_titlebar(win: tk.Misc) -> None:
    """Enable native Windows 11 dark title bar + dark crimson caption tint via DWM."""
    try:
        win.update_idletasks()
        hwnd = int(_user32.GetAncestor(int(win.winfo_id()), _GA_ROOT)) or int(win.winfo_id())
        val = ctypes.c_int(1)
        dwmapi = ctypes.windll.dwmapi
        if dwmapi.DwmSetWindowAttribute(hwnd, 20, ctypes.byref(val), ctypes.sizeof(val)) != 0:
            dwmapi.DwmSetWindowAttribute(hwnd, 19, ctypes.byref(val), ctypes.sizeof(val))
        # Win11 22000+ custom caption color (COLORREF BGR for #120D10 = 0x00100D12)
        caption_bgr = ctypes.c_int(0x00100D12)
        dwmapi.DwmSetWindowAttribute(hwnd, 35, ctypes.byref(caption_bgr), ctypes.sizeof(caption_bgr))
        border_bgr = ctypes.c_int(0x002B1F36)
        dwmapi.DwmSetWindowAttribute(hwnd, 34, ctypes.byref(border_bgr), ctypes.sizeof(border_bgr))
    except Exception:
        pass


def _pick_fonts(root: tk.Tk) -> tuple[str, str, str]:
    """Select crisp Windows 11 UI, display-serif, and monospace font families."""
    try:
        fams = set(tkfont.families(root))
    except Exception:
        fams = set()
    ui_font = "Segoe UI Variable Text" if "Segoe UI Variable Text" in fams else "Segoe UI"
    mono_font = "Cascadia Mono" if "Cascadia Mono" in fams else "Consolas"
    display_font = next(
        (f for f in ("Cinzel", "Palatino Linotype", "Georgia", "Cambria") if f in fams),
        ui_font,
    )
    return ui_font, mono_font, display_font


def _apply_app_icon(root: tk.Tk) -> tuple[Optional[ImageTk.PhotoImage], Optional[ImageTk.PhotoImage]]:
    """Load the emblem (.ico) onto the window titlebar, taskbar, and small header badge."""
    ico_path = TEMPLATES_DIR / "app_icon.ico"
    if ico_path.exists():
        try:
            root.iconbitmap(default=str(ico_path))
        except Exception:
            pass
        try:
            with Image.open(ico_path) as im:
                im_rgba = im.convert("RGBA")
                photo = ImageTk.PhotoImage(im_rgba.resize((64, 64), Image.Resampling.LANCZOS))
                small = ImageTk.PhotoImage(im_rgba.resize((20, 20), Image.Resampling.LANCZOS))
                root.iconphoto(True, photo)
                return photo, small
        except Exception:
            return None, None
    return None, None


class AppGUI:
    """Metin2-themed dark crimson & antique gold control panel for DarkLu."""

    def __init__(self, config: AppConfig, auto_watch: bool = False, save_on_init: bool = True) -> None:
        self.config = config
        self._persist_config = bool(save_on_init)
        self._enforce_optimal_defaults(save=save_on_init)

        self._snap_queue: "queue.Queue[EngineSnapshot]" = queue.Queue(maxsize=2)
        self._windows: list[WindowInfo] = []
        self._photo: Optional[ImageTk.PhotoImage] = None
        self._last_preview_pil: Optional[Image.Image] = None
        self._canvas_img_id: Optional[int] = None
        self._last_banner_key: tuple = ("", "", False)
        self._hotkey_prev: dict[str, bool] = {"start": False, "stop": False, "watch": False, "silence": False}
        self._closed = False
        self._alarm_blink = False
        self._last_rendered_dbg_events: list[str] = []
        self._last_rendered_dbg_bot_events: list[str] = []
        self._dbg_win: Optional[tk.Toplevel] = None
        self._about_win: Optional[tk.Toplevel] = None
        self._win_popup: Optional[tk.Toplevel] = None
        self._win_selected_idx: int = -1
        self._win_labels: list[str] = []
        self._dbg_vars: dict[str, tk.StringVar] = {}
        self.dbg_text: Optional[tk.Text] = None
        self.dbg_bot_text: Optional[tk.Text] = None
        self._upd_win: Optional[tk.Toplevel] = None
        self._upd_queue: "queue.Queue[tuple]" = queue.Queue()
        self._upd_cancel_event: Optional[threading.Event] = None
        self._upd_info: Optional[UpdateCheckResult] = None
        self._upd_state: str = "idle"
        self._upd_anim_pos: float = 0.0
        self._upd_anim_dir: float = 1.0
        self._upd_poll_after: Optional[str] = None
        self._upd_anim_after: Optional[str] = None
        self._upd_widgets: dict[str, tk.Misc] = {}
        self._upd_bar_fill_id: Optional[int] = None
        self._preview_resize_fast_after: Optional[str] = None
        self._preview_resize_hq_after: Optional[str] = None
        self._layout_after: Optional[str] = None
        self._last_root_size: tuple[int, int] = (0, 0)
        self._cur_right_w: int = 360
        self._cur_card_gap: int = 9
        self._cur_deck_w: int = 720
        self._raw_state_text: str = "Hazır"
        self._raw_banner_text: str = (
            "Sistem hazır — pencere seçip Başlat (Num7) veya Önizleme (Num9) ile devam edin"
        )

        self.root = tk.Tk()
        self.root.title("DarkLu")
        self.root.geometry("1128x712")
        self.root.minsize(1010, 708)
        self.root.configure(bg=BG_APP)
        self._app_icon, self._brand_icon = _apply_app_icon(self.root)
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)

        self._ui_font, self._mono_font, self._display_font = _pick_fonts(self.root)
        self._state_font_obj = tkfont.Font(root=self.root, family=self._mono_font, size=9, weight="bold")
        self._banner_font_obj = tkfont.Font(root=self.root, family=self._ui_font, size=9)
        self._configure_ttk_styles()
        self._build_ui()
        _apply_win11_dark_titlebar(self.root)

        self.engine = BotEngine(self.config, on_snapshot=self._enqueue_snapshot)
        self.root.update_idletasks()
        self.engine.set_gui_hwnd(self._gui_root_hwnd())

        self._refresh_windows(initial=True)
        self._update_alarm_controls()

        if auto_watch:
            self.engine.start_watch_only()

        self._poll_ui()
        self._poll_hotkeys()

    def _enforce_optimal_defaults(self, save: bool = True) -> None:
        """Apply optimal hidden Metin-only settings automatically."""
        cfg = self.config
        cfg.use_hp_bar_detection = True
        cfg.use_map_navigation = True
        cfg.verify_target_name_ocr = True
        cfg.skip_contested_stones = True
        cfg.camera_rotate_mode = "q_e"
        cfg.roam_move_mode = "w_key"
        cfg.ocr_check_interval_sec = 1.5
        cfg.roam_walk_duration_sec = 4.0
        cfg.cam_turn_step_sec = max(0.15, min(0.60, float(cfg.cam_turn_step_sec)))
        cur_dist = int(round(float(getattr(cfg, "max_metin_distance_m", 20.0))))
        cfg.max_metin_distance_m = float(cur_dist if cur_dist in ALLOWED_MAX_DISTANCES else 20)
        cur_prof = str(getattr(cfg, "map_profile", "sohan") or "sohan").strip().lower()
        cfg.map_profile = cur_prof if cur_prof in ALLOWED_MAP_PROFILES else "sohan"
        cfg.hp_stall_timeout_sec = max(1.0, min(120.0, float(getattr(cfg, "hp_stall_timeout_sec", 12.0))))
        cfg.abandon_turn_angle_deg = max(0.0, min(360.0, float(getattr(cfg, "abandon_turn_angle_deg", 120.0))))
        cfg.abandon_walk_sec = max(0.0, min(30.0, float(getattr(cfg, "abandon_walk_sec", 4.0))))
        cfg.hp_stall_min_drop_pct = 3.0
        cfg.attack_duration_sec = max(16.0, float(cfg.attack_duration_sec))
        cfg.confidence_threshold = max(0.32, min(0.36, float(cfg.confidence_threshold)))
        cfg.active_models = models_for_map_profile(cfg.map_profile)
        if save:
            cfg.save()

    def _gui_root_hwnd(self) -> Optional[int]:
        try:
            wid = int(self.root.winfo_id())
            root_hwnd = int(_user32.GetAncestor(wid, _GA_ROOT))
            return root_hwnd if root_hwnd else wid
        except Exception:
            return None

    def _configure_ttk_styles(self) -> None:
        style = ttk.Style(self.root)
        try:
            style.theme_use("clam")
        except Exception:
            pass
        style.configure(
            "App.TCombobox",
            fieldbackground=BG_INSET,
            background=BG_CONTROL,
            foreground=TEXT_PRIMARY,
            arrowcolor=TEXT_GOLD,
            bordercolor=BORDER_IRON,
            lightcolor=BORDER_IRON,
            darkcolor=BORDER_IRON,
            padding=(9, 5),
        )
        style.map(
            "App.TCombobox",
            fieldbackground=[("readonly", BG_INSET)],
            selectbackground=[("readonly", BG_INSET)],
            selectforeground=[("readonly", TEXT_PRIMARY)],
            foreground=[("readonly", TEXT_PRIMARY)],
            background=[("active", BG_CONTROL_HOV), ("readonly", BG_CONTROL)],
            bordercolor=[("focus", BORDER_GOLD), ("hover", BORDER_GOLD_DIM)],
            arrowcolor=[("hover", BORDER_GOLD_HI)],
        )
        style.configure(
            "App.Vertical.TScrollbar",
            background="#2B1F24",
            troughcolor=BG_INSET,
            bordercolor=BG_INSET,
            lightcolor=BG_INSET,
            darkcolor=BG_INSET,
            arrowcolor=TEXT_GOLD,
            borderwidth=0,
            relief="flat",
        )
        style.map(
            "App.Vertical.TScrollbar",
            background=[("active", "#3D2B32"), ("pressed", BORDER_GOLD_DIM)],
            arrowcolor=[("active", BORDER_GOLD_HI)],
        )
        self.root.option_add("*TCombobox*Listbox.background", BG_CARD)
        self.root.option_add("*TCombobox*Listbox.foreground", TEXT_PRIMARY)
        self.root.option_add("*TCombobox*Listbox.selectBackground", CRIMSON_TOP)
        self.root.option_add("*TCombobox*Listbox.selectForeground", "#FFF8ED")
        self.root.option_add("*TCombobox*Listbox.font", (self._ui_font, 9))

    def _build_ui(self) -> None:
        outer = tk.Frame(self.root, bg=BG_APP, padx=14, pady=10)
        outer.pack(fill=tk.BOTH, expand=True)
        outer.bind("<Configure>", self._on_outer_configure)

        # ---- SLEEK TOP CREST BAR (Brand Emblem + Version — zero OCR trigger keywords!) ----
        top_bar = tk.Frame(outer, bg=BG_APP)
        top_bar.pack(fill=tk.X, pady=(0, 8))

        brand_left = tk.Frame(top_bar, bg=BG_APP)
        brand_left.pack(side=tk.LEFT)
        if self._brand_icon is not None:
            tk.Label(brand_left, image=self._brand_icon, bg=BG_APP).pack(side=tk.LEFT, padx=(2, 8))
        tk.Label(
            brand_left,
            text="DARKLU",
            bg=BG_APP,
            fg=TEXT_GOLD,
            font=(self._display_font, 12, "bold"),
        ).pack(side=tk.LEFT)

        tk.Label(
            brand_left,
            text="  ◆  Alfa2 Metin Asistanı",
            bg=BG_APP,
            fg=TEXT_MUTED,
            font=(self._ui_font, 8),
        ).pack(side=tk.LEFT, pady=(2, 0))

        local_ver = load_local_manifest().version
        tk.Label(
            top_bar,
            text=f"v{local_ver}",
            bg=BG_INSET,
            fg=TEXT_GOLD,
            font=(self._mono_font, 8, "bold"),
            padx=8,
            pady=2,
            highlightthickness=1,
            highlightbackground=BORDER_GOLD_DIM,
        ).pack(side=tk.RIGHT, padx=(6, 2))

        self.btn_about = CraftButton(
            top_bar,
            text="Hakkında",
            command=self._open_about,
            style="subtle",
            height=23,
            width=74,
            font=(self._ui_font, 8, "bold"),
            cut=5,
            parent_bg=BG_APP,
            rivets=False,
        )
        self.btn_about.pack(side=tk.RIGHT, padx=(0, 2))

        make_ornate_divider(
            outer, bg=BG_APP, line_color="#3E1E24", gem_color=BORDER_GOLD, height=8
        ).pack(fill=tk.X, pady=(0, 8))

        # ---- MAIN TWO-COLUMN BODY ----
        # Left Column: Large Ornate Live Preview + Live Game Info Deck
        # Right Column: Window Selector + Metin Mode Rules + All Action/Alarm/Tool Buttons
        body = tk.Frame(outer, bg=BG_APP)
        body.pack(fill=tk.BOTH, expand=True)
        body.columnconfigure(0, weight=1)
        body.columnconfigure(1, weight=0, minsize=360)
        body.rowconfigure(0, weight=1)
        self._body_frame = body

        # =====================================================================
        # LEFT COLUMN — Canlı Önizleme & Oyun Bilgi Ekranı
        # =====================================================================
        left = tk.Frame(body, bg=BG_APP)
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 12))
        left.columnconfigure(0, weight=1)
        left.rowconfigure(0, weight=1)

        # 1) Ornate Forged-Iron Preview Frame
        self.preview_panel = NotchedPanel(
            left,
            parent_bg=BG_APP,
            fill_top="#161013",
            fill_bot="#0F0A0C",
            body_bg=BG_PREVIEW,
            border_outer="#442E33",
            border_inner=BORDER_GOLD_DIM,
            accent_gold=BORDER_GOLD,
            notch_cut=11,
            pad_x=9,
            pad_y=9,
            ornate_corners=True,
        )
        self.preview_panel.grid(row=0, column=0, sticky="nsew")

        self.preview_canvas = tk.Canvas(
            self.preview_panel.body,
            width=640,
            height=340,
            bg=BG_PREVIEW,
            highlightthickness=0,
        )
        self.preview_canvas.pack(fill=tk.BOTH, expand=True)
        self._placeholder_emblem_ids: list[int] = []
        self._placeholder_title_id = self.preview_canvas.create_text(
            320,
            155,
            text="CANLI ÖNİZLEME",
            fill=TEXT_GOLD,
            font=(self._display_font, 13, "bold"),
            justify=tk.CENTER,
        )
        self._placeholder_id = self.preview_canvas.create_text(
            320,
            188,
            text="Oyun penceresini seçip Önizleme (Num9) veya Başlat (Num7) ile devam edin",
            fill=TEXT_MUTED,
            font=(self._ui_font, 9),
            justify=tk.CENTER,
        )
        self.preview_canvas.bind("<Configure>", self._recenter_placeholder)

        # 2) Live Game Status & Telemetry Deck (below Preview on Left Side)
        self.status_deck = NotchedPanel(
            left,
            parent_bg=BG_APP,
            border_outer=BORDER_IRON,
            border_inner=BORDER_GOLD_DIM,
            accent_gold=BORDER_GOLD,
            notch_cut=9,
            pad_x=13,
            pad_y=10,
            ornate_corners=True,
        )
        self.status_deck.grid(row=1, column=0, sticky="ew", pady=(10, 0))
        self.status_deck.bind("<Configure>", self._on_status_deck_configure, add="+")

        # Status Banner Row (clickable to silence active alarm)
        self.banner_frame = tk.Frame(
            self.status_deck.body,
            bg=BG_INSET,
            padx=10,
            pady=7,
            highlightthickness=1,
            highlightbackground="#332328",
            cursor="hand2",
        )
        self.banner_frame.pack(fill=tk.X)
        self.banner_frame.bind("<Button-1>", lambda _e: self._on_silence_alarm())

        self.status_dot = tk.Canvas(
            self.banner_frame, width=12, height=12, bg=BG_INSET, highlightthickness=0, cursor="hand2"
        )
        self.status_dot.pack(side=tk.LEFT, padx=(0, 9))
        self.status_dot.bind("<Button-1>", lambda _e: self._on_silence_alarm())
        self._status_dot_ring = self.status_dot.create_polygon(
            6, 0, 12, 6, 6, 12, 0, 6, fill="", outline=BORDER_GOLD_DIM, width=1
        )
        self._status_dot_oval = self.status_dot.create_polygon(
            6, 2, 10, 6, 6, 10, 2, 6, fill=DOT_IDLE, outline=""
        )

        self.mode_pill = tk.Label(
            self.banner_frame,
            text="HAZIR",
            bg=PILL_IDLE_BG,
            fg=PILL_IDLE_FG,
            font=(self._ui_font, 8, "bold"),
            padx=9,
            pady=2,
            highlightthickness=1,
            highlightbackground="#3D2C31",
            cursor="hand2",
        )
        self.mode_pill.pack(side=tk.LEFT, padx=(0, 11))
        self.mode_pill.bind("<Button-1>", lambda _e: self._on_silence_alarm())

        self.banner_label = tk.Label(
            self.banner_frame,
            text="Sistem hazır — pencere seçip Başlat (Num7) veya Önizleme (Num9) ile devam edin",
            bg=BG_INSET,
            fg=TEXT_SECONDARY,
            font=(self._ui_font, 9),
            anchor="w",
            cursor="hand2",
        )
        self.banner_label.pack(side=tk.LEFT, fill=tk.X, expand=True)
        self.banner_label.bind("<Button-1>", lambda _e: self._on_silence_alarm())

        make_ornate_divider(self.status_deck.body, bg=BG_CARD, height=11).pack(fill=tk.X, pady=(5, 4))

        # 5 Carved Live Game Info Tiles
        telem_row = tk.Frame(self.status_deck.body, bg=BG_CARD)
        telem_row.pack(fill=tk.X)
        telem_row.columnconfigure(0, weight=4, minsize=128)
        telem_row.columnconfigure(1, weight=0, minsize=62)
        telem_row.columnconfigure(2, weight=0, minsize=166)
        telem_row.columnconfigure(3, weight=1, minsize=82)
        telem_row.columnconfigure(4, weight=0, minsize=52)

        self._t_state_var = tk.StringVar(value="Hazır")
        self._t_elapsed_var = tk.StringVar(value="00:00")
        self._t_stones_var = tk.StringVar(value="0 (dk'da 0.0 tane)")
        self._t_coord_var = tk.StringVar(value="—")
        self._t_fps_var = tk.StringVar(value="—")
        self.telemetry_var = tk.StringVar(
            value="Durum: Hazır  •  Süre: 00:00  •  Kırılan: 0 (dk'da 0.0 tane)  •  Konum: —  •  FPS: —"
        )

        metrics = [
            ("DURUM", self._t_state_var, TEXT_PRIMARY),
            ("SÜRE", self._t_elapsed_var, TEXT_SECONDARY),
            ("KIRILAN TAŞ", self._t_stones_var, TEXT_PRIMARY),
            ("KONUM", self._t_coord_var, TEXT_GOLD),
            ("FPS", self._t_fps_var, TEXT_SECONDARY),
        ]
        self._state_cell: Optional[tk.Frame] = None
        for col_i, (label_txt, var, val_fg) in enumerate(metrics):
            cell = tk.Frame(
                telem_row,
                bg=BG_INSET,
                padx=8,
                pady=5,
                highlightthickness=1,
                highlightbackground="#2C1E23",
            )
            cell.grid(row=0, column=col_i, sticky="ew", padx=(0 if col_i == 0 else 6, 0))
            if col_i == 0:
                self._state_cell = cell
                cell.bind("<Configure>", self._on_state_cell_configure, add="+")
            tk.Label(
                cell,
                text=label_txt,
                bg=BG_INSET,
                fg=TEXT_MUTED,
                font=(self._ui_font, 7, "bold"),
                anchor="w",
            ).pack(fill=tk.X)
            tk.Label(
                cell,
                textvariable=var,
                bg=BG_INSET,
                fg=val_fg,
                font=(self._mono_font, 9, "bold" if col_i in (0, 2) else "normal"),
                anchor="w",
            ).pack(fill=tk.X, pady=(1, 0))

        # =====================================================================
        # RIGHT COLUMN — Pencere, Mod Seçenekleri ve Tüm Butonlar
        # sticky="new" + fixed natural height keeps right column's geometry
        # constant during vertical drag so Win32/Tk doesn't repaint ~80 widgets!
        # =====================================================================
        right = tk.Frame(body, bg=BG_APP, width=360)
        right.grid(row=0, column=1, sticky="new")
        right.columnconfigure(0, weight=1)
        self._right_col = right
        self._right_base_h: int = 636

        # ---- Card 1: Oyun Penceresi ----
        win_panel = NotchedPanel(
            right,
            parent_bg=BG_APP,
            notch_cut=8,
            pad_x=13,
            pad_y=9,
            ornate_corners=True,
        )
        win_panel.grid(row=0, column=0, sticky="ew", pady=(0, 9))
        self._win_panel = win_panel

        make_section_header(
            win_panel.body, "OYUN PENCERESİ", bg=BG_CARD, font=(self._ui_font, 8, "bold")
        ).pack(fill=tk.X, pady=(0, 7))

        win_row = tk.Frame(win_panel.body, bg=BG_CARD)
        win_row.pack(fill=tk.X)

        self.window_var = tk.StringVar(value="Oyun penceresi seçin...")
        self.win_pick_frame = tk.Frame(
            win_row,
            bg=BG_INSET,
            height=30,
            highlightthickness=1,
            highlightbackground=BORDER_IRON,
            cursor="hand2",
        )
        self.win_pick_frame.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 7))
        self.win_pick_frame.pack_propagate(False)
        self.win_pick_label = tk.Label(
            self.win_pick_frame,
            textvariable=self.window_var,
            bg=BG_INSET,
            fg=TEXT_PRIMARY,
            font=(self._ui_font, 9),
            anchor="w",
            padx=9,
            pady=5,
            cursor="hand2",
        )
        self.win_pick_label.pack(side=tk.LEFT, fill=tk.X, expand=True)
        self.win_pick_arrow = tk.Label(
            self.win_pick_frame,
            text="▾",
            bg=BG_CONTROL,
            fg=TEXT_GOLD,
            font=(self._ui_font, 9, "bold"),
            padx=8,
            pady=5,
            cursor="hand2",
        )
        self.win_pick_arrow.pack(side=tk.RIGHT, fill=tk.Y)
        for _w in (self.win_pick_frame, self.win_pick_label, self.win_pick_arrow):
            _w.bind("<Button-1>", lambda _e: self._toggle_window_popup())
            _w.bind(
                "<Enter>",
                lambda _e: (
                    self.win_pick_frame.configure(highlightbackground=BORDER_GOLD_DIM),
                    self.win_pick_arrow.configure(bg=BG_CONTROL_HOV, fg=BORDER_GOLD_HI),
                ),
            )
            _w.bind(
                "<Leave>",
                lambda _e: (
                    self.win_pick_frame.configure(highlightbackground=BORDER_IRON),
                    self.win_pick_arrow.configure(bg=BG_CONTROL, fg=TEXT_GOLD),
                ),
            )

        self.btn_refresh = CraftButton(
            win_row,
            text="Yenile",
            command=lambda: self._refresh_windows(initial=False),
            style="subtle",
            height=30,
            width=70,
            font=(self._ui_font, 8, "bold"),
            cut=6,
            parent_bg=BG_CARD,
            rivets=False,
        )
        self.btn_refresh.pack(side=tk.RIGHT)

        # ---- Card 2: Metin Taşı Modu & Kurallar ----
        mode_panel = NotchedPanel(
            right,
            parent_bg=BG_APP,
            notch_cut=9,
            pad_x=13,
            pad_y=11,
            ornate_corners=True,
        )
        mode_panel.grid(row=1, column=0, sticky="ew", pady=(0, 10))
        self._mode_panel = mode_panel

        mode_hdr = tk.Frame(mode_panel.body, bg=BG_CARD)
        mode_hdr.pack(fill=tk.X, pady=(0, 2))
        tk.Label(
            mode_hdr,
            text="Metin Taşı Modu",
            bg=BG_CARD,
            fg=TEXT_PRIMARY,
            font=(self._ui_font, 10, "bold"),
            anchor="w",
        ).pack(side=tk.LEFT)
        tk.Label(
            mode_hdr,
            text="AKTİF",
            bg=PILL_RUN_BG,
            fg=PILL_RUN_FG,
            font=(self._ui_font, 7, "bold"),
            padx=7,
            pady=2,
            highlightthickness=1,
            highlightbackground="#22573E",
        ).pack(side=tk.RIGHT)

        self._mode_desc_lbl = tk.Label(
            mode_panel.body,
            text="Yakındaki metini seçer, kırılana kadar keser ve sıradakine geçer.",
            bg=BG_CARD,
            fg=TEXT_SECONDARY,
            font=(self._ui_font, 8),
            justify=tk.LEFT,
            anchor="w",
            wraplength=316,
        )
        self._mode_desc_lbl.pack(fill=tk.X, pady=(1, 7))
        mode_panel.body.bind(
            "<Configure>",
            lambda e: self._mode_desc_lbl.configure(wraplength=max(220, int(e.width) - 6))
            if int(e.width) > 120
            else None,
            add="+",
        )

        rules_box = tk.Frame(
            mode_panel.body,
            bg=BG_INSET,
            padx=11,
            pady=10,
            highlightthickness=1,
            highlightbackground="#332328",
        )
        rules_box.pack(fill=tk.X)
        rules_box.columnconfigure(1, weight=1)

        # Row 0: Harita Segmented Control
        tk.Label(
            rules_box,
            text="Harita",
            bg=BG_INSET,
            fg=TEXT_GOLD,
            font=(self._ui_font, 8, "bold"),
            anchor="w",
        ).grid(row=0, column=0, sticky="w", pady=2)

        self.map_seg = CraftSegmentBar(
            rules_box,
            items=[(k, MAP_PROFILE_LABELS[k]) for k in ALLOWED_MAP_PROFILES],
            on_select=lambda k: self._on_select_map_profile(str(k)),
            selected=self._current_map_profile(),
            height=26,
            width=216,
            font=(self._ui_font, 8, "bold"),
            parent_bg=BG_INSET,
        )
        self.map_seg.grid(row=0, column=1, sticky="e", pady=1)

        tk.Frame(rules_box, bg=BORDER_SUBTLE, height=1).grid(row=1, column=0, columnspan=2, sticky="ew", pady=7)

        # Row 2: Menzil Sınırı Segmented Control
        tk.Label(
            rules_box,
            text="Menzil Sınırı",
            bg=BG_INSET,
            fg=TEXT_GOLD,
            font=(self._ui_font, 8, "bold"),
            anchor="w",
        ).grid(row=2, column=0, sticky="w", pady=2)

        self.dist_seg = CraftSegmentBar(
            rules_box,
            items=[(d, f"{d}m") for d in ALLOWED_MAX_DISTANCES],
            on_select=lambda v: self._on_select_max_distance(int(v)),
            selected=self._current_max_distance_int(),
            height=25,
            width=142,
            font=(self._mono_font, 8, "bold"),
            parent_bg=BG_INSET,
        )
        self.dist_seg.grid(row=2, column=1, sticky="e", pady=1)

        tk.Frame(rules_box, bg=BORDER_SUBTLE, height=1).grid(row=3, column=0, columnspan=2, sticky="ew", pady=7)

        # Row 4: Editable Vazgeçme (HP stall timeout)
        tk.Label(
            rules_box,
            text="Vazgeçme",
            bg=BG_INSET,
            fg=TEXT_MUTED,
            font=(self._ui_font, 8),
            anchor="w",
        ).grid(row=4, column=0, sticky="w", pady=2)

        stall_wrap = tk.Frame(rules_box, bg=BG_INSET)
        stall_wrap.grid(row=4, column=1, sticky="e", pady=2)

        self._stall_sec_var = tk.StringVar(value=self._fmt_num(self.config.hp_stall_timeout_sec))
        self.ent_stall_sec = self._make_num_entry(
            stall_wrap, self._stall_sec_var, width=4, allow_decimal=True
        )
        self.ent_stall_sec.pack(side=tk.LEFT)
        self._bind_num_entry(
            self.ent_stall_sec, self._stall_sec_var, "hp_stall_timeout_sec", 1.0, 120.0, "Vazgeçme süresi", " sn"
        )
        tk.Label(
            stall_wrap,
            text=" sn / %97 HP",
            bg=BG_INSET,
            fg=TEXT_SECONDARY,
            font=(self._mono_font, 8),
        ).pack(side=tk.LEFT)

        tk.Frame(rules_box, bg=BORDER_SUBTLE, height=1).grid(row=5, column=0, columnspan=2, sticky="ew", pady=7)

        # Row 6: Editable Terk Manevrası
        tk.Label(
            rules_box,
            text="Terk Manevrası",
            bg=BG_INSET,
            fg=TEXT_MUTED,
            font=(self._ui_font, 8),
            anchor="w",
        ).grid(row=6, column=0, sticky="w", pady=2)

        abandon_wrap = tk.Frame(rules_box, bg=BG_INSET)
        abandon_wrap.grid(row=6, column=1, sticky="e", pady=2)

        self._abandon_deg_var = tk.StringVar(
            value=self._fmt_num(getattr(self.config, "abandon_turn_angle_deg", 120.0))
        )
        self.ent_abandon_deg = self._make_num_entry(abandon_wrap, self._abandon_deg_var, width=4)
        self.ent_abandon_deg.pack(side=tk.LEFT)
        self._bind_num_entry(
            self.ent_abandon_deg,
            self._abandon_deg_var,
            "abandon_turn_angle_deg",
            0.0,
            360.0,
            "Terk açısı",
            "°",
        )
        tk.Label(
            abandon_wrap,
            text="° + ",
            bg=BG_INSET,
            fg=TEXT_SECONDARY,
            font=(self._mono_font, 8),
        ).pack(side=tk.LEFT)

        self._abandon_walk_var = tk.StringVar(
            value=self._fmt_num(getattr(self.config, "abandon_walk_sec", 4.0))
        )
        self.ent_abandon_walk = self._make_num_entry(
            abandon_wrap, self._abandon_walk_var, width=3, allow_decimal=True
        )
        self.ent_abandon_walk.pack(side=tk.LEFT)
        self._bind_num_entry(
            self.ent_abandon_walk,
            self._abandon_walk_var,
            "abandon_walk_sec",
            0.0,
            30.0,
            "Terk yürüme süresi",
            " sn",
        )
        tk.Label(
            abandon_wrap,
            text=" sn",
            bg=BG_INSET,
            fg=TEXT_SECONDARY,
            font=(self._mono_font, 8),
        ).pack(side=tk.LEFT)

        # Row 8: Editable Metin Taraması (fixed 12 steps, user configures angle per step)
        tk.Frame(rules_box, bg=BORDER_SUBTLE, height=1).grid(
            row=7, column=0, columnspan=2, sticky="ew", pady=7
        )
        tk.Label(
            rules_box,
            text="Metin Taraması",
            bg=BG_INSET,
            fg=TEXT_MUTED,
            font=(self._ui_font, 8),
            anchor="w",
        ).grid(row=8, column=0, sticky="w", pady=2)

        scan_wrap = tk.Frame(rules_box, bg=BG_INSET)
        scan_wrap.grid(row=8, column=1, sticky="e", pady=2)

        init_scan_deg = max(10.0, min(180.0, float(getattr(self.config, "cam_turn_angle_deg", 30.0))))
        tk.Label(
            scan_wrap,
            text="12 × ",
            bg=BG_INSET,
            fg=TEXT_SECONDARY,
            font=(self._mono_font, 8),
        ).pack(side=tk.LEFT)

        self._scan_deg_var = tk.StringVar(value=self._fmt_num(init_scan_deg))
        self.ent_scan_deg = self._make_num_entry(scan_wrap, self._scan_deg_var, width=4)
        self.ent_scan_deg.pack(side=tk.LEFT)
        self._bind_num_entry(
            self.ent_scan_deg,
            self._scan_deg_var,
            "cam_turn_angle_deg",
            10.0,
            180.0,
            "Tarama açısı",
            "°",
        )
        walk_lbl = self._fmt_num(float(getattr(self.config, "roam_walk_duration_sec", 4.0)))
        tk.Label(
            scan_wrap,
            text=f"° + {walk_lbl} sn",
            bg=BG_INSET,
            fg=TEXT_SECONDARY,
            font=(self._mono_font, 8),
        ).pack(side=tk.LEFT)

        # ---- Card 3: Kontrol & Butonlar (Mod seçeneklerinin hemen altında, sağ panele uygun kompakt boyutlarda) ----
        ctrl_panel = NotchedPanel(
            right,
            parent_bg=BG_APP,
            notch_cut=9,
            pad_x=13,
            pad_y=12,
            ornate_corners=True,
        )
        ctrl_panel.grid(row=2, column=0, sticky="ew")

        make_section_header(
            ctrl_panel.body, "KONTROL", bg=BG_CARD, font=(self._ui_font, 8, "bold")
        ).pack(fill=tk.X, pady=(0, 7))

        # Primary Action Buttons: Başlat (Num7) & Önizleme (Num9)
        act_row = tk.Frame(ctrl_panel.body, bg=BG_CARD)
        act_row.pack(fill=tk.X)
        act_row.columnconfigure((0, 1), weight=1, uniform="act")

        self.btn_farm_toggle = CraftButton(
            act_row,
            text="▶  Başlat (Num7)",
            command=self._on_toggle_farm,
            style="crimson",
            height=35,
            font=(self._ui_font, 9, "bold"),
            cut=7,
            parent_bg=BG_CARD,
            rivets=True,
        )
        self.btn_farm_toggle.grid(row=0, column=0, sticky="ew", padx=(0, 5))

        self.btn_watch = CraftButton(
            act_row,
            text="◆  Önizleme (Num9)",
            command=self._on_toggle_watch,
            style="steel",
            height=35,
            font=(self._ui_font, 9, "bold"),
            cut=7,
            parent_bg=BG_CARD,
            rivets=True,
        )
        self.btn_watch.grid(row=0, column=1, sticky="ew", padx=(5, 0))

        make_ornate_divider(ctrl_panel.body, bg=BG_CARD, height=11).pack(fill=tk.X, pady=(6, 5))

        # Alarm Row: balanced 3-column grid so checkbox, Sustur and Test sit cleanly aligned
        alarm_row = tk.Frame(ctrl_panel.body, bg=BG_CARD)
        alarm_row.pack(fill=tk.X)
        alarm_row.columnconfigure(0, weight=0)
        alarm_row.columnconfigure(1, weight=1)
        alarm_row.columnconfigure(2, weight=0)

        self.chk_alarm_sound = CraftCheckbox(
            alarm_row,
            text="Alarm Sesi",
            checked=bool(self.config.alarm_sound_enabled),
            command=self._on_alarm_sound_checkbox,
            font=(self._ui_font, 8, "bold"),
            parent_bg=BG_CARD,
        )
        self.chk_alarm_sound.grid(row=0, column=0, sticky="w", padx=(0, 8), pady=2)

        self.btn_alarm_mute = CraftButton(
            alarm_row,
            text="Sustur (Num4)",
            command=self._on_silence_alarm,
            style="subtle",
            height=29,
            font=(self._ui_font, 8, "bold"),
            cut=6,
            parent_bg=BG_CARD,
            rivets=False,
        )
        self.btn_alarm_mute.grid(row=0, column=1, sticky="ew", padx=(0, 6))

        self.btn_alarm_test = CraftButton(
            alarm_row,
            text="Test",
            command=self._on_test_alarm,
            style="subtle",
            height=29,
            width=52,
            font=(self._ui_font, 8, "bold"),
            cut=5,
            parent_bg=BG_CARD,
            rivets=False,
        )
        self.btn_alarm_test.grid(row=0, column=2, sticky="e")

        make_ornate_divider(ctrl_panel.body, bg=BG_CARD, height=11).pack(fill=tk.X, pady=(6, 5))

        # Utility Buttons Row: Debugger & Güncelle
        tool_row = tk.Frame(ctrl_panel.body, bg=BG_CARD)
        tool_row.pack(fill=tk.X)
        tool_row.columnconfigure(0, weight=3)
        tool_row.columnconfigure(1, weight=2)

        self.btn_debugger = CraftButton(
            tool_row,
            text="Debugger",
            command=self._open_debugger,
            style="steel",
            height=30,
            font=(self._ui_font, 8, "bold"),
            cut=6,
            parent_bg=BG_CARD,
            rivets=False,
        )
        self.btn_debugger.grid(row=0, column=0, sticky="ew", padx=(0, 5))

        self.btn_update = CraftButton(
            tool_row,
            text="Güncelle",
            command=self._open_updater,
            style="steel",
            height=30,
            font=(self._ui_font, 8, "bold"),
            cut=6,
            parent_bg=BG_CARD,
            rivets=False,
        )
        self.btn_update.grid(row=0, column=1, sticky="ew", padx=(5, 0))

        # Compact Hotkeys Legend
        hk_bar = tk.Frame(
            ctrl_panel.body,
            bg=BG_INSET,
            padx=8,
            pady=5,
            highlightthickness=1,
            highlightbackground="#2B1E23",
        )
        hk_bar.pack(fill=tk.X, pady=(8, 0))
        hk_bar.columnconfigure((0, 1), weight=1)

        hotkeys = [
            ("Num7", "Başlat"),
            ("Num8", "Durdur"),
            ("Num9", "Önizleme"),
            ("Num4", "Alarmı Sustur"),
        ]
        for i, (key_txt, desc_txt) in enumerate(hotkeys):
            r_i, c_i = divmod(i, 2)
            item = tk.Frame(hk_bar, bg=BG_INSET)
            item.grid(row=r_i, column=c_i, sticky="w", pady=1, padx=(0 if c_i == 0 else 8, 0))
            tk.Label(
                item,
                text=key_txt,
                bg=BG_CONTROL,
                fg=TEXT_GOLD,
                font=(self._mono_font, 7, "bold"),
                padx=5,
                pady=1,
                highlightthickness=1,
                highlightbackground=BORDER_GOLD_DIM,
            ).pack(side=tk.LEFT, padx=(0, 6))
            tk.Label(
                item,
                text=desc_txt,
                bg=BG_INSET,
                fg=TEXT_SECONDARY,
                font=(self._ui_font, 8),
            ).pack(side=tk.LEFT)

        # Lock right column to exact 360px width & its measured natural height so
        # vertical window drags never force Win32/Tk to repaint right-side widgets.
        self.root.update_idletasks()
        self._right_base_h = max(620, int(right.winfo_reqheight()))
        right.configure(width=360, height=self._right_base_h)
        right.grid_propagate(False)

    # =========================================================================
    # Secondary Window 1: Canlı Debugger (Metin2 Crimson & Gold Theme)
    # =========================================================================

    def _open_debugger(self) -> None:
        """Open (or focus) the separate Live Debugger popup window."""
        if self._dbg_win is not None and self._dbg_win.winfo_exists():
            try:
                self._dbg_win.deiconify()
                self._dbg_win.lift()
                self._dbg_win.focus_force()
            except Exception:
                pass
            return

        win = tk.Toplevel(self.root)
        # Title contains 'DarkLu' so list_open_windows excludes it automatically
        win.title("DarkLu — Debugger")
        win.geometry("480x700")
        win.minsize(410, 550)
        win.configure(bg=BG_APP)
        win.protocol("WM_DELETE_WINDOW", self._close_debugger)
        _apply_win11_dark_titlebar(win)
        self._dbg_win = win
        self.engine.debugger_open = True
        self._last_rendered_dbg_events = []
        self._last_rendered_dbg_bot_events = []

        dbg_panel = NotchedPanel(
            win,
            parent_bg=BG_APP,
            notch_cut=10,
            pad_x=14,
            pad_y=12,
            ornate_corners=True,
        )
        dbg_panel.pack(fill=tk.BOTH, expand=True, padx=10, pady=10)
        dbg_col = dbg_panel.body

        dbg_hdr = tk.Frame(dbg_col, bg=BG_CARD)
        dbg_hdr.pack(fill=tk.X, pady=(0, 9))
        tk.Label(
            dbg_hdr,
            text="DEBUGGER",
            bg=BG_CARD,
            fg=TEXT_GOLD,
            font=(self._display_font, 10, "bold"),
            anchor="w",
        ).pack(side=tk.LEFT)

        CraftButton(
            dbg_hdr,
            text="Temizle",
            command=self._on_clear_debug,
            style="subtle",
            height=26,
            width=66,
            font=(self._ui_font, 8, "bold"),
            cut=5,
            parent_bg=BG_CARD,
            rivets=False,
        ).pack(side=tk.RIGHT, padx=(5, 0))

        CraftButton(
            dbg_hdr,
            text="Kopyala",
            command=self._on_copy_debug,
            style="steel",
            height=26,
            width=66,
            font=(self._ui_font, 8, "bold"),
            cut=5,
            parent_bg=BG_CARD,
            rivets=False,
        ).pack(side=tk.RIGHT, padx=(5, 0))

        self._btn_save_diag = CraftButton(
            dbg_hdr,
            text="Tanı Kaydet",
            command=self._on_save_diagnostics,
            style="crimson",
            height=26,
            width=88,
            font=(self._ui_font, 8, "bold"),
            cut=5,
            parent_bg=BG_CARD,
            rivets=False,
        )
        self._btn_save_diag.pack(side=tk.RIGHT)

        kv_card = tk.Frame(
            dbg_col,
            bg=BG_INSET,
            padx=10,
            pady=8,
            highlightthickness=1,
            highlightbackground="#332328",
        )
        kv_card.pack(fill=tk.X, pady=(0, 10))
        kv_card.columnconfigure(1, weight=1)

        self._dbg_vars = {}
        dbg_rows = [
            ("phase", "Durum"),
            ("fps_gpu", "Hız"),
            ("coords", "Konum"),
            ("hp_bar", "Hedef Canı"),
            ("ocr_target", "Hedef Adı"),
            ("motion", "Hareket"),
            ("stones", "Metin"),
            ("vitals", "Kırılan"),
            ("bot_count", "Bot Sayacı"),
            ("system", "Sistem"),
        ]
        self._dbg_titles: dict[str, str] = dict(dbg_rows)
        for r_i, (key, title) in enumerate(dbg_rows):
            tk.Label(
                kv_card,
                text=f"{title}:",
                bg=BG_INSET,
                fg=TEXT_MUTED,
                font=(self._mono_font, 8, "bold"),
                anchor="w",
            ).grid(row=r_i, column=0, sticky="w", padx=(0, 8), pady=2)
            v = tk.StringVar(value="—")
            self._dbg_vars[key] = v
            val_color = "#6EE7B7" if key == "hp_bar" else ("#FCA5A5" if key == "bot_count" else TEXT_PRIMARY)
            tk.Label(
                kv_card,
                textvariable=v,
                bg=BG_INSET,
                fg=val_color,
                font=(self._mono_font, 8),
                anchor="w",
                justify=tk.LEFT,
            ).grid(row=r_i, column=1, sticky="ew", pady=2)

        make_section_header(
            dbg_col,
            "BOT KONTROL GÜNLÜĞÜ (Son 3 Saat • Maks. 200 Satır)",
            bg=BG_CARD,
            font=(self._ui_font, 8, "bold"),
            accent="#FCD34D",
        ).pack(fill=tk.X, pady=(0, 5))

        bot_log_wrap = tk.Frame(
            dbg_col,
            bg=BG_INSET,
            highlightthickness=1,
            highlightbackground="#332328",
        )
        bot_log_wrap.pack(fill=tk.X, pady=(0, 10))

        bot_scroll = ttk.Scrollbar(bot_log_wrap, orient=tk.VERTICAL, style="App.Vertical.TScrollbar")
        bot_scroll.pack(side=tk.RIGHT, fill=tk.Y)

        self.dbg_bot_text = tk.Text(
            bot_log_wrap,
            bg=BG_INSET,
            fg=TEXT_SECONDARY,
            font=(self._mono_font, 8),
            height=7,
            wrap=tk.WORD,
            relief=tk.FLAT,
            bd=0,
            padx=8,
            pady=6,
            spacing1=1,
            spacing3=2,
            state=tk.DISABLED,
            yscrollcommand=bot_scroll.set,
        )
        self.dbg_bot_text.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        bot_scroll.config(command=self.dbg_bot_text.yview)

        for tag_name, fg_col in (
            ("ok", "#6EE7B7"),
            ("warn", "#FCD34D"),
            ("err", "#FCA5A5"),
            ("info", "#93C5FD"),
            ("dim", TEXT_SECONDARY),
        ):
            self.dbg_bot_text.tag_configure(tag_name, foreground=fg_col)

        make_section_header(
            dbg_col,
            "OLAY GÜNLÜĞÜ (Son 3 Saat • Maks. 200 Satır)",
            bg=BG_CARD,
            font=(self._ui_font, 8, "bold"),
            accent=TEXT_GOLD,
        ).pack(fill=tk.X, pady=(0, 5))

        log_wrap = tk.Frame(
            dbg_col,
            bg=BG_INSET,
            highlightthickness=1,
            highlightbackground="#332328",
        )
        log_wrap.pack(fill=tk.BOTH, expand=True)

        dbg_scroll = ttk.Scrollbar(log_wrap, orient=tk.VERTICAL, style="App.Vertical.TScrollbar")
        dbg_scroll.pack(side=tk.RIGHT, fill=tk.Y)

        self.dbg_text = tk.Text(
            log_wrap,
            bg=BG_INSET,
            fg=TEXT_SECONDARY,
            font=(self._mono_font, 8),
            wrap=tk.WORD,
            relief=tk.FLAT,
            bd=0,
            padx=8,
            pady=8,
            spacing1=1,
            spacing3=2,
            state=tk.DISABLED,
            yscrollcommand=dbg_scroll.set,
        )
        self.dbg_text.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        dbg_scroll.config(command=self.dbg_text.yview)

        for tag_name, fg_col in (
            ("ok", "#6EE7B7"),
            ("warn", "#FCD34D"),
            ("err", "#FCA5A5"),
            ("info", "#93C5FD"),
            ("dim", TEXT_SECONDARY),
        ):
            self.dbg_text.tag_configure(tag_name, foreground=fg_col)

        if "phase" in self._dbg_vars:
            self._dbg_vars["phase"].set(
                "Hazır" if self.engine.mode == "IDLE" else self.engine.sub_state
            )
        if "vitals" in self._dbg_vars:
            self._dbg_vars["vitals"].set(self.engine.stats.stones_text_per_min())
        if "bot_count" in self._dbg_vars:
            self._dbg_vars["bot_count"].set(self.engine.stats.bot_count_text())
        if "system" in self._dbg_vars:
            self._dbg_vars["system"].set(self.engine.get_system_summary())
        existing = self.engine.get_debug_events()
        existing_bot = self.engine.get_bot_debug_events()
        if existing_bot:
            self._write_bot_debug_events(existing_bot)
        if existing:
            self._write_debug_events(existing)

    def _close_debugger(self) -> None:
        self.engine.debugger_open = False
        if self._dbg_win is not None:
            try:
                self._dbg_win.destroy()
            except Exception:
                pass
        self._dbg_win = None
        self._dbg_vars = {}
        self.dbg_text = None
        self.dbg_bot_text = None
        self._last_rendered_dbg_events = []
        self._last_rendered_dbg_bot_events = []

    # =========================================================================
    # Secondary Window 2: Güncelleme (Metin2 Crimson & Gold Theme)
    # =========================================================================

    def _center_popup(self, win: tk.Toplevel, width: int, height: int) -> None:
        try:
            self.root.update_idletasks()
            rx = self.root.winfo_rootx()
            ry = self.root.winfo_rooty()
            rw = self.root.winfo_width()
            rh = self.root.winfo_height()
            px = max(20, rx + (rw - width) // 2)
            py = max(20, ry + (rh - height) // 2)
            win.geometry(f"{width}x{height}+{px}+{py}")
        except Exception:
            win.geometry(f"{width}x{height}")

    def _open_updater(self) -> None:
        """Open (or focus) the theme-matching GitHub update popup and start checking."""
        if self._upd_win is not None and self._upd_win.winfo_exists():
            try:
                self._upd_win.deiconify()
                self._upd_win.lift()
                self._upd_win.focus_force()
            except Exception:
                pass
            if self._upd_state not in ("checking", "downloading", "applying"):
                self._start_update_check()
            return

        win = tk.Toplevel(self.root)
        win.title("DarkLu — Güncelleme")
        win.resizable(False, False)
        win.configure(bg=BG_APP)
        win.transient(self.root)
        win.protocol("WM_DELETE_WINDOW", self._close_updater)
        self._center_popup(win, 468, 260)
        _apply_win11_dark_titlebar(win)
        self._upd_win = win

        upd_panel = NotchedPanel(
            win,
            parent_bg=BG_APP,
            notch_cut=10,
            pad_x=18,
            pad_y=15,
            ornate_corners=True,
        )
        upd_panel.pack(fill=tk.BOTH, expand=True, padx=10, pady=10)
        card = upd_panel.body

        hdr = tk.Frame(card, bg=BG_CARD)
        hdr.pack(fill=tk.X, pady=(0, 10))

        badge = tk.Label(
            hdr,
            text="KONTROL",
            bg=PILL_WATCH_BG,
            fg=PILL_WATCH_FG,
            font=(self._ui_font, 7, "bold"),
            padx=8,
            pady=2,
            highlightthickness=1,
            highlightbackground=BORDER_GOLD_DIM,
        )
        badge.pack(side=tk.LEFT)

        local_ver = load_local_manifest().version
        ver_lbl = tk.Label(
            hdr,
            text=f"Mevcut: v{local_ver}",
            bg=BG_CARD,
            fg=TEXT_GOLD,
            font=(self._mono_font, 8),
        )
        ver_lbl.pack(side=tk.RIGHT)

        title_lbl = tk.Label(
            card,
            text="Güncelleme kontrol ediliyor...",
            bg=BG_CARD,
            fg=TEXT_PRIMARY,
            font=(self._ui_font, 11, "bold"),
            anchor="w",
        )
        title_lbl.pack(fill=tk.X, pady=(0, 4))

        desc_lbl = tk.Label(
            card,
            text="GitHub deposundan en son sürüm bilgisi alınıyor.",
            bg=BG_CARD,
            fg=TEXT_SECONDARY,
            font=(self._ui_font, 9),
            anchor="w",
            justify=tk.LEFT,
            wraplength=386,
        )
        desc_lbl.pack(fill=tk.X, pady=(0, 10))

        notes_box = tk.Frame(
            card,
            bg=BG_INSET,
            padx=10,
            pady=7,
            highlightthickness=1,
            highlightbackground="#332328",
        )
        notes_lbl = tk.Label(
            notes_box,
            text="",
            bg=BG_INSET,
            fg=TEXT_SECONDARY,
            font=(self._ui_font, 8),
            anchor="w",
            justify=tk.LEFT,
            wraplength=362,
        )
        notes_lbl.pack(fill=tk.X)

        bar_frame = tk.Frame(card, bg=BG_CARD)
        bar_canvas = tk.Canvas(
            bar_frame,
            height=9,
            bg=SEG_TRACK_BG,
            highlightthickness=1,
            highlightbackground=BORDER_GOLD_DIM,
        )
        bar_canvas.pack(fill=tk.X)
        self._upd_bar_fill_id = bar_canvas.create_rectangle(0, 0, 0, 9, fill=CRIMSON_TOP, width=0)

        progress_lbl = tk.Label(
            bar_frame,
            text="",
            bg=BG_CARD,
            fg=TEXT_GOLD,
            font=(self._mono_font, 8),
            anchor="e",
        )
        progress_lbl.pack(fill=tk.X, pady=(4, 0))

        btn_row = tk.Frame(card, bg=BG_CARD)
        btn_row.pack(side=tk.BOTTOM, fill=tk.X, pady=(10, 0))

        btn_close = CraftButton(
            btn_row,
            text="Kapat",
            command=self._close_updater,
            style="steel",
            height=32,
            width=96,
            font=(self._ui_font, 9, "bold"),
            cut=6,
            parent_bg=BG_CARD,
            rivets=False,
        )
        btn_close.pack(side=tk.RIGHT)

        btn_action = CraftButton(
            btn_row,
            text="İndir",
            command=self._on_updater_action,
            style="crimson",
            height=32,
            width=110,
            font=(self._ui_font, 9, "bold"),
            cut=6,
            parent_bg=BG_CARD,
            rivets=True,
        )

        self._upd_widgets = {
            "badge": badge,
            "ver_lbl": ver_lbl,
            "title_lbl": title_lbl,
            "desc_lbl": desc_lbl,
            "notes_box": notes_box,
            "notes_lbl": notes_lbl,
            "bar_frame": bar_frame,
            "bar_canvas": bar_canvas,
            "progress_lbl": progress_lbl,
            "btn_close": btn_close,
            "btn_action": btn_action,
        }

        self._start_update_check()

    def _stop_updater_timers(self) -> None:
        if self._upd_anim_after is not None:
            try:
                self.root.after_cancel(self._upd_anim_after)
            except Exception:
                pass
            self._upd_anim_after = None
        if self._upd_poll_after is not None:
            try:
                self.root.after_cancel(self._upd_poll_after)
            except Exception:
                pass
            self._upd_poll_after = None

    def _close_updater(self) -> None:
        if self._upd_state == "applying":
            return
        if self._upd_cancel_event is not None:
            self._upd_cancel_event.set()
            self._upd_cancel_event = None
        self._stop_updater_timers()
        if self._upd_win is not None:
            try:
                self._upd_win.destroy()
            except Exception:
                pass
        self._upd_win = None
        self._upd_widgets = {}
        self._upd_bar_fill_id = None
        self._upd_state = "idle"
        self._upd_info = None

    def _set_updater_bar(self, frac: float, color: str) -> None:
        canvas = self._upd_widgets.get("bar_canvas")
        if not isinstance(canvas, tk.Canvas) or self._upd_bar_fill_id is None:
            return
        w = max(1, canvas.winfo_width() or 380)
        x2 = int(round(max(0.0, min(1.0, frac)) * w))
        canvas.coords(self._upd_bar_fill_id, 0, 0, x2, 11)
        canvas.itemconfigure(self._upd_bar_fill_id, fill=color)

    def _animate_updater_bar(self) -> None:
        self._upd_anim_after = None
        if self._upd_win is None or not self._upd_win.winfo_exists():
            return
        if self._upd_state != "checking":
            return
        canvas = self._upd_widgets.get("bar_canvas")
        if isinstance(canvas, tk.Canvas) and self._upd_bar_fill_id is not None:
            w = max(1, canvas.winfo_width() or 380)
            seg = max(50, int(w * 0.28))
            step = 0.045
            self._upd_anim_pos += step * self._upd_anim_dir
            if self._upd_anim_pos >= 1.0:
                self._upd_anim_pos = 1.0
                self._upd_anim_dir = -1.0
            elif self._upd_anim_pos <= 0.0:
                self._upd_anim_pos = 0.0
                self._upd_anim_dir = 1.0
            x1 = int(round(self._upd_anim_pos * max(1, w - seg)))
            canvas.coords(self._upd_bar_fill_id, x1, 0, x1 + seg, 11)
            canvas.itemconfigure(self._upd_bar_fill_id, fill=BORDER_GOLD)
        self._upd_anim_after = self.root.after(30, self._animate_updater_bar)

    def _set_updater_state(
        self,
        state: str,
        badge_txt: str,
        badge_bg: str,
        badge_fg: str,
        title: str,
        desc: str,
        notes: str = "",
        show_bar: bool = False,
        progress_txt: str = "",
        action_txt: Optional[str] = None,
        close_txt: str = "Kapat",
        close_enabled: bool = True,
    ) -> None:
        if self._upd_win is None or not self._upd_win.winfo_exists():
            return
        self._upd_state = state
        w = self._upd_widgets
        w["badge"].configure(text=badge_txt, bg=badge_bg, fg=badge_fg)  # type: ignore[call-arg]
        w["title_lbl"].configure(text=title)  # type: ignore[call-arg]
        w["desc_lbl"].configure(text=desc)  # type: ignore[call-arg]

        notes_box = w["notes_box"]
        bar_frame = w["bar_frame"]
        notes_box.pack_forget()
        bar_frame.pack_forget()
        if notes:
            w["notes_lbl"].configure(text=notes)  # type: ignore[call-arg]
            notes_box.pack(fill=tk.X, pady=(0, 8))
        if show_bar:
            w["progress_lbl"].configure(text=progress_txt)  # type: ignore[call-arg]
            bar_frame.pack(fill=tk.X, pady=(2, 0))

        btn_action = w["btn_action"]
        if action_txt:
            btn_action.configure(text=action_txt, state=tk.NORMAL)  # type: ignore[call-arg]
            btn_action.pack(side=tk.RIGHT, padx=(0, 8))
        else:
            btn_action.pack_forget()

        btn_close = w["btn_close"]
        btn_close.configure(text=close_txt, state=tk.NORMAL if close_enabled else tk.DISABLED)  # type: ignore[call-arg]

        try:
            self._upd_win.update_idletasks()
            base_w = 468
            base_h = 304 if notes else 256
            target_w = max(base_w, self._upd_win.winfo_reqwidth())
            target_h = max(base_h, self._upd_win.winfo_reqheight() + 8)
            rx = self._upd_win.winfo_x()
            ry = self._upd_win.winfo_y()
            self._upd_win.geometry(f"{target_w}x{target_h}+{rx}+{ry}")
        except Exception:
            pass

    def _clear_updater_queue(self) -> None:
        while True:
            try:
                self._upd_queue.get_nowait()
            except queue.Empty:
                break

    def _start_update_check(self) -> None:
        self._stop_updater_timers()
        self._clear_updater_queue()
        self._upd_info = None
        local_ver = load_local_manifest().version
        if self._upd_widgets:
            self._upd_widgets["ver_lbl"].configure(text=f"Mevcut: v{local_ver}")  # type: ignore[call-arg]
        self._set_updater_state(
            state="checking",
            badge_txt="KONTROL",
            badge_bg=PILL_WATCH_BG,
            badge_fg=PILL_WATCH_FG,
            title="Güncelleme kontrol ediliyor...",
            desc="GitHub deposundan en son sürüm bilgisi alınıyor.",
            show_bar=True,
            progress_txt="",
            action_txt=None,
            close_txt="Kapat",
        )
        self._upd_anim_pos = 0.0
        self._upd_anim_dir = 1.0
        self._animate_updater_bar()

        def _worker() -> None:
            res = check_for_updates()
            self._upd_queue.put(("check_done", res))

        threading.Thread(target=_worker, daemon=True).start()
        self._upd_poll_after = self.root.after(60, self._poll_updater_events)

    def _on_updater_action(self) -> None:
        if self._upd_state == "available" and self._upd_info is not None:
            self._start_update_download(self._upd_info)
        elif self._upd_state == "error":
            self._start_update_check()

    def _start_update_download(self, info: UpdateCheckResult) -> None:
        self._stop_updater_timers()
        self._clear_updater_queue()
        cancel_ev = threading.Event()
        self._upd_cancel_event = cancel_ev
        self._set_updater_state(
            state="downloading",
            badge_txt="İNDİRİLİYOR",
            badge_bg=PILL_WATCH_BG,
            badge_fg=PILL_WATCH_FG,
            title=f"Güncelleme indiriliyor (v{info.remote_version})...",
            desc="Lütfen bekleyin, dosyalar indiriliyor ve doğrulanıyor.",
            show_bar=True,
            progress_txt="%0",
            action_txt=None,
            close_txt="İptal",
        )
        self._set_updater_bar(0.0, CRIMSON_TOP)

        def _progress(downloaded: int, total: int, stage: str) -> None:
            self._upd_queue.put(("progress", downloaded, total, stage))

        def _worker() -> None:
            try:
                temp_dir, stage_dir = download_and_stage_update(
                    info, on_progress=_progress, cancel_event=cancel_ev
                )
                self._upd_queue.put(("download_done", temp_dir, stage_dir, info.deps_changed))
            except InterruptedError:
                self._upd_queue.put(("cancelled",))
            except Exception as exc:
                self._upd_queue.put(("download_error", str(exc)))

        threading.Thread(target=_worker, daemon=True).start()
        self._upd_poll_after = self.root.after(50, self._poll_updater_events)

    def _poll_updater_events(self) -> None:
        self._upd_poll_after = None
        if self._closed or self._upd_win is None or not self._upd_win.winfo_exists():
            return
        keep_polling = self._upd_state in ("checking", "downloading")
        while True:
            try:
                ev = self._upd_queue.get_nowait()
            except queue.Empty:
                break
            kind = ev[0]
            if kind == "check_done":
                res: UpdateCheckResult = ev[1]
                keep_polling = False
                if res.error:
                    self._set_updater_state(
                        state="error",
                        badge_txt="HATA",
                        badge_bg=PILL_ALARM_BG,
                        badge_fg=PILL_ALARM_FG,
                        title="Güncelleme kontrol edilemedi",
                        desc=res.error,
                        action_txt="Tekrar Dene",
                        close_txt="Kapat",
                    )
                elif res.has_update:
                    self._upd_info = res
                    self._set_updater_state(
                        state="available",
                        badge_txt="YENİ SÜRÜM",
                        badge_bg=PILL_RUN_BG,
                        badge_fg=PILL_RUN_FG,
                        title=f"Yeni güncelleme var: v{res.remote_version}",
                        desc=f"Mevcut sürüm v{res.local_version}. İndir'e basınca uygulama kapanıp güncellenecek ve tekrar açılacak.",
                        notes=res.notes[:240] if res.notes else "",
                        action_txt="İndir",
                        close_txt="Kapat",
                    )
                else:
                    self._set_updater_state(
                        state="up_to_date",
                        badge_txt="GÜNCEL",
                        badge_bg=PILL_RUN_BG,
                        badge_fg=PILL_RUN_FG,
                        title="Güncelleme yok",
                        desc=f"En güncel sürümü kullanıyorsunuz (v{res.local_version}).",
                        action_txt=None,
                        close_txt="Kapat",
                    )
            elif kind == "progress":
                _, downloaded, total, stage = ev
                if total > 0:
                    frac = max(0.0, min(1.0, downloaded / total))
                    pct = int(round(frac * 100))
                    if stage != "İndiriliyor...":
                        p_txt = stage
                    elif total >= 1048576:
                        p_txt = f"%{pct}  ({downloaded / 1048576:.1f} / {total / 1048576:.1f} MB)"
                    else:
                        p_txt = f"%{pct}  ({downloaded / 1024:.0f} / {total / 1024:.0f} KB)"
                    self._set_updater_bar(frac, CRIMSON_TOP)
                else:
                    p_txt = f"{stage} ({downloaded / 1024:.0f} KB)"
                    self._set_updater_bar(0.5, BORDER_GOLD)
                if self._upd_widgets:
                    self._upd_widgets["progress_lbl"].configure(text=p_txt)  # type: ignore[call-arg]
            elif kind == "download_done":
                _, temp_dir, stage_dir, deps_changed = ev
                keep_polling = False
                self._upd_cancel_event = None
                self._set_updater_state(
                    state="applying",
                    badge_txt="KURULUYOR",
                    badge_bg=PILL_RUN_BG,
                    badge_fg=PILL_RUN_FG,
                    title="Güncelleme kuruluyor...",
                    desc="Uygulama kapatılıyor, güncelleme uygulanıp tekrar açılacak.",
                    show_bar=True,
                    progress_txt="%100",
                    action_txt=None,
                    close_txt="Bekleyin",
                    close_enabled=False,
                )
                self._set_updater_bar(1.0, CRIMSON_TOP)
                try:
                    launch_apply_and_restart(temp_dir, stage_dir, deps_changed=bool(deps_changed))
                except Exception as exc:
                    self._set_updater_state(
                        state="error",
                        badge_txt="HATA",
                        badge_bg=PILL_ALARM_BG,
                        badge_fg=PILL_ALARM_FG,
                        title="Güncelleme başlatılamadı",
                        desc=str(exc),
                        action_txt="Tekrar Dene",
                        close_txt="Kapat",
                    )
                    return
                self.root.after(250, self._on_close)
                return
            elif kind == "cancelled":
                keep_polling = False
                self._upd_cancel_event = None
                return
            elif kind == "download_error":
                _, err_msg = ev
                keep_polling = False
                self._upd_cancel_event = None
                self._set_updater_state(
                    state="error",
                    badge_txt="HATA",
                    badge_bg=PILL_ALARM_BG,
                    badge_fg=PILL_ALARM_FG,
                    title="Güncelleme indirilemedi",
                    desc=err_msg,
                    action_txt="Tekrar Dene",
                    close_txt="Kapat",
                )

        if keep_polling:
            self._upd_poll_after = self.root.after(50, self._poll_updater_events)

    # =========================================================================
    # Debugger Logging & Preview Rendering
    # =========================================================================

    @staticmethod
    def _classify_debug_tag(line: str) -> str:
        low = line.lower()
        if any(
            k in low
            for k in (
                "bırakıldı",
                "başkası",
                "durduruldu",
                "alarm",
                "yanlış cevap",
                "kapanmadı",
                "anlaşılamadı",
                "bulunamadı",
                "çözülemedi",
                "hata",
                "öne getirilemedi",
            )
        ):
            return "err"
        if any(k in low for k in ("kırıldı", "hasar başladı", "çözüldü")):
            return "ok"
        if any(
            k in low
            for k in ("seçildi", "görüldü", "hedef", "bot kontrol algılandı", "tekrar deneniyor", "temizleniyor")
        ):
            return "warn"
        if any(
            k in low
            for k in (
                "başlatıldı",
                "başladı",
                "yürünüyor",
                "yürüme",
                "tıklanıyor",
                "sürükleniyor",
                "çevriliyor",
                "tuşlara basılıyor",
            )
        ):
            return "info"
        return "dim"

    def _render_log_widget(self, widget: Optional[tk.Text], events: list[str]) -> None:
        if widget is None:
            return
        widget.configure(state=tk.NORMAL)
        widget.delete("1.0", tk.END)
        for line in events:
            widget.insert(tk.END, line + "\n", self._classify_debug_tag(line))
        widget.see(tk.END)
        widget.configure(state=tk.DISABLED)

    def _write_debug_events(self, events: list[str]) -> None:
        if self.dbg_text is None:
            return
        self._last_rendered_dbg_events = list(events)
        self._render_log_widget(self.dbg_text, self._last_rendered_dbg_events)

    def _write_bot_debug_events(self, events: list[str]) -> None:
        if self.dbg_bot_text is None:
            return
        self._last_rendered_dbg_bot_events = list(events)
        self._render_log_widget(self.dbg_bot_text, self._last_rendered_dbg_bot_events)

    def _on_clear_debug(self) -> None:
        self.engine.clear_debug_events()
        self._last_rendered_dbg_events = []
        self._last_rendered_dbg_bot_events = []
        for widget in (self.dbg_text, self.dbg_bot_text):
            if widget is not None:
                widget.configure(state=tk.NORMAL)
                widget.delete("1.0", tk.END)
                widget.configure(state=tk.DISABLED)

    def _on_copy_debug(self) -> None:
        titles = getattr(self, "_dbg_titles", {})
        lines = [f"{titles.get(k, k)}: {v.get()}" for k, v in self._dbg_vars.items()]
        if self._last_rendered_dbg_bot_events:
            lines.append("--- BOT KONTROL GÜNLÜĞÜ ---")
            lines.extend(self._last_rendered_dbg_bot_events)
        if self._last_rendered_dbg_events:
            lines.append("--- OLAYLAR ---")
            lines.extend(self._last_rendered_dbg_events)
        try:
            self.root.clipboard_clear()
            self.root.clipboard_append("\n".join(lines))
        except Exception:
            pass

    def _on_save_diagnostics(self) -> None:
        from .diagnostics import get_real_desktop_dir, save_diagnostics_to_path

        parent_win = self._dbg_win if (self._dbg_win is not None and self._dbg_win.winfo_exists()) else self.root
        chosen = filedialog.asksaveasfilename(
            parent=parent_win,
            title="Tanı Raporunu Kaydet",
            initialdir=str(get_real_desktop_dir()),
            initialfile="DarkLu_Tani.txt",
            defaultextension=".txt",
            filetypes=[("Metin Dosyası", "*.txt"), ("Tüm Dosyalar", "*.*")],
        )
        if not chosen:
            return

        btn = getattr(self, "_btn_save_diag", None)
        if btn is not None:
            btn.set_style("subtle", text="Kaydediliyor...", state=tk.DISABLED)
        target_hwnd = self.engine.target_hwnd
        recent_ev = self.engine.get_debug_events()
        recent_bot_ev = self.engine.get_bot_debug_events()
        eng_state = self.engine.get_diagnostics_snapshot()

        def _worker() -> None:
            try:
                out_path = save_diagnostics_to_path(
                    chosen,
                    target_hwnd=target_hwnd,
                    recent_events=recent_ev,
                    recent_bot_events=recent_bot_ev,
                    engine_state=eng_state,
                )
                err = None
            except Exception as exc:
                out_path = None
                err = str(exc)

            def _done() -> None:
                if btn is not None and btn.winfo_exists():
                    btn.set_style("crimson", text="Tanı Kaydet", state=tk.NORMAL)
                p_win = self._dbg_win if (self._dbg_win is not None and self._dbg_win.winfo_exists()) else self.root
                if err:
                    messagebox.showerror("Tanı Kaydet", f"Tanı dosyası oluşturulamadı:\n{err}", parent=p_win)
                else:
                    messagebox.showinfo(
                        "Tanı Kaydet",
                        f"Sistem ve GPU tanı raporu kaydedildi:\n\n{out_path}\n\nBu dosyayı gönderebilirsiniz.",
                        parent=p_win,
                    )

            try:
                self.root.after(0, _done)
            except Exception:
                pass

        threading.Thread(target=_worker, daemon=True).start()

    def _draw_idle_emblem(self, w: int, h: int) -> None:
        for oid in self._placeholder_emblem_ids:
            self.preview_canvas.delete(oid)
        self._placeholder_emblem_ids.clear()
        cx, cy = w // 2, h // 2 - 46
        # Subtle geometric Metin2-inspired crimson/bronze crest above idle title
        self._placeholder_emblem_ids.append(
            self.preview_canvas.create_polygon(
                cx, cy - 22, cx + 22, cy, cx, cy + 22, cx - 22, cy,
                fill="#170E11", outline=BORDER_GOLD_DIM, width=1,
            )
        )
        self._placeholder_emblem_ids.append(
            self.preview_canvas.create_polygon(
                cx, cy - 13, cx + 13, cy, cx, cy + 13, cx - 13, cy,
                fill=CRIMSON_BOT, outline=BORDER_GOLD, width=1,
            )
        )
        self._placeholder_emblem_ids.append(
            self.preview_canvas.create_line(cx - 88, cy, cx - 30, cy, fill="#332227", width=1)
        )
        self._placeholder_emblem_ids.append(
            self.preview_canvas.create_line(cx + 30, cy, cx + 88, cy, fill="#332227", width=1)
        )

    @staticmethod
    def _ellipsize_px(text: str, font_obj: tkfont.Font, max_px: int) -> str:
        if max_px <= 24 or not text or font_obj.measure(text) <= max_px:
            return text
        ell_w = font_obj.measure("…")
        target = max(8, max_px - ell_w)
        lo, hi = 1, len(text)
        while lo < hi:
            mid = (lo + hi + 1) // 2
            if font_obj.measure(text[:mid]) <= target:
                lo = mid
            else:
                hi = mid - 1
        return text[:lo].rstrip() + "…"

    def _on_outer_configure(self, event) -> None:
        w, h = int(event.width), int(event.height)
        if w < 400 or h < 300 or (w, h) == self._last_root_size:
            return
        self._last_root_size = (w, h)
        if self._layout_after is not None:
            try:
                self.root.after_cancel(self._layout_after)
            except Exception:
                pass
        # Debounce structural right-column width & spacing adjustments so dragging stays silky smooth
        self._layout_after = self.root.after(85, self._apply_responsive_layout)

    def _apply_responsive_layout(self) -> None:
        self._layout_after = None
        if self._closed:
            return
        w = max(1010, self.root.winfo_width())
        h = max(708, self.root.winfo_height())

        # Scale right column cleanly on wide/maximized screens while preserving 1128px default (360px)
        target_rw = 360 if w <= 1220 else min(416, max(360, int(w * 0.285)))
        if abs(target_rw - self._cur_right_w) >= 8:
            self._cur_right_w = target_rw
            self._body_frame.columnconfigure(1, minsize=target_rw)
            self._right_col.configure(width=target_rw)

        # Gently relax vertical card rhythm on tall screens without detaching KONTROL from Mode card
        target_gap = 9 if h < 800 else (11 if h < 900 else 13)
        if target_gap != self._cur_card_gap:
            self._cur_card_gap = target_gap
            self._win_panel.grid_configure(pady=(0, target_gap))
            self._mode_panel.grid_configure(pady=(0, target_gap + 1))
            extra_h = 2 * (target_gap - 9)
            self._right_col.configure(height=self._right_base_h + extra_h)

        self._refresh_responsive_texts()

    def _on_status_deck_configure(self, event=None) -> None:
        w = int(event.width) if event is not None else self.status_deck.winfo_width()
        if w < 200 or abs(w - self._cur_deck_w) < 8:
            return
        self._cur_deck_w = w
        self._refresh_responsive_texts()

    def _on_state_cell_configure(self, event=None) -> None:
        if self._closed:
            return
        self._refresh_responsive_texts()

    def _refresh_responsive_texts(self) -> None:
        # Pixel-accurate truncation using actual rendered font metrics (zero clipping at any DPI/width)
        state_w = 0
        if self._state_cell is not None:
            try:
                state_w = int(self._state_cell.winfo_width())
            except Exception:
                state_w = 0
        if state_w < 80:
            state_w = max(120, self._cur_deck_w - 415)
        self._t_state_var.set(self._ellipsize_px(self._raw_state_text, self._state_font_obj, state_w - 20))

        banner_w = 0
        try:
            bf_w = int(self.banner_frame.winfo_width())
            pill_w = int(self.mode_pill.winfo_width())
            if bf_w > 180 and pill_w > 20:
                banner_w = bf_w - pill_w - 58
        except Exception:
            banner_w = 0
        if banner_w < 120:
            banner_w = max(240, self._cur_deck_w - 175)
        self.banner_label.configure(
            text=self._ellipsize_px(self._raw_banner_text, self._banner_font_obj, banner_w)
        )

    def _recenter_placeholder(self, event=None) -> None:
        w = max(1, int(event.width) if event is not None else self.preview_canvas.winfo_width())
        h = max(1, int(event.height) if event is not None else self.preview_canvas.winfo_height())
        if self._photo is None and self._placeholder_id is not None:
            self._draw_idle_emblem(w, h)
            if self._placeholder_title_id is not None:
                self.preview_canvas.coords(self._placeholder_title_id, w // 2, h // 2 + 4)
            self.preview_canvas.coords(self._placeholder_id, w // 2, h // 2 + 32)
            self.preview_canvas.itemconfigure(self._placeholder_id, width=max(240, w - 48))
        elif self._last_preview_pil is not None and self._canvas_img_id is not None and w > 40 and h > 40:
            # Instant 0ms recenter during active drag; throttle fast preview resize + HQ settle
            self.preview_canvas.coords(self._canvas_img_id, w // 2, h // 2)
            if self._preview_resize_fast_after is None:
                self._preview_resize_fast_after = self.root.after(28, self._flush_fast_preview_resize)
            if self._preview_resize_hq_after is not None:
                try:
                    self.root.after_cancel(self._preview_resize_hq_after)
                except Exception:
                    pass
            self._preview_resize_hq_after = self.root.after(130, self._flush_hq_preview_resize)

    def _flush_fast_preview_resize(self) -> None:
        self._preview_resize_fast_after = None
        if self._closed or self._last_preview_pil is None:
            return
        cw = self.preview_canvas.winfo_width()
        ch = self.preview_canvas.winfo_height()
        if cw > 40 and ch > 40:
            self._draw_preview_pil(self._last_preview_pil, cw, ch, resample=Image.Resampling.NEAREST)

    def _flush_hq_preview_resize(self) -> None:
        self._preview_resize_hq_after = None
        if self._closed or self._last_preview_pil is None:
            return
        cw = self.preview_canvas.winfo_width()
        ch = self.preview_canvas.winfo_height()
        if cw > 40 and ch > 40:
            self._draw_preview_pil(self._last_preview_pil, cw, ch, resample=Image.Resampling.BILINEAR)

    def _draw_preview_pil(
        self,
        img: Image.Image,
        cw: int,
        ch: int,
        resample: Image.Resampling = Image.Resampling.BILINEAR,
    ) -> None:
        scale = min(cw / max(1, img.width), ch / max(1, img.height))
        nw, nh = max(1, int(img.width * scale)), max(1, int(img.height * scale))
        if abs(img.width - nw) <= 2 and abs(img.height - nh) <= 2:
            fitted = img
        else:
            fitted = img.resize((nw, nh), resample)
        self._photo = ImageTk.PhotoImage(fitted)
        if self._canvas_img_id is None:
            self.preview_canvas.delete("all")
            self._placeholder_emblem_ids.clear()
            self._placeholder_id = None
            self._placeholder_title_id = None
            self._canvas_img_id = self.preview_canvas.create_image(
                cw // 2, ch // 2, anchor=tk.CENTER, image=self._photo
            )
        else:
            self.preview_canvas.coords(self._canvas_img_id, cw // 2, ch // 2)
            self.preview_canvas.itemconfigure(self._canvas_img_id, image=self._photo)

    # =========================================================================
    # Config & Control Handlers
    # =========================================================================

    def _current_map_profile(self) -> str:
        cur = str(getattr(self.config, "map_profile", "sohan") or "sohan").strip().lower()
        return cur if cur in ALLOWED_MAP_PROFILES else "sohan"

    def _on_select_map_profile(self, prof_key: str) -> None:
        if prof_key not in ALLOWED_MAP_PROFILES:
            return
        if hasattr(self, "engine") and self.engine is not None:
            self.engine.set_map_profile(prof_key, save=self._persist_config)
        else:
            self.config.map_profile = prof_key
            self.config.active_models = models_for_map_profile(prof_key)
            if self._persist_config:
                try:
                    self.config.save()
                except Exception:
                    pass
        if hasattr(self, "map_seg"):
            self.map_seg.set_selected(prof_key)

    def _current_max_distance_int(self) -> int:
        cur = int(round(float(getattr(self.config, "max_metin_distance_m", 20.0))))
        return cur if cur in ALLOWED_MAX_DISTANCES else 20

    def _on_select_max_distance(self, dist_m: int) -> None:
        if dist_m not in ALLOWED_MAX_DISTANCES:
            return
        new_val = float(dist_m)
        prev_val = float(getattr(self.config, "max_metin_distance_m", 20.0))
        self.config.max_metin_distance_m = new_val
        if hasattr(self, "engine") and self.engine is not None:
            self.engine.config.max_metin_distance_m = new_val
            if abs(new_val - prev_val) > 0.1:
                self.engine._dbg(f"Menzil sınırı: {dist_m}m")
        if hasattr(self, "dist_seg"):
            self.dist_seg.set_selected(dist_m)
        if self._persist_config:
            try:
                self.config.save()
            except Exception:
                pass

    @staticmethod
    def _fmt_num(val: float) -> str:
        f = float(val)
        return str(int(round(f))) if abs(f - round(f)) < 1e-6 else f"{f:g}"

    def _make_num_entry(
        self,
        parent: tk.Widget,
        var: tk.StringVar,
        width: int = 4,
        allow_decimal: bool = False,
    ) -> tk.Entry:
        def _validate_num(proposed: str) -> bool:
            if proposed == "":
                return True
            if allow_decimal:
                if proposed.count(".") + proposed.count(",") > 1:
                    return False
                return all(ch in "0123456789.," for ch in proposed)
            return all("0" <= ch <= "9" for ch in proposed)

        ent = tk.Entry(
            parent,
            textvariable=var,
            width=width,
            bg=SEG_TRACK_BG,
            fg=TEXT_GOLD,
            insertbackground=BORDER_GOLD_HI,
            disabledbackground=BG_INSET,
            disabledforeground=TEXT_MUTED,
            font=(self._mono_font, 8, "bold"),
            justify=tk.CENTER,
            relief=tk.FLAT,
            bd=0,
            highlightthickness=1,
            highlightbackground="#4A362C",
            highlightcolor=BORDER_GOLD,
            validate="key",
        )
        ent.configure(validatecommand=(ent.register(_validate_num), "%P"))
        return ent

    def _bind_num_entry(
        self,
        entry: tk.Entry,
        var: tk.StringVar,
        cfg_attr: str,
        min_val: float,
        max_val: float,
        dbg_label: str = "",
        unit: str = "",
        on_change=None,
    ) -> None:
        def _apply(normalize: bool) -> None:
            raw = var.get().strip().replace(",", ".")
            if not raw:
                if normalize:
                    cur = float(getattr(self.config, cfg_attr, min_val))
                    var.set(self._fmt_num(cur))
                    if on_change is not None:
                        on_change(cur)
                return
            try:
                parsed = float(raw)
            except ValueError:
                if normalize:
                    cur = float(getattr(self.config, cfg_attr, min_val))
                    var.set(self._fmt_num(cur))
                    if on_change is not None:
                        on_change(cur)
                return
            clamped = max(min_val, min(max_val, parsed))
            prev = float(getattr(self.config, cfg_attr, clamped))
            setattr(self.config, cfg_attr, clamped)
            if hasattr(self, "engine") and self.engine is not None:
                setattr(self.engine.config, cfg_attr, clamped)
                if normalize and abs(clamped - prev) > 1e-3:
                    label = dbg_label or cfg_attr
                    self.engine._dbg(f"{label}: {self._fmt_num(clamped)}{unit}")
            if on_change is not None:
                on_change(clamped)
            if normalize:
                var.set(self._fmt_num(clamped))
            if self._persist_config:
                try:
                    self.config.save()
                except Exception:
                    pass

        entry.bind("<KeyRelease>", lambda _e: _apply(normalize=False))
        entry.bind("<FocusOut>", lambda _e: _apply(normalize=True))
        entry.bind("<Return>", lambda _e: (_apply(normalize=True), self.root.focus_set()))

    def _open_about(self) -> None:
        """Open a clean, theme-matched Hakkında window explaining every UI control in simple Turkish."""
        if self._about_win is not None and self._about_win.winfo_exists():
            try:
                self._about_win.deiconify()
                self._about_win.lift()
                self._about_win.focus_force()
            except Exception:
                pass
            return

        win = tk.Toplevel(self.root)
        win.title("DarkLu — Hakkında")
        win.geometry("500x610")
        win.minsize(430, 480)
        win.configure(bg=BG_APP)
        win.protocol("WM_DELETE_WINDOW", self._close_about)
        _apply_win11_dark_titlebar(win)
        self._about_win = win

        panel = NotchedPanel(
            win, parent_bg=BG_APP, notch_cut=10, pad_x=14, pad_y=12, ornate_corners=True
        )
        panel.pack(fill=tk.BOTH, expand=True, padx=10, pady=10)
        col = panel.body

        hdr = tk.Frame(col, bg=BG_CARD)
        hdr.pack(fill=tk.X, pady=(0, 8))
        tk.Label(
            hdr,
            text=f"DARKLU  v{load_local_manifest().version}  —  KULLANIM REHBERİ",
            bg=BG_CARD,
            fg=TEXT_GOLD,
            font=(self._display_font, 10, "bold"),
            anchor="w",
        ).pack(side=tk.LEFT)

        txt_wrap = tk.Frame(
            col, bg=BG_INSET, highlightthickness=1, highlightbackground="#332328"
        )
        txt_wrap.pack(fill=tk.BOTH, expand=True, pady=(0, 10))
        scr = ttk.Scrollbar(txt_wrap, orient=tk.VERTICAL, style="App.Vertical.TScrollbar")
        scr.pack(side=tk.RIGHT, fill=tk.Y)

        box = tk.Text(
            txt_wrap,
            bg=BG_INSET,
            fg=TEXT_SECONDARY,
            font=(self._ui_font, 9),
            wrap=tk.WORD,
            relief=tk.FLAT,
            bd=0,
            padx=12,
            pady=10,
            spacing1=2,
            spacing3=4,
            yscrollcommand=scr.set,
        )
        box.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scr.config(command=box.yview)
        box.tag_configure("h", foreground=TEXT_GOLD, font=(self._ui_font, 9, "bold"))
        box.tag_configure("k", foreground=TEXT_PRIMARY, font=(self._ui_font, 9, "bold"))
        box.tag_configure("d", foreground=TEXT_SECONDARY, font=(self._ui_font, 9))

        sections = [
            ("OYUN PENCERESİ\n", "h"),
            ("• Pencere Kutusu: ", "k"),
            ("Açık olan Alfa2 oyun penceresini buradan seçersin.\n", "d"),
            ("• Yenile: ", "k"),
            ("Oyunu sonradan açtıysan listeyi yeniler.\n\n", "d"),
            ("METİN TAŞI MODU AYARLARI\n", "h"),
            ("• Harita: ", "k"),
            ("Hangi haritadaysan onu seç. Sohan seçersen buz ve kar yaratıklarını metin sanmaz. Kızıl Orman seçersen orman modelini de açar. Diğer yerlerde Genel seç.\n", "d"),
            ("• Menzil Sınırı (20m / 25m / 30m): ", "k"),
            ("Seçtiğin metreden daha uzaktaki metinlere hiç gitmez. Ağaç veya duvar çoksa 20m veya 25m daha iyidir.\n", "d"),
            ("• Vazgeçme (sn / %97 HP): ", "k"),
            ("Metine gidip yazdığın saniye boyunca canını %97'nin altına düşüremezse (örnek: takıldı veya vuramıyor) o metinden vazgeçer ve üstteki can barını kapatır.\n", "d"),
            ("• Terk Manevrası (açı° + sn): ", "k"),
            ("Metinden vazgeçtikten sonra kamerayı yazdığın açı kadar döndürür ve yazdığın saniye kadar ileri yürüyüp yeni bölgeye geçer.\n", "d"),
            ("• Metin Taraması (12 × açı° + sn): ", "k"),
            ("Ekranda metin görmüyorsa sabit 12 adım boyunca kamerayı yazdığın açı kadar çevirerek etrafa bakar (örnek: 30° girersen toplam 360° tam tur döner). Yine bulamazsa ileri yürüyüp tekrar arar.\n\n", "d"),
            ("KONTROL BUTONLARI VE TUŞLAR\n", "h"),
            ("• Başlat / Durdur (Num7 / Num8): ", "k"),
            ("Botu başlatır veya durdurur. NumLock açık olmalıdır.\n", "d"),
            ("• Önizleme (Num9): ", "k"),
            ("Fare ve klavyeye hiç dokunmadan botun metinleri nasıl gördüğünü ekranda izletir.\n", "d"),
            ("• Alarm Sesi: ", "k"),
            ("İşaretliyse bot kontrolü çözülemediğinde sesli alarm çalar. İşareti kaldırırsan hiç ses çalmaz.\n", "d"),
            ("• Sustur (Num4): ", "k"),
            ("O an çalan alarm sesini susturur. Doğrulamayı elle kapatınca bot kendisi devam eder.\n", "d"),
            ("• Test: ", "k"),
            ("Alarm sesini denemek için kısa bir ses çalar.\n", "d"),
            ("• Debugger: ", "k"),
            ("Botun ne yaptığını, neden bıraktığını, FPS, koordinat ve son 3 saatlik olay/bot kontrol günlüklerini gösterir. İçindeki Tanı Kaydet butonu sorun incelemek için rapor dosyası kaydeder.\n", "d"),
            ("• Güncelle: ", "k"),
            ("Yeni sürüm var mı bakar; varsa indirip uygulamayı kapatır, kurar ve yeniden açar. Ayarların silinmez.\n\n", "d"),
            ("BİLGİ ŞERİDİ\n", "h"),
            ("• Durum / Süre / Kırılan Taş / Konum / FPS: ", "k"),
            ("Metin keserken geçen süre Durum kutusunda canlı görünür. Başka bir pencereye tıklarsan bot durmaz; oyuna geri dönünce kaldığı yerden devam eder.\n", "d"),
        ]
        for txt_part, tag in sections:
            box.insert(tk.END, txt_part, tag)
        box.configure(state=tk.DISABLED)

        CraftButton(
            col,
            text="Kapat",
            command=self._close_about,
            style="steel",
            height=30,
            width=110,
            font=(self._ui_font, 8, "bold"),
            cut=6,
            parent_bg=BG_CARD,
            rivets=False,
        ).pack(side=tk.RIGHT)

    def _close_about(self) -> None:
        if self._about_win is not None:
            try:
                self._about_win.destroy()
            except Exception:
                pass
        self._about_win = None

    def _close_window_popup(self) -> None:
        if self._win_popup is not None:
            try:
                self._win_popup.destroy()
            except Exception:
                pass
        self._win_popup = None

    def _toggle_window_popup(self) -> None:
        if self._win_popup is not None and self._win_popup.winfo_exists():
            self._close_window_popup()
            return
        self._refresh_windows(initial=False)
        if not self._win_labels:
            self.window_var.set("Alfa2 penceresi bulunamadı")
            return

        pop = tk.Toplevel(self.root)
        pop.overrideredirect(True)
        pop.configure(bg=BORDER_GOLD_DIM, padx=1, pady=1)
        pop.attributes("-topmost", True)
        self._win_popup = pop

        body = tk.Frame(pop, bg=BG_INSET, padx=2, pady=2)
        body.pack(fill=tk.BOTH, expand=True)

        for idx, lbl in enumerate(self._win_labels):
            is_sel = idx == self._win_selected_idx
            base_bg = "#3A161D" if is_sel else BG_INSET
            base_fg = TEXT_GOLD if is_sel else TEXT_PRIMARY
            row_lbl = tk.Label(
                body,
                text=lbl,
                bg=base_bg,
                fg=base_fg,
                font=(self._ui_font, 9, "bold" if is_sel else "normal"),
                anchor="w",
                padx=10,
                pady=6,
                cursor="hand2",
            )
            row_lbl.pack(fill=tk.X)
            row_lbl.bind("<Enter>", lambda _e, w=row_lbl: w.configure(bg=CRIMSON_TOP, fg="#FFF8ED"))
            row_lbl.bind(
                "<Leave>",
                lambda _e, w=row_lbl, b=base_bg, f=base_fg: w.configure(bg=b, fg=f),
            )
            row_lbl.bind("<Button-1>", lambda _e, i=idx: self._pick_window_index(i))

        self.win_pick_frame.update_idletasks()
        px = self.win_pick_frame.winfo_rootx()
        py = self.win_pick_frame.winfo_rooty() + self.win_pick_frame.winfo_height() + 2
        pw = max(240, self.win_pick_frame.winfo_width())
        row_h = 30
        ph = min(220, max(36, len(self._win_labels) * row_h + 6))
        pop.geometry(f"{pw}x{ph}+{px}+{py}")
        pop.bind("<Escape>", lambda _e: self._close_window_popup())
        pop.bind("<FocusOut>", lambda _e: self.root.after(80, self._check_close_window_popup))
        pop.focus_force()

    def _check_close_window_popup(self) -> None:
        if self._win_popup is None or not self._win_popup.winfo_exists():
            return
        try:
            focused = self.root.focus_displayof()
            if focused is None or str(focused).startswith(str(self._win_popup)):
                return
        except Exception:
            pass
        self._close_window_popup()

    def _pick_window_index(self, idx: int) -> None:
        if 0 <= idx < len(self._win_labels):
            self._win_selected_idx = idx
            self.window_var.set(self._win_labels[idx])
            self._on_window_selected()
        self._close_window_popup()

    def _update_alarm_controls(self) -> None:
        if hasattr(self, "chk_alarm_sound"):
            self.chk_alarm_sound.set_checked(bool(self.config.alarm_sound_enabled))
        if not hasattr(self, "btn_alarm_mute"):
            return
        if self.engine.guard.is_alarm_ringing:
            self.btn_alarm_mute.set_style("alarm", text="Farkettim (Num4)")
        elif self.engine.mode == "PAUSED_ALARM":
            self.btn_alarm_mute.set_style("amber", text="Susturuldu")
        elif self.engine.guard.triggered:
            self.btn_alarm_mute.set_style("alarm", text="Farkettim (Num4)")
        else:
            self.btn_alarm_mute.set_style("subtle", text="Sustur (Num4)")

    def _on_alarm_sound_checkbox(self, enabled: bool) -> None:
        self.config.alarm_sound_enabled = bool(enabled)
        if self._persist_config:
            try:
                self.config.save()
            except Exception:
                pass
        if not enabled and self.engine.guard.is_alarm_ringing:
            self.engine.guard.mute_sound_only()
        self._update_alarm_controls()

    def _refresh_windows(self, initial: bool = False) -> None:
        all_wins = list_open_windows(exclude_hwnd=self._gui_root_hwnd())
        # Strictly list ONLY windows whose title contains 'alfa' (case-insensitive)
        self._windows = [w for w in all_wins if "alfa" in w.title.lower()]
        labels = [f"{w.title[:40]} ({w.width}x{w.height})" for w in self._windows]
        self._win_labels = labels
        if not labels:
            self._win_selected_idx = -1
            self.window_var.set("Alfa2 penceresi bulunamadı")
            self.engine.set_target_hwnd(None)
            return

        chosen_idx = choose_best_window_index(self._windows, self.config.window_title_hint or "Alfa2")
        if initial or self.window_var.get() not in labels:
            self._win_selected_idx = chosen_idx
            self.window_var.set(labels[chosen_idx])
            self._on_window_selected()
        else:
            self._win_selected_idx = labels.index(self.window_var.get())

    def _on_window_selected(self) -> None:
        idx = self._win_selected_idx
        if 0 <= idx < len(self._windows):
            win = self._windows[idx]
            self.engine.set_target_hwnd(win.hwnd)

    def _update_transport_buttons(self, mode: str) -> None:
        if hasattr(self, "btn_farm_toggle"):
            if mode == "FARMING":
                self.btn_farm_toggle.set_style("stop", text="■  Durdur (Num8)")
            else:
                self.btn_farm_toggle.set_style("crimson", text="▶  Başlat (Num7)")
        if hasattr(self, "btn_watch"):
            if mode == "WATCH_ONLY":
                self.btn_watch.set_style("amber", text="■  Önizlemeyi Kapat")
            else:
                self.btn_watch.set_style("steel", text="◆  Önizleme (Num9)")

    def _on_start(self) -> None:
        if (
            self._win_selected_idx < 0
            or self.engine.target_hwnd is None
            or self.engine.target_hwnd == self._gui_root_hwnd()
        ):
            self._refresh_windows(initial=True)
        self._on_window_selected()
        self.engine.start_farming(bring_front=True)
        self._update_transport_buttons(self.engine.mode)

    def _on_stop(self, reason: Optional[str] = None) -> None:
        if reason:
            self.engine.stop(reason=reason)
        else:
            self.engine.stop()
        self._update_transport_buttons(self.engine.mode)

    def _on_toggle_farm(self) -> None:
        if self.engine.mode == "FARMING":
            self._on_stop()
        else:
            self._on_start()

    def _on_watch(self) -> None:
        if (
            self._win_selected_idx < 0
            or self.engine.target_hwnd is None
            or self.engine.target_hwnd == self._gui_root_hwnd()
        ):
            self._refresh_windows(initial=True)
        self._on_window_selected()
        self.engine.start_watch_only()
        self._update_transport_buttons(self.engine.mode)

    def _on_toggle_watch(self) -> None:
        if self.engine.mode == "WATCH_ONLY":
            self._on_stop(reason="Önizleme durduruldu (Num9 ile tekrar başlatabilirsiniz).")
        else:
            self._on_watch()

    def _on_silence_alarm(self) -> None:
        self.engine.silence_alarm()
        self._last_banner_key = ("", "", False)
        self._update_banner(self.engine.mode, self.engine.sub_state)
        self._update_alarm_controls()

    def _on_test_alarm(self) -> None:
        self.engine.guard.play_test_beep()

    # =========================================================================
    # Snapshot Polling, Live Status Deck & Hotkeys
    # =========================================================================

    def _enqueue_snapshot(self, snap: EngineSnapshot) -> None:
        try:
            self._snap_queue.put_nowait(snap)
        except queue.Full:
            try:
                self._snap_queue.get_nowait()
            except queue.Empty:
                pass
            try:
                self._snap_queue.put_nowait(snap)
            except queue.Full:
                pass

    def _is_occluded_by_game(self) -> bool:
        """Return True if our GUI window is completely covered behind the active foreground game window."""
        if self.engine.mode != "FARMING":
            return False
        target_hwnd = self.engine.target_hwnd
        gui_hwnd = self._gui_root_hwnd()
        if not target_hwnd or not gui_hwnd or not is_window_foreground(target_hwnd):
            return False
        try:
            gr = wintypes.RECT()
            tr = wintypes.RECT()
            if not _user32.GetWindowRect(gui_hwnd, ctypes.byref(gr)):
                return False
            if not _user32.GetWindowRect(target_hwnd, ctypes.byref(tr)):
                return False
            return gr.left >= tr.left and gr.top >= tr.top and gr.right <= tr.right and gr.bottom <= tr.bottom
        except Exception:
            return False

    def _poll_ui(self) -> None:
        if self._closed:
            return
        try:
            is_visible = (self.root.state() != "iconic") and not self._is_occluded_by_game()
            self.engine.preview_needed = is_visible
            if is_visible:
                cw = self.preview_canvas.winfo_width()
                ch = self.preview_canvas.winfo_height()
                if cw >= 160 and ch >= 90:
                    self.engine.preview_fit_aspect = True
                    self.engine.preview_size = (min(1280, cw), min(720, ch))
        except Exception:
            pass

        latest: Optional[EngineSnapshot] = None
        while True:
            try:
                latest = self._snap_queue.get_nowait()
            except queue.Empty:
                break

        if latest is not None:
            self._render_snapshot(latest)
        elif self.engine.guard.triggered or self.engine.mode == "PAUSED_ALARM":
            self._update_banner("PAUSED_ALARM", self.engine.guard.trigger_reason or "Uyarı algılandı!")
        else:
            qa_live = getattr(self.engine.guard, "qa_active_status", "")
            if qa_live:
                self._update_banner("QA_SOLVING", qa_live)
            elif self._last_banner_key and self._last_banner_key[0] == "QA_SOLVING":
                self._update_banner(self.engine.mode, self.engine.sub_state)

        # Keep Bot Control Log, Bot Counter & System summary live even while idle/QA
        if self._dbg_win is not None and self._dbg_win.winfo_exists():
            if "bot_count" in self._dbg_vars:
                bc_txt = self.engine.stats.bot_count_text()
                if self._dbg_vars["bot_count"].get() != bc_txt:
                    self._dbg_vars["bot_count"].set(bc_txt)
            if "system" in self._dbg_vars:
                sys_txt = self.engine.get_system_summary()
                if self._dbg_vars["system"].get() != sys_txt:
                    self._dbg_vars["system"].set(sys_txt)
            live_bot_ev = self.engine.get_bot_debug_events()
            if live_bot_ev != self._last_rendered_dbg_bot_events:
                self._write_bot_debug_events(live_bot_ev)

        self.root.after(60, self._poll_ui)

    def _update_banner(self, mode: str, detail: str) -> None:
        if mode == "PAUSED_ALARM":
            ringing = self.engine.guard.is_alarm_ringing
            if ringing:
                self._alarm_blink = not self._alarm_blink
                bg = BANNER_ALARM_BG if self._alarm_blink else BANNER_ALARM_DIM
                msg = f"{detail[:58]}  —  Sustur: Num4"
                pill_txt = "ALARM"
            else:
                self._alarm_blink = False
                bg = BANNER_ALARM_DIM
                msg = "Ses susturuldu — elle tamamlayınca otomatik devam eder (İptal: Num8)"
                pill_txt = "BEKLİYOR"
            key = (mode, msg, ringing, self._alarm_blink)
            if key == self._last_banner_key:
                return
            self._last_banner_key = key
            self.banner_frame.configure(bg=bg, highlightbackground="#E06666")
            self.status_dot.configure(bg=bg)
            self.status_dot.itemconfigure(self._status_dot_oval, fill=DOT_ALARM)
            self.status_dot.itemconfigure(self._status_dot_ring, outline="#FCA5A5")
            self.mode_pill.configure(
                text=pill_txt, bg=PILL_ALARM_BG, fg=PILL_ALARM_FG, highlightbackground="#B9383E"
            )
            self._raw_banner_text = msg
            self.banner_label.configure(bg=bg, fg="#FFF5F5")
            self._refresh_responsive_texts()
            self._update_transport_buttons(mode)
            self._update_alarm_controls()
            return

        key = (mode, detail, self.config.alarm_sound_enabled)
        if key == self._last_banner_key:
            return
        self._last_banner_key = key

        if mode == "QA_SOLVING":
            self.banner_frame.configure(bg=BANNER_QA_BG, highlightbackground=BORDER_GOLD)
            self.status_dot.configure(bg=BANNER_QA_BG)
            self.status_dot.itemconfigure(self._status_dot_oval, fill=DOT_QA)
            self.status_dot.itemconfigure(self._status_dot_ring, outline=BORDER_GOLD_HI)
            self.mode_pill.configure(
                text="BOT ÇÖZÜLÜYOR", bg=PILL_QA_BG, fg=PILL_QA_FG, highlightbackground=BORDER_GOLD
            )
            self._raw_banner_text = detail
            self.banner_label.configure(bg=BANNER_QA_BG, fg="#FEF3C7")
        elif mode == "FARMING":
            self.banner_frame.configure(bg=BG_INSET, highlightbackground="#254C3A")
            self.status_dot.configure(bg=BG_INSET)
            self.status_dot.itemconfigure(self._status_dot_oval, fill=DOT_RUN)
            self.status_dot.itemconfigure(self._status_dot_ring, outline="#2A7B56")
            self.mode_pill.configure(
                text="ÇALIŞIYOR", bg=PILL_RUN_BG, fg=PILL_RUN_FG, highlightbackground="#245C42"
            )
            self._raw_banner_text = detail
            self.banner_label.configure(bg=BG_INSET, fg=TEXT_PRIMARY)
        elif mode == "WATCH_ONLY":
            self.banner_frame.configure(bg=BG_INSET, highlightbackground=BORDER_GOLD_DIM)
            self.status_dot.configure(bg=BG_INSET)
            self.status_dot.itemconfigure(self._status_dot_oval, fill=DOT_WATCH)
            self.status_dot.itemconfigure(self._status_dot_ring, outline=BORDER_GOLD)
            self.mode_pill.configure(
                text="ÖNİZLEME", bg=PILL_WATCH_BG, fg=PILL_WATCH_FG, highlightbackground=BORDER_GOLD_DIM
            )
            self._raw_banner_text = detail
            self.banner_label.configure(bg=BG_INSET, fg=TEXT_PRIMARY)
        else:
            self.banner_frame.configure(bg=BG_INSET, highlightbackground="#332328")
            self.status_dot.configure(bg=BG_INSET)
            self.status_dot.itemconfigure(self._status_dot_oval, fill=DOT_IDLE)
            self.status_dot.itemconfigure(self._status_dot_ring, outline=BORDER_GOLD_DIM)
            self.mode_pill.configure(
                text="HAZIR", bg=PILL_IDLE_BG, fg=PILL_IDLE_FG, highlightbackground="#3D2C31"
            )
            self._raw_banner_text = (
                "Sistem hazır — pencere seçip Başlat (Num7) veya Önizleme (Num9) ile devam edin"
            )
            self.banner_label.configure(bg=BG_INSET, fg=TEXT_SECONDARY)
        self._refresh_responsive_texts()
        self._update_transport_buttons(self.engine.mode if mode == "QA_SOLVING" else mode)
        self._update_alarm_controls()

    def _render_snapshot(self, snap: EngineSnapshot) -> None:
        qa_live = getattr(self.engine.guard, "qa_active_status", "")
        if snap.alarm_triggered:
            mode = "PAUSED_ALARM"
            detail = snap.alarm_reason
        elif qa_live:
            mode = "QA_SOLVING"
            detail = qa_live
        else:
            mode = snap.mode
            detail = snap.sub_state
        self._update_banner(mode, detail)

        coord_str = f"{snap.player_coords[0]}, {snap.player_coords[1]}" if snap.player_coords else "—"
        fps_str = f"{snap.fps:.1f}" if snap.fps > 0 else "—"
        elapsed_str = self.engine.stats.elapsed_hhmm()
        stones_str = self.engine.stats.stones_text_per_min()
        self._raw_state_text = snap.sub_state
        self._refresh_responsive_texts()
        self._t_elapsed_var.set(elapsed_str)
        self._t_stones_var.set(stones_str)
        self._t_coord_var.set(coord_str)
        self._t_fps_var.set(fps_str)
        self.telemetry_var.set(
            f"Durum: {snap.sub_state}  •  Süre: {elapsed_str}  •  Kırılan: {stones_str}  •  Konum: {coord_str}  •  FPS: {fps_str}"
        )

        # Update separate Live Debugger popup ONLY while it is open
        if self._dbg_win is not None and self._dbg_win.winfo_exists():
            if snap.debug_info:
                for k, var in self._dbg_vars.items():
                    if k in snap.debug_info:
                        var.set(snap.debug_info[k])
            if snap.debug_bot_events != self._last_rendered_dbg_bot_events:
                self._write_bot_debug_events(snap.debug_bot_events)
            if snap.debug_events != self._last_rendered_dbg_events:
                self._write_debug_events(snap.debug_events)

        if snap.annotated_bgr is not None and snap.annotated_bgr.size > 0:
            cw = max(160, self.preview_canvas.winfo_width() or 640)
            ch = max(90, self.preview_canvas.winfo_height() or 360)
            rgb = cv2.cvtColor(snap.annotated_bgr, cv2.COLOR_BGR2RGB)
            img = Image.fromarray(rgb)
            self._last_preview_pil = img
            self._draw_preview_pil(img, cw, ch)

    def _poll_hotkeys(self) -> None:
        if self._closed:
            return
        if not has_modifier_pressed():
            start_now = is_key_pressed(self.config.hotkey_start_resume)
            stop_now = is_key_pressed(self.config.hotkey_pause_stop)
            silence_key = getattr(self.config, "hotkey_silence_alarm", "numpad4")
            watch_key = self.config.hotkey_watch_only
            silence_now = is_key_pressed(silence_key)
            watch_now = is_key_pressed(watch_key)
            same_key = silence_key.strip().lower() == watch_key.strip().lower()
            alarm_active = (
                self.engine.guard.triggered
                or self.engine.guard.is_alarm_ringing
                or self.engine.mode == "PAUSED_ALARM"
            )

            if start_now and not self._hotkey_prev["start"]:
                if self.engine.mode != "FARMING":
                    self._on_start()
            if stop_now and not self._hotkey_prev["stop"]:
                self._on_stop()
            if same_key:
                if watch_now and not self._hotkey_prev["watch"]:
                    if alarm_active:
                        self._on_silence_alarm()
                    else:
                        self._on_toggle_watch()
            else:
                if silence_now and not self._hotkey_prev["silence"]:
                    self._on_silence_alarm()
                if watch_now and not self._hotkey_prev["watch"]:
                    self._on_toggle_watch()

            self._hotkey_prev["start"] = start_now
            self._hotkey_prev["stop"] = stop_now
            self._hotkey_prev["silence"] = silence_now
            self._hotkey_prev["watch"] = watch_now
        self.root.after(70, self._poll_hotkeys)

    def _on_close(self) -> None:
        if self._closed:
            return
        self._closed = True
        self._close_debugger()
        self._close_about()
        self._close_window_popup()
        self._upd_state = "idle"
        self._close_updater()
        try:
            self.config.save()
        except Exception:
            pass
        try:
            self.engine.shutdown()
        except Exception:
            pass
        self.root.destroy()

    def run(self) -> None:
        self.root.mainloop()
