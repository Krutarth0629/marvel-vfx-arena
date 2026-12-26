"""Marvel VFX Studio — real-time hand-gesture & face-expression VFX desktop app."""

from __future__ import annotations

import datetime
import os
import subprocess
import sys
import time
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from typing import List, Optional, Tuple

import cv2
import numpy as np
from PIL import Image, ImageTk

from battle_engine import BATTLE_HEROES, MarvelBattleEngine
from tracker import MarvelTracker, TrackingResult
from vfx_engine import EFFECT_LIST, MarvelVFXEngine, SyntheticMarvelDemo

APP_DIR = os.path.dirname(os.path.abspath(__file__))
CAPTURES_DIR = os.path.join(APP_DIR, "captures")

# Dark cinema palette
BG_DARK = "#0b0f17"
BG_PANEL = "#121826"
BG_CARD = "#192234"
BG_BTN = "#1f2a40"
BG_BTN_HOVER = "#2b3954"
BORDER = "#2a3852"
TEXT_MAIN = "#e6edf7"
TEXT_MUTED = "#8fa1bc"
ACCENT_CYAN = "#22d3ee"
ACCENT_RED = "#ef4444"
ACCENT_GREEN = "#10b981"


def _hotkey_for_index(idx: int) -> str:
    return "0" if idx == len(EFFECT_LIST) - 1 else str(idx + 1)


def _camera_backend() -> int:
    return cv2.CAP_DSHOW if os.name == "nt" else cv2.CAP_ANY


def enumerate_webcams(
    max_index: int = 6,
    active_cam: Optional[Tuple[int, str]] = None,
) -> List[Tuple[int, str]]:
    """Probe camera indices and return [(index, 'Camera i (WxH)'), ...]."""
    results: List[Tuple[int, str]] = []
    log_mod = getattr(getattr(cv2, "utils", None), "logging", None)
    prev_level = None
    if log_mod is not None:
        try:
            prev_level = log_mod.getLogLevel()
            log_mod.setLogLevel(log_mod.LOG_LEVEL_ERROR)
        except Exception:
            prev_level = None

    backend = _camera_backend()
    try:
        for idx in range(max_index):
            if active_cam is not None and idx == active_cam[0]:
                results.append(active_cam)
                continue
            cap = cv2.VideoCapture(idx, backend)
            try:
                if cap.isOpened():
                    w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
                    h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
                    label = f"Camera {idx} ({w}x{h})" if (w > 0 and h > 0) else f"Camera {idx}"
                    results.append((idx, label))
            finally:
                cap.release()
    finally:
        if log_mod is not None and prev_level is not None:
            try:
                log_mod.setLogLevel(prev_level)
            except Exception:
                pass
    return results


def get_windows_camera_names() -> List[str]:
    """Return friendly names of connected Windows camera devices (non-blocking helper)."""
    if os.name != "nt":
        return []
    ps_cmd = (
        "Get-PnpDevice -Class Camera,Image -Status OK -ErrorAction SilentlyContinue "
        "| Select-Object -ExpandProperty FriendlyName"
    )
    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        out = subprocess.check_output(
            ["powershell", "-NoProfile", "-Command", ps_cmd],
            text=True,
            timeout=2.5,
            stderr=subprocess.DEVNULL,
            creationflags=creationflags,
        )
        names: List[str] = []
        for line in out.splitlines():
            clean = line.strip()
            if clean and clean not in names:
                names.append(clean)
        return names
    except Exception:
        return []


def _format_bgr_for_tk(frame_bgr: np.ndarray, max_w: int, max_h: int) -> ImageTk.PhotoImage:
    h, w = frame_bgr.shape[:2]
    if max_w < 10 or max_h < 10:
        max_w, max_h = 960, 540
    scale = min(max_w / float(w), max_h / float(h))
    new_w = max(1, int(round(w * scale)))
    new_h = max(1, int(round(h * scale)))
    if new_w != w or new_h != h:
        interp = cv2.INTER_AREA if scale < 1.0 else cv2.INTER_LINEAR
        resized = cv2.resize(frame_bgr, (new_w, new_h), interpolation=interp)
    else:
        resized = frame_bgr
    rgb = cv2.cvtColor(resized, cv2.COLOR_BGR2RGB)
    return ImageTk.PhotoImage(image=Image.fromarray(rgb))


class MarvelVFXApp:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.root.title("Marvel VFX Studio")
        self.root.geometry("1300x800")
        self.root.minsize(980, 680)
        self.root.configure(bg=BG_DARK)

        os.makedirs(CAPTURES_DIR, exist_ok=True)

        self.tracker = MarvelTracker(max_hands=4, max_faces=2, smooth_alpha=0.48)
        self.engine = MarvelVFXEngine()
        self.battle = MarvelBattleEngine()
        self.battle_mode: bool = False
        self.demo = SyntheticMarvelDemo(width=960, height=540)

        self.cap: Optional[cv2.VideoCapture] = None
        self.source_mode: str = "demo"  # "webcam" | "video" | "url" | "demo"
        self.source_label: str = "Demo Scene"
        self.video_path: Optional[str] = None
        self.available_cameras: List[Tuple[int, str]] = []
        self.current_cam_index: Optional[int] = None
        self.current_cam_label: str = ""
        self.pnp_camera_names: List[str] = []

        self.current_effect: str = "doctor_strange"
        self.last_rendered: Optional[np.ndarray] = None
        self.last_result: TrackingResult = TrackingResult()

        self.writer: Optional[cv2.VideoWriter] = None
        self.recording: bool = False
        self.record_path: Optional[str] = None
        self.record_size: Optional[Tuple[int, int]] = None

        self._running: bool = True
        self._after_id: Optional[str] = None
        self._photo_ref: Optional[ImageTk.PhotoImage] = None
        self._fps_t0: float = time.perf_counter()
        self._fps_frames: int = 0
        self._fps_value: float = 0.0

        # Tkinter control vars
        self.var_mirror = tk.BooleanVar(value=True)
        self.var_hud = tk.BooleanVar(value=True)
        self.var_skeleton = tk.BooleanVar(value=False)
        self.var_costumes = tk.BooleanVar(value=True)
        self.var_bloom = tk.DoubleVar(value=1.0)
        self.var_smooth = tk.DoubleVar(value=0.48)
        self.var_url = tk.StringVar(value="http://192.168.1.100:8080/video")
        self.var_cam = tk.StringVar(value="Scanning...")
        self.var_p1_hero = tk.StringVar(value="Doctor Strange")
        self.var_p2_hero = tk.StringVar(value="Doctor Doom")
        self.var_p2_ai = tk.BooleanVar(value=False)
        self.portrait_mode: bool = False
        self.fullscreen_mode: bool = False

        self._effect_buttons: dict[str, tk.Button] = {}
        self._build_ui()
        self._bind_hotkeys()
        self._update_effect_button_styles()

        self.root.protocol("WM_DELETE_WINDOW", self.on_close)

        # Detect all attached/virtual webcams (Camo, USB, OBS, etc.) and open the first working one
        self._refresh_cameras(silent=True)
        opened = False
        for cam_idx, _cam_lbl in self.available_cameras:
            if self._open_webcam(cam_idx, silent=True):
                opened = True
                break
        if not opened:
            self._set_demo_mode("No webcam detected — running Demo Scene")

        if not self.tracker.ready:
            self._set_status(f"Tracker fallback: {self.tracker.error or 'models unavailable'}", ACCENT_RED)

        self._schedule_next_frame()

    # ------------------------------------------------------------------ UI --
    def _build_ui(self) -> None:
        # Top header bar
        header = tk.Frame(self.root, bg=BG_PANEL, height=50, highlightthickness=1, highlightbackground=BORDER)
        header.pack(side=tk.TOP, fill=tk.X)
        header.pack_propagate(False)

        title_wrap = tk.Frame(header, bg=BG_PANEL)
        title_wrap.pack(side=tk.LEFT, padx=16)
        tk.Label(
            title_wrap,
            text="MARVEL VFX STUDIO",
            font=("Segoe UI", 13, "bold"),
            fg=TEXT_MAIN,
            bg=BG_PANEL,
        ).pack(side=tk.LEFT)
        tk.Label(
            title_wrap,
            text="  REAL-TIME HAND & FACE FX",
            font=("Segoe UI", 8, "bold"),
            fg=ACCENT_CYAN,
            bg=BG_PANEL,
        ).pack(side=tk.LEFT, padx=(6, 0), pady=(2, 0))

        right_hdr = tk.Frame(header, bg=BG_PANEL)
        right_hdr.pack(side=tk.RIGHT, padx=16)

        self.btn_battle = tk.Button(
            right_hdr,
            text="⚔ Battle Mode (B)",
            command=self.toggle_battle_mode,
            font=("Segoe UI", 9, "bold"),
            fg="#ffffff",
            bg="#4c1d95",
            activebackground="#6d28d9",
            activeforeground="#ffffff",
            relief=tk.FLAT,
            bd=0,
            highlightthickness=1,
            highlightbackground="#a855f7",
            cursor="hand2",
            padx=12,
            pady=4,
        )
        self.btn_battle.pack(side=tk.LEFT, padx=(0, 8))

        self.btn_portrait = tk.Button(
            right_hdr,
            text="▯ Portrait (P)",
            command=self.toggle_portrait_mode,
            font=("Segoe UI", 8, "bold"),
            fg=TEXT_MAIN,
            bg=BG_BTN,
            activebackground=BG_BTN_HOVER,
            activeforeground="#ffffff",
            relief=tk.FLAT,
            bd=0,
            highlightthickness=1,
            highlightbackground=BORDER,
            cursor="hand2",
            padx=9,
            pady=4,
        )
        self.btn_portrait.pack(side=tk.LEFT, padx=(0, 6))

        self.btn_full = tk.Button(
            right_hdr,
            text="⛶ Full (F)",
            command=self.toggle_fullscreen_mode,
            font=("Segoe UI", 8, "bold"),
            fg=TEXT_MAIN,
            bg=BG_BTN,
            activebackground=BG_BTN_HOVER,
            activeforeground="#ffffff",
            relief=tk.FLAT,
            bd=0,
            highlightthickness=1,
            highlightbackground=BORDER,
            cursor="hand2",
            padx=9,
            pady=4,
        )
        self.btn_full.pack(side=tk.LEFT, padx=(0, 12))

        self.lbl_rec = tk.Label(
            right_hdr,
            text="",
            font=("Segoe UI", 9, "bold"),
            fg=ACCENT_RED,
            bg=BG_PANEL,
        )
        self.lbl_rec.pack(side=tk.LEFT, padx=(0, 12))

        self.lbl_fps = tk.Label(
            right_hdr,
            text="-- FPS",
            font=("Consolas", 10, "bold"),
            fg=ACCENT_CYAN,
            bg=BG_CARD,
            padx=10,
            pady=3,
        )
        self.lbl_fps.pack(side=tk.LEFT, padx=(0, 10))

        self.lbl_status = tk.Label(
            right_hdr,
            text="Starting...",
            font=("Segoe UI", 9),
            fg=TEXT_MUTED,
            bg=BG_PANEL,
        )
        self.lbl_status.pack(side=tk.LEFT)

        # Bottom hero effect selector bar (swaps cleanly with Battle Mode bar!)
        bottom = tk.Frame(self.root, bg=BG_PANEL, height=82, highlightthickness=1, highlightbackground=BORDER)
        bottom.pack(side=tk.BOTTOM, fill=tk.X)
        bottom.pack_propagate(False)

        self.fx_row = tk.Frame(bottom, bg=BG_PANEL)
        self.fx_row.pack(fill=tk.BOTH, expand=True, padx=10, pady=8)

        for idx, (eid, ename, edesc, ehex) in enumerate(EFFECT_LIST):
            hk = _hotkey_for_index(idx)
            btn = tk.Button(
                self.fx_row,
                text=f"[{hk}]  {ename}\n{edesc}",
                font=("Segoe UI", 8, "bold"),
                fg=TEXT_MAIN,
                bg=BG_BTN,
                activebackground=BG_BTN_HOVER,
                activeforeground="#ffffff",
                relief=tk.FLAT,
                bd=0,
                highlightthickness=2,
                highlightbackground=BORDER,
                cursor="hand2",
                justify=tk.CENTER,
                wraplength=132,
                command=lambda e=eid: self.select_effect(e),
            )
            btn.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=4)
            self._effect_buttons[eid] = btn

        # Battle Mode control bar (hidden until Battle Mode is toggled ON)
        self.battle_row = tk.Frame(bottom, bg=BG_PANEL)
        hero_names = [hname for _hid, hname, _hbgr, _hult in BATTLE_HEROES]

        tk.Label(self.battle_row, text="P1 (LEFT):", font=("Segoe UI", 9, "bold"), fg=ACCENT_CYAN, bg=BG_PANEL).pack(side=tk.LEFT, padx=(8, 4))
        self.p1_combo = ttk.Combobox(self.battle_row, textvariable=self.var_p1_hero, values=hero_names, state="readonly", style="Dark.TCombobox", width=16, font=("Segoe UI", 9))
        self.p1_combo.pack(side=tk.LEFT, padx=(0, 12), ipady=3)
        self.p1_combo.bind("<<ComboboxSelected>>", self._on_battle_hero_change)

        tk.Label(self.battle_row, text="VS", font=("Segoe UI", 12, "bold"), fg="#f59e0b", bg=BG_PANEL).pack(side=tk.LEFT, padx=8)

        tk.Label(self.battle_row, text="P2 (RIGHT):", font=("Segoe UI", 9, "bold"), fg="#10b981", bg=BG_PANEL).pack(side=tk.LEFT, padx=(12, 4))
        self.p2_combo = ttk.Combobox(self.battle_row, textvariable=self.var_p2_hero, values=hero_names, state="readonly", style="Dark.TCombobox", width=16, font=("Segoe UI", 9))
        self.p2_combo.pack(side=tk.LEFT, padx=(0, 12), ipady=3)
        self.p2_combo.bind("<<ComboboxSelected>>", self._on_battle_hero_change)

        self.btn_p2_mode = self._mk_btn(self.battle_row, "P2: Human", self._toggle_p2_mode, width=12)
        self.btn_p2_mode.pack(side=tk.LEFT, padx=6)
        self._mk_btn(self.battle_row, "Rematch (Space)", lambda: self.battle.reset_round(False), width=15).pack(side=tk.LEFT, padx=6)
        self._mk_btn(self.battle_row, "Reset Score", lambda: self.battle.reset_round(True), width=12).pack(side=tk.LEFT, padx=6)
        self._mk_btn(self.battle_row, "Back to Solo (B)", self.toggle_battle_mode, width=15).pack(side=tk.RIGHT, padx=(6, 8))

        # Middle workspace: Stage (left) + Control Sidebar (right)
        body = tk.Frame(self.root, bg=BG_DARK)
        body.pack(side=tk.TOP, fill=tk.BOTH, expand=True)

        self.stage_frame = tk.Frame(body, bg="#070a10", highlightthickness=1, highlightbackground=BORDER)
        self.stage_frame.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(10, 6), pady=10)
        self.stage_label = tk.Label(self.stage_frame, bg="#070a10", fg=TEXT_MUTED, text="Initializing video stage...")
        self.stage_label.pack(fill=tk.BOTH, expand=True)

        self.sidebar = tk.Frame(body, bg=BG_PANEL, width=290, highlightthickness=1, highlightbackground=BORDER)
        self.sidebar.pack(side=tk.RIGHT, fill=tk.Y, padx=(6, 10), pady=10)
        self.sidebar.pack_propagate(False)

        self._build_sidebar(self.sidebar)

    def _build_sidebar(self, parent: tk.Frame) -> None:
        def _section(title: str) -> tk.Frame:
            wrap = tk.Frame(parent, bg=BG_PANEL)
            wrap.pack(fill=tk.X, padx=10, pady=(6, 2))
            tk.Label(
                wrap,
                text=title.upper(),
                font=("Segoe UI", 7, "bold"),
                fg=ACCENT_CYAN,
                bg=BG_PANEL,
            ).pack(anchor=tk.W)
            card = tk.Frame(wrap, bg=BG_CARD, highlightthickness=1, highlightbackground=BORDER)
            card.pack(fill=tk.X, pady=(2, 0))
            return card

        # 1. Source Selector
        style = ttk.Style(self.root)
        try:
            style.theme_use("clam")
        except Exception:
            pass
        style.configure(
            "Dark.TCombobox",
            fieldbackground=BG_DARK,
            background=BG_BTN,
            foreground=TEXT_MAIN,
            arrowcolor=ACCENT_CYAN,
            bordercolor=BORDER,
            lightcolor=BORDER,
            darkcolor=BORDER,
            selectbackground=BG_BTN_HOVER,
            selectforeground="#ffffff",
        )
        style.map(
            "Dark.TCombobox",
            fieldbackground=[("readonly", BG_DARK)],
            foreground=[("readonly", TEXT_MAIN)],
            selectbackground=[("readonly", BG_DARK)],
            selectforeground=[("readonly", TEXT_MAIN)],
        )

        src_card = _section("Video Source")
        cam_row = tk.Frame(src_card, bg=BG_CARD)
        cam_row.pack(fill=tk.X, padx=8, pady=(5, 1))
        self.cam_combo = ttk.Combobox(
            cam_row,
            textvariable=self.var_cam,
            state="readonly",
            style="Dark.TCombobox",
            font=("Segoe UI", 8),
        )
        self.cam_combo.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 5), ipady=1)
        self.cam_combo.bind("<<ComboboxSelected>>", self._on_cam_selected)
        self._mk_btn(cam_row, "↻", self._refresh_cameras, width=3).pack(side=tk.RIGHT)

        self.lbl_cam_devices = tk.Label(
            src_card,
            text="Devices: scanning...",
            font=("Segoe UI", 7),
            fg=TEXT_MUTED,
            bg=BG_CARD,
            anchor=tk.W,
            justify=tk.LEFT,
            wraplength=248,
        )
        self.lbl_cam_devices.pack(fill=tk.X, padx=8, pady=(0, 2))

        src_btns = tk.Frame(src_card, bg=BG_CARD)
        src_btns.pack(fill=tk.X, padx=8, pady=(0, 3))
        self._mk_btn(src_btns, "Use Cam (C)", self._open_selected_webcam).pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 3))
        self._mk_btn(src_btns, "Video File", self._open_video_file).pack(side=tk.LEFT, fill=tk.X, expand=True, padx=3)
        self._mk_btn(src_btns, "Demo", lambda: self._set_demo_mode("Demo Scene active")).pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(3, 0))

        url_row = tk.Frame(src_card, bg=BG_CARD)
        url_row.pack(fill=tk.X, padx=8, pady=(2, 5))
        self.url_entry = tk.Entry(
            url_row,
            textvariable=self.var_url,
            font=("Consolas", 8),
            bg=BG_DARK,
            fg=TEXT_MAIN,
            insertbackground=ACCENT_CYAN,
            relief=tk.FLAT,
            highlightthickness=1,
            highlightbackground=BORDER,
        )
        self.url_entry.pack(side=tk.LEFT, fill=tk.X, expand=True, ipady=4, padx=(0, 5))
        self._mk_btn(url_row, "Connect", self._connect_url, width=8).pack(side=tk.RIGHT)

        # 2. Capture Controls
        cap_card = _section("Capture")
        cap_row = tk.Frame(cap_card, bg=BG_CARD)
        cap_row.pack(fill=tk.X, padx=8, pady=(5, 2))
        self._mk_btn(cap_row, "Snapshot PNG (S)", self.take_snapshot).pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 4))
        self.btn_rec = self._mk_btn(cap_row, "Record MP4 (R)", self.toggle_recording)
        self.btn_rec.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(4, 0))
        self._mk_btn(cap_card, "Open Captures Folder", self._open_captures_dir).pack(fill=tk.X, padx=8, pady=(1, 5))

        # 3. FX Controls
        fx_card = _section("FX Controls")
        tk.Label(fx_card, text="Bloom Glow", font=("Segoe UI", 8), fg=TEXT_MUTED, bg=BG_CARD).pack(anchor=tk.W, padx=8, pady=(4, 0))
        tk.Scale(
            fx_card,
            from_=0.0,
            to=2.0,
            resolution=0.05,
            orient=tk.HORIZONTAL,
            variable=self.var_bloom,
            bg=BG_CARD,
            fg=TEXT_MAIN,
            troughcolor=BG_DARK,
            highlightthickness=0,
            activebackground=ACCENT_CYAN,
            width=12,
            sliderlength=16,
            length=220,
            command=lambda _v: self._sync_fx_params(),
        ).pack(fill=tk.X, padx=6)

        tk.Label(fx_card, text="Tracking Smoothing (EMA)", font=("Segoe UI", 8), fg=TEXT_MUTED, bg=BG_CARD).pack(anchor=tk.W, padx=8, pady=(2, 0))
        tk.Scale(
            fx_card,
            from_=0.15,
            to=0.95,
            resolution=0.05,
            orient=tk.HORIZONTAL,
            variable=self.var_smooth,
            bg=BG_CARD,
            fg=TEXT_MAIN,
            troughcolor=BG_DARK,
            highlightthickness=0,
            activebackground=ACCENT_CYAN,
            width=12,
            sliderlength=16,
            length=220,
            command=lambda _v: self._sync_fx_params(),
        ).pack(fill=tk.X, padx=6)

        toggles = tk.Frame(fx_card, bg=BG_CARD)
        toggles.pack(fill=tk.X, padx=6, pady=(2, 5))
        self._mk_check(toggles, "Mirror", self.var_mirror).pack(side=tk.LEFT, padx=(0, 2))
        self._mk_check(toggles, "Costumes", self.var_costumes, self._sync_fx_params).pack(side=tk.LEFT, padx=(0, 2))
        self._mk_check(toggles, "HUD", self.var_hud, self._sync_fx_params).pack(side=tk.LEFT, padx=(0, 2))
        self._mk_check(toggles, "Skel", self.var_skeleton, self._sync_fx_params).pack(side=tk.LEFT)

        # 4. Live Telemetry
        tel_card = _section("Live Telemetry")
        self.lbl_tel_hero = tk.Label(tel_card, text="Hero: Doctor Strange", font=("Segoe UI", 9, "bold"), fg=TEXT_MAIN, bg=BG_CARD, anchor=tk.W)
        self.lbl_tel_hero.pack(fill=tk.X, padx=8, pady=(5, 1))
        self.lbl_tel_face = tk.Label(tel_card, text="Face: Searching...", font=("Consolas", 8), fg=TEXT_MUTED, bg=BG_CARD, anchor=tk.W)
        self.lbl_tel_face.pack(fill=tk.X, padx=8, pady=0)
        self.lbl_tel_hands = tk.Label(tel_card, text="Hands: None", font=("Consolas", 8), fg=TEXT_MUTED, bg=BG_CARD, anchor=tk.W, justify=tk.LEFT, wraplength=248)
        self.lbl_tel_hands.pack(fill=tk.X, padx=8, pady=(0, 5))

        # 5. Gesture Cheat Sheet
        tip_card = _section("Gesture & Combo Guide")
        tips = (
            "Pinch       ->  Focus / Cube / Orb\n"
            "Pinch+Snap  ->  Shockwave + Shake\n"
            "Point/Gun   ->  Aimed Energy Beam\n"
            "OK / Peace  ->  Time Rune / Portal\n"
            "Claw / Fist ->  Hex Grip / Doom Orb\n"
            "Hands Close ->  Energy Sphere Core\n"
            "Clap Fast   ->  Radial Blast + Flash"
        )
        tk.Label(
            tip_card,
            text=tips,
            font=("Consolas", 7),
            fg=TEXT_MUTED,
            bg=BG_CARD,
            justify=tk.LEFT,
            anchor=tk.W,
        ).pack(fill=tk.X, padx=8, pady=5)

    def _mk_btn(self, parent: tk.Widget, text: str, cmd, width: Optional[int] = None) -> tk.Button:
        kw = {"width": width} if width is not None else {}
        return tk.Button(
            parent,
            text=text,
            command=cmd,
            font=("Segoe UI", 8, "bold"),
            fg=TEXT_MAIN,
            bg=BG_BTN,
            activebackground=BG_BTN_HOVER,
            activeforeground="#ffffff",
            relief=tk.FLAT,
            bd=0,
            highlightthickness=1,
            highlightbackground=BORDER,
            cursor="hand2",
            pady=3,
            **kw,
        )

    def _mk_check(self, parent: tk.Widget, text: str, var: tk.BooleanVar, cmd=None) -> tk.Checkbutton:
        return tk.Checkbutton(
            parent,
            text=text,
            variable=var,
            command=cmd,
            font=("Segoe UI", 8),
            fg=TEXT_MAIN,
            bg=BG_CARD,
            selectcolor=BG_DARK,
            activebackground=BG_CARD,
            activeforeground=ACCENT_CYAN,
            highlightthickness=0,
        )

    def _bind_hotkeys(self) -> None:
        self.root.bind("<Key>", self._on_key)

    def _on_key(self, event: tk.Event) -> None:
        # Don't steal keystrokes when typing a phone IP URL
        if self.root.focus_get() is self.url_entry:
            return
        ch = (event.char or "").lower()
        keysym = (event.keysym or "").lower()

        if ch in ("1", "2", "3", "4", "5", "6", "7"):
            idx = int(ch) - 1
            if idx < len(EFFECT_LIST):
                self.select_effect(EFFECT_LIST[idx][0])
        elif ch == "0":
            self.select_effect("auto")
        elif ch == "s":
            self.take_snapshot()
        elif ch == "r":
            self.toggle_recording()
        elif ch == "m":
            self.var_mirror.set(not self.var_mirror.get())
        elif ch == "h":
            self.var_hud.set(not self.var_hud.get())
            self._sync_fx_params()
        elif ch == "k":
            self.var_skeleton.set(not self.var_skeleton.get())
            self._sync_fx_params()
        elif ch == "c":
            self._cycle_camera()
        elif ch == "b":
            self.toggle_battle_mode()
        elif ch == "p":
            self.toggle_portrait_mode()
        elif ch == "f":
            self.toggle_fullscreen_mode()
        elif keysym == "space" and self.battle_mode:
            self.battle.reset_round(False)
        elif keysym == "escape":
            if self.fullscreen_mode:
                self.toggle_fullscreen_mode()
            elif self.recording:
                self.toggle_recording()

    def toggle_portrait_mode(self) -> None:
        self.portrait_mode = not self.portrait_mode
        if self.portrait_mode:
            self.btn_portrait.configure(bg="#0e7490", fg="#ffffff", highlightbackground=ACCENT_CYAN)
            self._set_status("Portrait 9:16 Mode ON", ACCENT_CYAN)
        else:
            self.btn_portrait.configure(bg=BG_BTN, fg=TEXT_MAIN, highlightbackground=BORDER)
            self._set_status("Landscape Arena Mode", TEXT_MUTED)

    def toggle_fullscreen_mode(self) -> None:
        self.fullscreen_mode = not self.fullscreen_mode
        try:
            self.root.attributes("-fullscreen", self.fullscreen_mode)
        except Exception:
            pass
        if self.fullscreen_mode:
            self.sidebar.pack_forget()
            self.btn_full.configure(text="✕ Exit Full (F)", bg="#0e7490", fg="#ffffff", highlightbackground=ACCENT_CYAN)
            self._set_status("Fullscreen Game Mode — press [F] or [Esc] to exit", ACCENT_CYAN)
        else:
            self.sidebar.pack(side=tk.RIGHT, fill=tk.Y, padx=(6, 10), pady=10)
            self.btn_full.configure(text="⛶ Full (F)", bg=BG_BTN, fg=TEXT_MAIN, highlightbackground=BORDER)

    # --------------------------------------------------------- Battle Mode --
    def toggle_battle_mode(self) -> None:
        self.battle_mode = not self.battle_mode
        self.tracker.split_mode = self.battle_mode
        if self.battle_mode:
            self.fx_row.pack_forget()
            self.battle_row.pack(fill=tk.BOTH, expand=True, padx=10, pady=12)
            self.btn_battle.configure(text="✕ Exit Battle (B)", bg="#b91c1c", highlightbackground="#ef4444")
            self._on_battle_hero_change()
            self.battle.reset_round(reset_scores=True)
            mode_txt = "AI Rival" if self.battle.p2_is_ai else "Human P2 (Right Half)"
            self._set_status(f"Battle Mode ON — P2: {mode_txt}", "#a855f7")
        else:
            self.battle_row.pack_forget()
            self.fx_row.pack(fill=tk.BOTH, expand=True, padx=10, pady=8)
            self.btn_battle.configure(text="⚔ Battle Mode (B)", bg="#4c1d95", highlightbackground="#a855f7")
            self._set_status(f"Solo Mode: {self.engine.active_hero_label}", ACCENT_CYAN)

    def _on_battle_hero_change(self, _event=None) -> None:
        name_to_id = {hname: hid for hid, hname, _hbgr, _hult in BATTLE_HEROES}
        p1_id = name_to_id.get(self.var_p1_hero.get(), "doctor_strange")
        p2_id = name_to_id.get(self.var_p2_hero.get(), "doctor_doom")
        self.battle.set_heroes(p1_id, p2_id)

    def _toggle_p2_mode(self) -> None:
        is_ai = not self.battle.p2_is_ai
        self.battle.p2_is_ai = is_ai
        self.var_p2_ai.set(is_ai)
        self.btn_p2_mode.configure(text="P2: AI Bot" if is_ai else "P2: Human")
        self._set_status("P2 switched to AI Rival!" if is_ai else "P2 switched to Human (Right Half)", ACCENT_GREEN)

    # ------------------------------------------------------------- Sources --
    def _refresh_cameras(self, silent: bool = False) -> None:
        active = None
        if self.source_mode == "webcam" and self.current_cam_index is not None:
            active = (self.current_cam_index, self.current_cam_label or f"Camera {self.current_cam_index}")
        if not silent:
            self._set_status("Scanning cameras...", ACCENT_CYAN)
            self.root.update_idletasks()

        self.available_cameras = enumerate_webcams(max_index=6, active_cam=active)
        self.pnp_camera_names = get_windows_camera_names()

        if self.pnp_camera_names:
            self.lbl_cam_devices.configure(text="Devices: " + ", ".join(self.pnp_camera_names))
        else:
            self.lbl_cam_devices.configure(
                text=f"Found {len(self.available_cameras)} camera(s)"
                if self.available_cameras
                else "No webcams found (plug in & click ↻)"
            )

        labels = [lbl for _idx, lbl in self.available_cameras]
        if labels:
            self.cam_combo.configure(values=labels)
            if active is not None and active[1] in labels:
                self.var_cam.set(active[1])
            elif self.var_cam.get() not in labels:
                self.var_cam.set(labels[0])
            if not silent:
                self._set_status(f"Found {len(labels)} camera(s)", ACCENT_CYAN)
        else:
            self.cam_combo.configure(values=["No cameras found"])
            self.var_cam.set("No cameras found")
            if not silent:
                self._set_status("No webcams detected", ACCENT_RED)

    def _selected_cam_index(self) -> Optional[int]:
        cur_label = self.var_cam.get()
        for idx, lbl in self.available_cameras:
            if lbl == cur_label:
                return idx
        return self.available_cameras[0][0] if self.available_cameras else None

    def _on_cam_selected(self, _event=None) -> None:
        idx = self._selected_cam_index()
        if idx is not None:
            self._open_webcam(idx)

    def _open_selected_webcam(self) -> None:
        idx = self._selected_cam_index()
        if idx is None:
            self._refresh_cameras()
            idx = self._selected_cam_index()
        if idx is None:
            self._set_status("No webcams available — Demo Scene", ACCENT_RED)
            return
        self._open_webcam(idx)

    def _cycle_camera(self) -> None:
        if not self.available_cameras:
            self._refresh_cameras(silent=True)
        if not self.available_cameras:
            self._set_status("No webcams to cycle", ACCENT_RED)
            return
        indices = [idx for idx, _lbl in self.available_cameras]
        if self.source_mode == "webcam" and self.current_cam_index in indices:
            next_pos = (indices.index(self.current_cam_index) + 1) % len(indices)
        else:
            next_pos = 0
        self._open_webcam(indices[next_pos])

    def _release_cap(self) -> None:
        if self.cap is not None:
            try:
                self.cap.release()
            except Exception:
                pass
            self.cap = None
        self.current_cam_index = None
        self.current_cam_label = ""

    def _open_webcam(self, index: int = 0, silent: bool = False) -> bool:
        self._stop_recording_if_active()
        self._release_cap()

        backend = _camera_backend()
        cap = cv2.VideoCapture(index, backend)
        if not cap.isOpened():
            cap.release()
            cap = cv2.VideoCapture(index)
        if not cap.isOpened():
            cap.release()
            if not silent:
                self._set_status(f"Could not open Camera {index} — staying in Demo", ACCENT_RED)
                self._set_demo_mode(f"Camera {index} unavailable — Demo Scene")
            return False

        cap.set(cv2.CAP_PROP_FRAME_WIDTH, 960)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 540)
        ok, test_frame = cap.read()
        if not ok or test_frame is None:
            cap.release()
            if not silent:
                self._set_status(f"Camera {index} returned no frames", ACCENT_RED)
                self._set_demo_mode(f"Camera {index} empty — Demo Scene")
            return False

        cam_label = next((lbl for i, lbl in self.available_cameras if i == index), f"Camera {index}")
        self.cap = cap
        self.source_mode = "webcam"
        self.source_label = f"Camera {index}"
        self.current_cam_index = index
        self.current_cam_label = cam_label
        self.var_cam.set(cam_label)
        self._set_status(f"Live: {cam_label}", ACCENT_GREEN)
        return True

    def _open_video_file(self) -> None:
        path = filedialog.askopenfilename(
            title="Select Video File",
            filetypes=[("Video files", "*.mp4 *.avi *.mov *.mkv *.webm"), ("All files", "*.*")],
        )
        if not path:
            return
        self._stop_recording_if_active()
        self._release_cap()
        cap = cv2.VideoCapture(path)
        if not cap.isOpened():
            cap.release()
            messagebox.showerror("Video Error", f"Could not open video:\n{path}")
            return
        self.cap = cap
        self.video_path = path
        self.source_mode = "video"
        self.source_label = os.path.basename(path)
        self._set_status(f"Video: {self.source_label}", ACCENT_CYAN)

    def _connect_url(self) -> None:
        url = self.var_url.get().strip()
        if not url:
            self._set_status("Enter a phone camera stream URL first", ACCENT_RED)
            return
        self._stop_recording_if_active()
        self._release_cap()
        self._set_status("Connecting to stream...", ACCENT_CYAN)
        self.root.update_idletasks()
        cap = cv2.VideoCapture(url)
        if not cap.isOpened():
            cap.release()
            self._set_status("Stream failed — switched to Demo Scene", ACCENT_RED)
            self._set_demo_mode("Stream unreachable — Demo Scene")
            return
        self.cap = cap
        self.source_mode = "url"
        self.source_label = "Phone Cam"
        self._set_status("Live: Phone Camera Stream", ACCENT_GREEN)

    def _set_demo_mode(self, status_text: str = "Demo Scene active") -> None:
        self._stop_recording_if_active()
        self._release_cap()
        self.source_mode = "demo"
        self.source_label = "Demo Scene"
        self._set_status(status_text, ACCENT_CYAN)

    # ------------------------------------------------------------- Controls --
    def select_effect(self, effect_id: str) -> None:
        self.current_effect = effect_id
        self._update_effect_button_styles()

    def _update_effect_button_styles(self) -> None:
        color_map = {eid: ehex for eid, _ename, _edesc, ehex in EFFECT_LIST}
        for eid, btn in self._effect_buttons.items():
            if eid == self.current_effect:
                accent = color_map.get(eid, ACCENT_CYAN)
                btn.configure(bg="#26344d", fg="#ffffff", highlightbackground=accent)
            else:
                btn.configure(bg=BG_BTN, fg=TEXT_MAIN, highlightbackground=BORDER)

    def _sync_fx_params(self) -> None:
        self.engine.bloom_strength = float(self.var_bloom.get())
        self.engine.show_hud_telemetry = bool(self.var_hud.get())
        self.engine.show_skeleton = bool(self.var_skeleton.get())
        self.engine.show_costumes = bool(self.var_costumes.get())
        self.battle.show_costumes = bool(self.var_costumes.get())
        self.tracker.smooth_alpha = float(self.var_smooth.get())

    def _set_status(self, text: str, color: str = TEXT_MUTED) -> None:
        self.lbl_status.configure(text=text, fg=color)

    # -------------------------------------------------------------- Capture --
    def _timestamp(self) -> str:
        return datetime.datetime.now().strftime("%Y%m%d_%H%M%S")

    def take_snapshot(self) -> None:
        if self.last_rendered is None:
            return
        os.makedirs(CAPTURES_DIR, exist_ok=True)
        fname = f"marvel_{self.current_effect}_{self._timestamp()}.png"
        out_path = os.path.join(CAPTURES_DIR, fname)
        ok = cv2.imwrite(out_path, self.last_rendered)
        if ok:
            self._set_status(f"Saved {fname}", ACCENT_GREEN)
        else:
            self._set_status("Snapshot failed!", ACCENT_RED)

    def toggle_recording(self) -> None:
        if self.recording:
            self._stop_recording_if_active()
            return
        if self.last_rendered is None:
            return
        os.makedirs(CAPTURES_DIR, exist_ok=True)
        h, w = self.last_rendered.shape[:2]
        fname = f"marvel_{self.current_effect}_{self._timestamp()}.mp4"
        out_path = os.path.join(CAPTURES_DIR, fname)
        fourcc = cv2.VideoWriter_fourcc(*"mp4v")
        fps = max(15.0, min(30.0, self._fps_value if self._fps_value > 5 else 24.0))
        writer = cv2.VideoWriter(out_path, fourcc, fps, (w, h))
        if not writer.isOpened():
            self._set_status("Could not start MP4 writer", ACCENT_RED)
            return
        self.writer = writer
        self.recording = True
        self.record_path = out_path
        self.record_size = (w, h)
        self.btn_rec.configure(text="Stop REC (R)", bg="#7f1d1d", fg="#ffffff")
        self.lbl_rec.configure(text="● REC")
        self._set_status(f"Recording {fname}", ACCENT_RED)

    def _stop_recording_if_active(self) -> None:
        if not self.recording:
            return
        self.recording = False
        if self.writer is not None:
            try:
                self.writer.release()
            except Exception:
                pass
            self.writer = None
        saved_name = os.path.basename(self.record_path) if self.record_path else "recording.mp4"
        self.record_path = None
        self.record_size = None
        self.btn_rec.configure(text="Record MP4 (R)", bg=BG_BTN, fg=TEXT_MAIN)
        self.lbl_rec.configure(text="")
        self._set_status(f"Saved {saved_name}", ACCENT_GREEN)

    def _open_captures_dir(self) -> None:
        os.makedirs(CAPTURES_DIR, exist_ok=True)
        try:
            if os.name == "nt":
                os.startfile(CAPTURES_DIR)  # type: ignore[attr-defined]
            elif sys.platform == "darwin":
                os.system(f'open "{CAPTURES_DIR}"')
            else:
                os.system(f'xdg-open "{CAPTURES_DIR}"')
        except Exception as exc:
            self._set_status(f"Cannot open folder: {exc}", ACCENT_RED)

    # ------------------------------------------------------------ Main Loop --
    def _read_next_frame(self) -> Tuple[np.ndarray, TrackingResult]:
        if self.source_mode == "demo" or self.cap is None:
            return self.demo.next_frame()

        ok, frame = self.cap.read()
        if not ok or frame is None:
            if self.source_mode == "video":
                # Loop video seamlessly
                self.cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
                ok, frame = self.cap.read()
            if not ok or frame is None:
                self._set_demo_mode(f"{self.source_label} ended — Demo Scene")
                return self.demo.next_frame()

        if self.var_mirror.get() and self.source_mode in ("webcam", "url"):
            frame = cv2.flip(frame, 1)

        # Optional 9:16 Portrait crop (for full-body portrait costumes & vertical Reels/Shorts!)
        if self.portrait_mode:
            h, w = frame.shape[:2]
            target_w = int(round(h * 9.0 / 16.0))
            if w > target_w:
                x0 = (w - target_w) // 2
                frame = frame[:, x0:x0 + target_w].copy()

        # Keep inference snappy on large landscape OR portrait camera/phone frames
        h, w = frame.shape[:2]
        long_edge = max(w, h)
        if long_edge > 960:
            scale = 960.0 / float(long_edge)
            frame = cv2.resize(frame, (int(round(w * scale)), int(round(h * scale))), interpolation=cv2.INTER_AREA)

        tr = self.tracker.process(frame)
        return frame, tr

    def _schedule_next_frame(self) -> None:
        if not self._running:
            return
        self._after_id = self.root.after(15, self._tick)

    def _tick(self) -> None:
        if not self._running:
            return
        try:
            frame, tr = self._read_next_frame()
            self.last_result = tr
            if self.battle_mode:
                rendered = self.battle.render(frame, tr)
            else:
                rendered = self.engine.render(frame, tr, effect_id=self.current_effect)
            self.last_rendered = rendered

            # Write video frame if recording
            if self.recording and self.writer is not None:
                rh, rw = rendered.shape[:2]
                if self.record_size and (rw, rh) != self.record_size:
                    self._stop_recording_if_active()
                else:
                    self.writer.write(rendered)

            # Display fitted to stage container
            max_w = max(320, self.stage_frame.winfo_width() - 4)
            max_h = max(200, self.stage_frame.winfo_height() - 4)
            photo = _format_bgr_for_tk(rendered, max_w, max_h)
            self._photo_ref = photo
            self.stage_label.configure(image=photo, text="")

            # Update FPS counter
            self._fps_frames += 1
            now = time.perf_counter()
            elapsed = now - self._fps_t0
            if elapsed >= 0.5:
                self._fps_value = self._fps_frames / elapsed
                self._fps_frames = 0
                self._fps_t0 = now
                self.lbl_fps.configure(text=f"{self._fps_value:4.1f} FPS")

            # Update live telemetry panel
            if self.battle_mode:
                self.lbl_tel_hero.configure(
                    text=f"Battle R{self.battle.round_num} | P1 {self.battle.p1.wins} - {self.battle.p2.wins} P2"
                )
                self.lbl_tel_face.configure(
                    text=f"HP: P1 {int(round(self.battle.p1.hp))} | P2 {int(round(self.battle.p2.hp))}"
                )
            else:
                combo_suffix = f"  [{tr.two_hand_combo}]" if tr.two_hand_combo else ""
                self.lbl_tel_hero.configure(text=f"Hero: {self.engine.active_hero_label}{combo_suffix}")
                if tr.face:
                    boost_pct = int(round(tr.face.energy_boost * 100))
                    roll_deg = int(round(tr.face.head_roll * 57.2958))
                    self.lbl_tel_face.configure(text=f"Face: {tr.face.emotion} ({boost_pct}% | tilt {roll_deg:+d}°)")
                else:
                    self.lbl_tel_face.configure(text="Face: Searching...")

            if tr.hands:
                h_lines = []
                for hnd in tr.hands:
                    extra = f" p{int(hnd.pinch_strength * 100)}%" if hnd.pinch_strength > 0.35 else ""
                    h_lines.append(f"{hnd.handedness[0]}:{hnd.gesture}{extra}")
                self.lbl_tel_hands.configure(text="Hands: " + " | ".join(h_lines))
            else:
                self.lbl_tel_hands.configure(text="Hands: Show 1 or 2 hands")
        except Exception as exc:
            self._set_status(f"Frame error: {exc}", ACCENT_RED)
        finally:
            self._schedule_next_frame()

    # ------------------------------------------------------------ Shutdown --
    def on_close(self) -> None:
        self._running = False
        if self._after_id is not None:
            try:
                self.root.after_cancel(self._after_id)
            except Exception:
                pass
            self._after_id = None
        self._stop_recording_if_active()
        self._release_cap()
        self.tracker.close()
        self.root.destroy()


def main() -> None:
    root = tk.Tk()
    MarvelVFXApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
