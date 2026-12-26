"""Real-time 2-hand + face-expression + motion tracker powered by MediaPipe Tasks (1.5+).

Features:
- Adaptive One-Euro filtering for rock-steady holds and zero-lag fast swings
- 11 hand gestures including continuous pinch strength, finger-gun, OK, claw, thumbs-up
- Per-hand velocity, speed, aim direction, pinch midpoint, and motion trails
- Two-hand combo detection (ENERGY_SPHERE, PULL_APART, CLAP_SHOCKWAVE, DOUBLE_PINCH)
- Head pose (yaw, pitch, roll) + rich facial expression blendshape analytics
- Brief temporal persistence so fast motion never flickers effects off
"""

from __future__ import annotations

import collections
import math
import os
import sys
import time
from dataclasses import dataclass, field
from typing import Deque, Dict, List, Optional, Tuple

import cv2
import mediapipe as mp
import numpy as np
from mediapipe.tasks import python as mp_python
from mediapipe.tasks.python import vision as mp_vision

Point2D = Tuple[float, float]


def _models_dir() -> str:
    if getattr(sys, "frozen", False):
        exe_dir = os.path.dirname(sys.executable)
        meipass = getattr(sys, "_MEIPASS", exe_dir)
        for d in (os.path.join(meipass, "models"), os.path.join(exe_dir, "models")):
            if os.path.isdir(d):
                return d
    return os.path.join(os.path.dirname(os.path.abspath(__file__)), "models")


def _dist(a: Point2D, b: Point2D) -> float:
    return math.hypot(a[0] - b[0], a[1] - b[1])


def _normalize(dx: float, dy: float) -> Point2D:
    n = math.hypot(dx, dy)
    if n < 1e-5:
        return (0.0, -1.0)
    return (dx / n, dy / n)


def _clamp(val: float, lo: float, hi: float) -> float:
    return lo if val < lo else (hi if val > hi else val)


# ------------------------------------------------------- One-Euro Filter ----
class _LowPass:
    def __init__(self) -> None:
        self.y: Optional[float] = None

    def apply(self, x: float, alpha: float) -> float:
        if self.y is None:
            self.y = x
        else:
            self.y = alpha * x + (1.0 - alpha) * self.y
        return self.y


class OneEuroFilter:
    """Speed-adaptive low-pass filter: ultra-smooth when still, snappy when moving fast."""

    def __init__(self, min_cutoff: float = 1.4, beta: float = 0.035, d_cutoff: float = 1.0) -> None:
        self.min_cutoff = min_cutoff
        self.beta = beta
        self.d_cutoff = d_cutoff
        self._x_lp = _LowPass()
        self._dx_lp = _LowPass()
        self._prev_x: Optional[float] = None

    @staticmethod
    def _alpha(cutoff: float, dt: float) -> float:
        tau = 1.0 / (2.0 * math.pi * max(1e-4, cutoff))
        return 1.0 / (1.0 + tau / max(1e-4, dt))

    def filter(self, x: float, dt: float) -> float:
        if self._prev_x is None:
            self._prev_x = x
            return self._x_lp.apply(x, 1.0)
        dx = (x - self._prev_x) / max(1e-4, dt)
        self._prev_x = x
        edx = self._dx_lp.apply(dx, self._alpha(self.d_cutoff, dt))
        cutoff = self.min_cutoff + self.beta * abs(edx)
        return self._x_lp.apply(x, self._alpha(cutoff, dt))


class _PointListFilter:
    def __init__(self, count: int, min_cutoff: float = 1.5, beta: float = 0.04) -> None:
        self.fx = [OneEuroFilter(min_cutoff, beta) for _ in range(count)]
        self.fy = [OneEuroFilter(min_cutoff, beta) for _ in range(count)]

    def update(self, pts: List[Point2D], dt: float, min_cutoff: float, beta: float) -> List[Point2D]:
        out: List[Point2D] = []
        for i, (px, py) in enumerate(pts):
            if i < len(self.fx):
                self.fx[i].min_cutoff = min_cutoff
                self.fx[i].beta = beta
                self.fy[i].min_cutoff = min_cutoff
                self.fy[i].beta = beta
                out.append((self.fx[i].filter(px, dt), self.fy[i].filter(py, dt)))
            else:
                out.append((px, py))
        return out


# ------------------------------------------------------------ Data Types ----
@dataclass
class HandState:
    handedness: str
    landmarks: List[Point2D]      # 21 pixel (x, y) coords
    palm_center: Point2D
    palm_radius: float
    wrist: Point2D
    fingertips: List[Point2D]     # thumb, index, middle, ring, pinky
    gesture: str                  # OPEN_PALM | FIST | PEACE | THWIP | PINCH | POINT | ROCK | FINGER_GUN | OK | THUMBS_UP | CLAW
    pinch_dist: float             # normalized pinch distance (thumb tip <-> index tip)
    pinch_strength: float         # 0.0 (open) .. 1.0 (tight pinch)
    pinch_point: Point2D          # midpoint between thumb tip & index tip
    angle_rad: float              # hand roll angle (wrist -> middle MCP)
    openness: float               # 0.0 (fist) .. 1.0 (wide open palm)
    index_dir: Point2D = (0.0, -1.0)
    velocity: Point2D = (0.0, 0.0)
    speed: float = 0.0
    depth_scale: float = 1.0      # >1 when hand moves closer to camera
    trail: List[Point2D] = field(default_factory=list)


@dataclass
class FaceState:
    bbox: Tuple[int, int, int, int]  # x, y, w, h
    left_eye: Point2D
    right_eye: Point2D
    nose_tip: Point2D
    mouth_center: Point2D
    forehead: Point2D
    jaw_width: float
    eye_dist: float
    emotion: str                  # NEUTRAL | HAPPY | SURPRISED | INTENSE | WINK | POWER SURGE | LASER FOCUS | SHOCK
    energy_boost: float           # 0.0 .. 1.0 intensity modifier driven by expression
    mouth_open: float             # 0.0 .. 1.0
    head_yaw: float = 0.0         # -1.0 (left) .. +1.0 (right)
    head_pitch: float = 0.0       # -1.0 (up) .. +1.0 (down)
    head_roll: float = 0.0        # radians tilt of eye line
    eyebrow_raise: float = 0.0
    smile_score: float = 0.0
    blink_left: float = 0.0
    blink_right: float = 0.0
    blendshapes: Dict[str, float] = field(default_factory=dict)


@dataclass
class TrackingResult:
    hands: List[HandState] = field(default_factory=list)
    face: Optional[FaceState] = None
    faces: List[FaceState] = field(default_factory=list)
    two_hand_dist: float = 0.0
    two_hand_vel: float = 0.0     # >0 pulling apart, <0 clapping together
    two_hand_center: Optional[Point2D] = None
    two_hand_combo: str = ""      # "" | ENERGY_SPHERE | PULL_APART | CLAP_SHOCKWAVE | DOUBLE_PINCH
    snap_triggered: bool = False
    snap_origin: Optional[Point2D] = None
    clap_triggered: bool = False
    motion_energy: float = 0.0    # 0.0 .. 1.0 global hand movement intensity


# ------------------------------------------------------ Gesture Logic ----
def _finger_curl(lm: List[Point2D], wrist: Point2D, mcp_idx: int, pip_idx: int, tip_idx: int) -> float:
    """Return continuous finger extension ratio: ~0.0 (curled fist) .. ~1.0 (straight)."""
    d_tip_w = _dist(lm[tip_idx], wrist)
    d_pip_w = max(8.0, _dist(lm[pip_idx], wrist))
    d_tip_mcp = _dist(lm[tip_idx], lm[mcp_idx])
    d_pip_mcp = max(6.0, _dist(lm[pip_idx], lm[mcp_idx]))

    # Ratio relative to wrist distance (>1.12 = extended, <0.95 = curled)
    r1 = (d_tip_w / d_pip_w - 0.86) / 0.44
    # Ratio relative to MCP-PIP length (>1.7 = straight, <1.1 = bent back toward palm)
    r2 = (d_tip_mcp / d_pip_mcp - 0.85) / 1.15
    return _clamp(0.65 * r1 + 0.35 * r2, 0.0, 1.0)


def classify_hand_gesture(lm: List[Point2D]) -> Tuple[str, float, float, float]:
    """Return (gesture_name, normalized_pinch_dist, pinch_strength_0_1, openness_0_1)."""
    wrist = lm[0]
    mid_mcp = lm[9]
    palm_sz = max(16.0, _dist(wrist, mid_mcp))

    idx_ext = _finger_curl(lm, wrist, 5, 6, 8)
    mid_ext = _finger_curl(lm, wrist, 9, 10, 12)
    ring_ext = _finger_curl(lm, wrist, 13, 14, 16)
    pinky_ext = _finger_curl(lm, wrist, 17, 18, 20)

    # Thumb extension measured relative to both pinky MCP and index MCP (orientation invariant)
    thumb_spread = _dist(lm[4], lm[17]) / palm_sz
    thumb_out = _dist(lm[4], lm[5]) / palm_sz
    thumb_up = (thumb_spread > 1.02) or (thumb_out > 0.72)

    idx_up = idx_ext > 0.60
    mid_up = mid_ext > 0.60
    ring_up = ring_ext > 0.58
    pinky_up = pinky_ext > 0.58

    pinch_norm = _dist(lm[4], lm[8]) / palm_sz
    pinch_strength = _clamp((0.85 - pinch_norm) / 0.62, 0.0, 1.0)

    # Continuous openness blends all 5 fingers
    thumb_val = _clamp((thumb_spread - 0.55) / 0.75, 0.0, 1.0)
    openness = _clamp((idx_ext + mid_ext + ring_ext + pinky_ext + thumb_val) / 5.0, 0.0, 1.0)

    ext_count = int(idx_up) + int(mid_up) + int(ring_up) + int(pinky_up)
    curled_all = (not idx_up and not mid_up and not ring_up and not pinky_up)

    # Check OK sign (tight thumb-index loop while middle, ring, pinky stay clearly extended)
    if pinch_norm < 0.36 and mid_up and ring_up and pinky_up:
        return ("OK", pinch_norm, pinch_strength, openness)

    # Precision PINCH (thumb + index touching or nearly touching, NOT a closed fist)
    if pinch_norm < 0.35 and ext_count >= 1 and (mid_ext > 0.45 or ring_ext > 0.45 or pinky_ext > 0.45):
        return ("PINCH", pinch_norm, pinch_strength, openness)

    # Thumbs up: thumb clearly pointing up above wrist/index MCP while all 4 fingers genuinely curled
    thumb_above = (lm[4][1] < lm[2][1] - palm_sz * 0.25) and (lm[4][1] < lm[5][1] - palm_sz * 0.15)
    tightly_curled = all(e < 0.38 for e in (idx_ext, mid_ext, ring_ext, pinky_ext))
    if tightly_curled and thumb_up and thumb_above:
        return ("THUMBS_UP", pinch_norm, pinch_strength, openness)

    # Spider-Man THWIP vs ROCK (index + pinky up, middle + ring down)
    if idx_up and pinky_up and not mid_up and not ring_up:
        return ("THWIP" if thumb_up else "ROCK", pinch_norm, pinch_strength, openness)

    # Finger gun (thumb + index clearly out, others curled)
    if idx_up and thumb_up and thumb_out > 0.72 and not mid_up and not ring_up and not pinky_up:
        return ("FINGER_GUN", pinch_norm, pinch_strength, openness)

    # Peace / Victory sign
    if idx_up and mid_up and not ring_up and not pinky_up:
        return ("PEACE", pinch_norm, pinch_strength, openness)

    # Single-finger point / beam aim
    if idx_up and not mid_up and not ring_up and not pinky_up:
        return ("POINT", pinch_norm, pinch_strength, openness)

    # Half-curved telekinetic CLAW (all fingers partially extended, like holding a sphere)
    mean_ext = 0.25 * (idx_ext + mid_ext + ring_ext + pinky_ext)
    if 0.32 <= mean_ext <= 0.68 and all(0.24 <= e <= 0.78 for e in (idx_ext, mid_ext, ring_ext, pinky_ext)):
        return ("CLAW", pinch_norm, pinch_strength, openness)

    if ext_count >= 4 or openness > 0.74:
        return ("OPEN_PALM", pinch_norm, pinch_strength, openness)
    if curled_all or openness < 0.28:
        return ("FIST", pinch_norm, pinch_strength, openness)
    return ("OPEN_PALM" if ext_count >= 3 else "FIST", pinch_norm, pinch_strength, openness)


def classify_emotion(blend: Dict[str, float]) -> Tuple[str, float, float, float, float, float, float]:
    """Return (emotion, energy_boost, mouth_open, eyebrow_raise, smile, blink_l, blink_r)."""
    smile = 0.5 * (blend.get("mouthSmileLeft", 0.0) + blend.get("mouthSmileRight", 0.0))
    jaw_open = blend.get("jawOpen", 0.0)
    brow_up = blend.get("browInnerUp", 0.0)
    brow_down = 0.5 * (blend.get("browDownLeft", 0.0) + blend.get("browDownRight", 0.0))
    eye_wide = 0.5 * (blend.get("eyeWideLeft", 0.0) + blend.get("eyeWideRight", 0.0))
    eye_squint = 0.5 * (blend.get("eyeSquintLeft", 0.0) + blend.get("eyeSquintRight", 0.0))
    blink_l = blend.get("eyeBlinkLeft", 0.0)
    blink_r = blend.get("eyeBlinkRight", 0.0)

    boost = _clamp(max(smile, jaw_open * 1.25, brow_down * 1.35, eye_wide * 1.15, eye_squint * 1.05), 0.0, 1.0)

    if eye_wide > 0.34 and jaw_open > 0.32:
        return ("SHOCK", min(1.0, max(eye_wide, jaw_open) * 1.35), jaw_open, brow_up, smile, blink_l, blink_r)
    if jaw_open > 0.42:
        return ("POWER SURGE", min(1.0, jaw_open * 1.35), jaw_open, brow_up, smile, blink_l, blink_r)
    if abs(blink_l - blink_r) > 0.38 and max(blink_l, blink_r) > 0.48:
        return ("WINK", max(boost, 0.58), jaw_open, brow_up, smile, blink_l, blink_r)
    if brow_down > 0.30 and eye_squint > 0.25:
        return ("LASER FOCUS", min(1.0, (brow_down + eye_squint) * 0.9), jaw_open, brow_up, smile, blink_l, blink_r)
    if eye_wide > 0.32 or (brow_up > 0.42 and jaw_open > 0.16):
        return ("SURPRISED", max(boost, 0.55), jaw_open, brow_up, smile, blink_l, blink_r)
    if brow_down > 0.28:
        return ("INTENSE", min(1.0, brow_down * 1.45), jaw_open, brow_up, smile, blink_l, blink_r)
    if smile > 0.34:
        return ("HAPPY", min(1.0, smile * 1.25), jaw_open, brow_up, smile, blink_l, blink_r)
    return ("NEUTRAL", boost * 0.38, jaw_open, brow_up, smile, blink_l, blink_r)


class _TrackedHandSlot:
    """Stores One-Euro filter, motion trail, velocity, and gesture debounce for one hand."""

    def __init__(self, slot_id: str, handedness: str, pts: List[Point2D]) -> None:
        self.slot_id = slot_id
        self.handedness = handedness
        self.filter = _PointListFilter(len(pts), min_cutoff=1.4, beta=0.04)
        self.last_pts = pts
        self.last_palm = pts[9]
        self.prev_palm = pts[9]
        self.velocity: Point2D = (0.0, 0.0)
        self.trail: Deque[Point2D] = collections.deque(maxlen=14)
        self.gesture_hist: Deque[str] = collections.deque(maxlen=4)
        self.stable_gesture = "OPEN_PALM"
        self.prev_pinch_strength = 0.0
        self.last_state: Optional[HandState] = None
        self.missing_frames = 0

    def push_gesture(self, raw_gesture: str) -> str:
        # Fast-track crisp action gestures so snaps/pinches/thwips feel instantaneous
        if raw_gesture in ("PINCH", "OK", "THWIP", "FINGER_GUN"):
            self.gesture_hist.append(raw_gesture)
            self.gesture_hist.append(raw_gesture)
        else:
            self.gesture_hist.append(raw_gesture)
        counts: Dict[str, int] = {}
        for g in self.gesture_hist:
            counts[g] = counts.get(g, 0) + 1
        self.stable_gesture = max(counts.items(), key=lambda kv: kv[1])[0]
        return self.stable_gesture


class MarvelTracker:
    """Thread-safe wrapper for MediaPipe HandLandmarker & FaceLandmarker with One-Euro smoothing & motion tracking."""

    def __init__(self, max_hands: int = 4, max_faces: int = 2, smooth_alpha: float = 0.50) -> None:
        self.smooth_alpha = smooth_alpha
        self.split_mode: bool = False  # True in Battle Mode: also runs left/right half crops for rock-solid P2 tracking
        self._hand_landmarker: Optional[mp_vision.HandLandmarker] = None
        self._face_landmarker: Optional[mp_vision.FaceLandmarker] = None
        self.ready = False
        self.error: Optional[str] = None

        self._hand_slots: Dict[str, _TrackedHandSlot] = {}
        self._next_hand_id = 0
        self._face_slots: Dict[int, Tuple[_PointListFilter, FaceState, int]] = {}
        self._next_face_id = 0

        self._prev_t = time.perf_counter()
        self._prev_two_hand_dist: Optional[float] = None
        self._snap_cooldown = 0
        self._clap_cooldown = 0

        self._init_models(max_hands, max_faces)

    def _init_models(self, max_hands: int, max_faces: int) -> None:
        mdir = _models_dir()
        hand_path = os.path.join(mdir, "hand_landmarker.task")
        face_path = os.path.join(mdir, "face_landmarker.task")

        if not os.path.isfile(hand_path) or not os.path.isfile(face_path):
            self.error = f"Missing MediaPipe models in {mdir}"
            return

        try:
            hand_opts = mp_vision.HandLandmarkerOptions(
                base_options=mp_python.BaseOptions(model_asset_path=hand_path),
                running_mode=mp_vision.RunningMode.IMAGE,
                num_hands=max_hands,
                min_hand_detection_confidence=0.30,
                min_hand_presence_confidence=0.30,
                min_tracking_confidence=0.32,
            )
            self._hand_landmarker = mp_vision.HandLandmarker.create_from_options(hand_opts)

            face_opts = mp_vision.FaceLandmarkerOptions(
                base_options=mp_python.BaseOptions(model_asset_path=face_path),
                running_mode=mp_vision.RunningMode.IMAGE,
                output_face_blendshapes=True,
                num_faces=max_faces,
                min_face_detection_confidence=0.30,
                min_face_presence_confidence=0.30,
                min_tracking_confidence=0.32,
            )
            self._face_landmarker = mp_vision.FaceLandmarker.create_from_options(face_opts)
            self.ready = True
        except Exception as exc:
            self.error = str(exc)
            self.ready = False

    def _filter_params(self) -> Tuple[float, float]:
        # Map slider smooth_alpha (0.15=ultra smooth .. 0.95=ultra snappy) into One-Euro params
        a = _clamp(self.smooth_alpha, 0.10, 0.98)
        min_cutoff = 0.65 + a * 3.1
        beta = 0.015 + a * 0.085
        return min_cutoff, beta

    def _match_slot(self, label: str, palm: Point2D, used: set[str], raw_pts: List[Point2D]) -> _TrackedHandSlot:
        best_id: Optional[str] = None
        best_d = 1e9
        for sid, slot in self._hand_slots.items():
            if sid in used:
                continue
            d = _dist(slot.last_palm, palm)
            # Mild preference for matching handedness label
            score = d * (0.72 if slot.handedness == label else 1.15)
            if score < best_d and d < 260.0:
                best_d = score
                best_id = sid
        if best_id is not None:
            slot = self._hand_slots[best_id]
            slot.handedness = label
            return slot
        sid = f"{label}_{self._next_hand_id}"
        self._next_hand_id += 1
        slot = _TrackedHandSlot(sid, label, raw_pts)
        self._hand_slots[sid] = slot
        return slot

    def _collect_hand_detections(
        self,
        rgb: np.ndarray,
        mp_img: mp.Image,
        w: int,
        h: int,
    ) -> List[Tuple[str, List[Point2D], Point2D]]:
        """Detect hands on full frame, plus left/right half crops when split_mode is enabled."""
        found: List[Tuple[str, List[Point2D], Point2D]] = []
        palm_idx = (0, 5, 9, 13, 17)

        def _append_unique(label: str, pts: List[Point2D]) -> None:
            palm = (
                sum(pts[k][0] for k in palm_idx) / len(palm_idx),
                sum(pts[k][1] for k in palm_idx) / len(palm_idx),
            )
            min_dup_d = max(42.0, min(w, h) * 0.085)
            for _el, _ep, epalm in found:
                if _dist(epalm, palm) < min_dup_d:
                    return
            found.append((label, pts, palm))

        if self._hand_landmarker is None:
            return found

        h_out = self._hand_landmarker.detect(mp_img)
        for i, lms in enumerate(h_out.hand_landmarks):
            label = h_out.handedness[i][0].category_name if i < len(h_out.handedness) else f"H{i}"
            _append_unique(label, [(p.x * w, p.y * h) for p in lms])

        # Split-frame fallback: dramatically boosts P1/P2 hand detection when two people share one camera!
        if self.split_mode and len(found) < 4:
            mid = w // 2
            pad = max(24, int(w * 0.08))
            crops = [
                (0, min(w, mid + pad)),
                (max(0, mid - pad), w),
            ]
            for x0, x1 in crops:
                cw = x1 - x0
                if cw < 64:
                    continue
                sub_rgb = np.ascontiguousarray(rgb[:, x0:x1])
                sub_img = mp.Image(image_format=mp.ImageFormat.SRGB, data=sub_rgb)
                sub_out = self._hand_landmarker.detect(sub_img)
                for i, lms in enumerate(sub_out.hand_landmarks):
                    label = sub_out.handedness[i][0].category_name if i < len(sub_out.handedness) else f"H{i}"
                    _append_unique(label, [(x0 + p.x * cw, p.y * h) for p in lms])

        return found

    def _collect_face_detections(
        self,
        rgb: np.ndarray,
        mp_img: mp.Image,
        w: int,
        h: int,
    ) -> List[Tuple[List[Point2D], Tuple[int, int, int, int], Dict[str, float]]]:
        """Detect faces on full frame, plus left/right half crops when fewer than 2 faces found in split_mode."""
        key_idx = (33, 133, 362, 263, 13, 14, 1, 10, 234, 454, 152)
        found: List[Tuple[List[Point2D], Tuple[int, int, int, int], Dict[str, float]]] = []

        def _extract_blend(face_blend_list, idx: int) -> Dict[str, float]:
            bd: Dict[str, float] = {}
            if face_blend_list and idx < len(face_blend_list):
                for cat in face_blend_list[idx]:
                    bd[cat.category_name] = float(cat.score)
            return bd

        def _append_unique_face(raw_key: List[Point2D], bbox: Tuple[int, int, int, int], blend: Dict[str, float]) -> None:
            nose = raw_key[6]
            min_dup_d = max(55.0, min(w, h) * 0.12)
            for e_key, _eb, _ebd in found:
                if _dist(e_key[6], nose) < min_dup_d:
                    return
            found.append((raw_key, bbox, blend))

        if self._face_landmarker is None:
            return found

        f_out = self._face_landmarker.detect(mp_img)
        for fi, flm in enumerate(f_out.face_landmarks or []):
            raw_key = [(flm[k].x * w, flm[k].y * h) for k in key_idx]
            xs = [p.x * w for p in flm]
            ys = [p.y * h for p in flm]
            bbox = (
                int(max(0, min(xs))), int(max(0, min(ys))),
                max(1, int(min(w - 1, max(xs)) - max(0, min(xs)))),
                max(1, int(min(h - 1, max(ys)) - max(0, min(ys)))),
            )
            _append_unique_face(raw_key, bbox, _extract_blend(f_out.face_blendshapes, fi))

        # Split-frame fallback guarantees Player 2's face is picked up even if farther back or dimmer!
        if self.split_mode and len(found) < 2:
            mid = w // 2
            pad = max(24, int(w * 0.08))
            for x0, x1 in ((0, min(w, mid + pad)), (max(0, mid - pad), w)):
                cw = x1 - x0
                if cw < 64:
                    continue
                sub_rgb = np.ascontiguousarray(rgb[:, x0:x1])
                sub_img = mp.Image(image_format=mp.ImageFormat.SRGB, data=sub_rgb)
                sub_out = self._face_landmarker.detect(sub_img)
                for fi, flm in enumerate(sub_out.face_landmarks or []):
                    raw_key = [(x0 + flm[k].x * cw, flm[k].y * h) for k in key_idx]
                    xs = [x0 + p.x * cw for p in flm]
                    ys = [p.y * h for p in flm]
                    bbox = (
                        int(max(0, min(xs))), int(max(0, min(ys))),
                        max(1, int(min(w - 1, max(xs)) - max(0, min(xs)))),
                        max(1, int(min(h - 1, max(ys)) - max(0, min(ys)))),
                    )
                    _append_unique_face(raw_key, bbox, _extract_blend(sub_out.face_blendshapes, fi))

        return found

    def process(self, bgr_frame: np.ndarray) -> TrackingResult:
        res = TrackingResult()
        if not self.ready:
            return res

        now = time.perf_counter()
        dt = _clamp(now - self._prev_t, 0.005, 0.08)
        self._prev_t = now
        min_cutoff, beta = self._filter_params()

        h, w = bgr_frame.shape[:2]
        rgb = cv2.cvtColor(bgr_frame, cv2.COLOR_BGR2RGB)
        mp_img = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)

        if self._snap_cooldown > 0:
            self._snap_cooldown -= 1
        if self._clap_cooldown > 0:
            self._clap_cooldown -= 1

        # ------------------------------------------------------- Hands ----
        if self._hand_landmarker is not None:
            hand_dets = self._collect_hand_detections(rgb, mp_img, w, h)
            used_slots: set[str] = set()
            palm_idx = (0, 5, 9, 13, 17)

            for label, raw_pts, raw_palm in hand_dets:
                slot = self._match_slot(label, raw_palm, used_slots, raw_pts)
                used_slots.add(slot.slot_id)
                slot.missing_frames = 0

                pts = slot.filter.update(raw_pts, dt, min_cutoff, beta)
                slot.last_pts = pts

                px = sum(pts[k][0] for k in palm_idx) / len(palm_idx)
                py = sum(pts[k][1] for k in palm_idx) / len(palm_idx)
                palm_center = (px, py)
                palm_r = max(24.0, _dist(pts[0], pts[9]) * 0.95)
                depth_scale = _clamp(palm_r / (min(w, h) * 0.125), 0.60, 1.85)
                angle = math.atan2(pts[9][1] - pts[0][1], pts[9][0] - pts[0][0])
                tips = [pts[4], pts[8], pts[12], pts[16], pts[20]]
                idx_dir = _normalize(pts[8][0] - pts[5][0], pts[8][1] - pts[5][1])

                # Smoothed velocity & motion trail
                vx_raw = (px - slot.prev_palm[0]) / dt
                vy_raw = (py - slot.prev_palm[1]) / dt
                slot.velocity = (
                    0.55 * vx_raw + 0.45 * slot.velocity[0],
                    0.55 * vy_raw + 0.45 * slot.velocity[1],
                )
                speed = math.hypot(slot.velocity[0], slot.velocity[1])
                slot.prev_palm = slot.last_palm
                slot.last_palm = palm_center
                slot.trail.append(palm_center)

                raw_gesture, pinch_norm, pinch_strength, openness = classify_hand_gesture(pts)
                gesture = slot.push_gesture(raw_gesture)
                pinch_pt = ((pts[4][0] + pts[8][0]) * 0.5, (pts[4][1] + pts[8][1]) * 0.5)

                # Detect crisp snap / pinch release
                if (
                    slot.prev_pinch_strength > 0.72
                    and pinch_strength < 0.34
                    and self._snap_cooldown == 0
                ):
                    res.snap_triggered = True
                    res.snap_origin = pinch_pt
                    self._snap_cooldown = 16
                slot.prev_pinch_strength = pinch_strength

                hs = HandState(
                    handedness=label,
                    landmarks=pts,
                    palm_center=palm_center,
                    palm_radius=palm_r,
                    wrist=pts[0],
                    fingertips=tips,
                    gesture=gesture,
                    pinch_dist=pinch_norm,
                    pinch_strength=pinch_strength,
                    pinch_point=pinch_pt,
                    angle_rad=angle,
                    openness=openness,
                    index_dir=idx_dir,
                    velocity=slot.velocity,
                    speed=speed,
                    depth_scale=depth_scale,
                    trail=list(slot.trail),
                )
                slot.last_state = hs
                res.hands.append(hs)

            # Temporal persistence for brief 1-2 frame dropouts (prevents flicker during fast swings)
            for sid in list(self._hand_slots.keys()):
                if sid not in used_slots:
                    slot = self._hand_slots[sid]
                    slot.missing_frames += 1
                    if slot.missing_frames <= 2 and slot.last_state is not None:
                        res.hands.append(slot.last_state)
                    elif slot.missing_frames > 4:
                        del self._hand_slots[sid]

            if res.hands:
                max_spd = max(hnd.speed for hnd in res.hands)
                res.motion_energy = _clamp(max_spd / 780.0, 0.0, 1.0)

            # Two-hand combos & velocity
            if len(res.hands) >= 2:
                h0, h1 = res.hands[0], res.hands[1]
                d = _dist(h0.palm_center, h1.palm_center)
                res.two_hand_dist = d
                res.two_hand_center = (
                    (h0.palm_center[0] + h1.palm_center[0]) * 0.5,
                    (h0.palm_center[1] + h1.palm_center[1]) * 0.5,
                )
                if self._prev_two_hand_dist is not None:
                    res.two_hand_vel = (d - self._prev_two_hand_dist) / dt
                self._prev_two_hand_dist = d

                ref_r = max(40.0, 0.5 * (h0.palm_radius + h1.palm_radius))
                if d < ref_r * 1.45 and res.two_hand_vel < -420.0 and self._clap_cooldown == 0:
                    res.two_hand_combo = "CLAP_SHOCKWAVE"
                    res.clap_triggered = True
                    res.snap_triggered = True
                    res.snap_origin = res.two_hand_center
                    self._clap_cooldown = 22
                elif h0.pinch_strength > 0.65 and h1.pinch_strength > 0.65:
                    res.two_hand_combo = "DOUBLE_PINCH"
                elif d < ref_r * 2.35:
                    res.two_hand_combo = "ENERGY_SPHERE"
                elif res.two_hand_vel > 360.0 and d < min(w, h) * 0.85:
                    res.two_hand_combo = "PULL_APART"
            else:
                self._prev_two_hand_dist = None

        # ------------------------------------------------------- Faces ----
        if self._face_landmarker is not None:
            face_dets = self._collect_face_detections(rgb, mp_img, w, h)
            key_idx = (33, 133, 362, 263, 13, 14, 1, 10, 234, 454, 152)
            used_fids: set[int] = set()
            detected_faces: List[FaceState] = []

            for raw_key, bbox, blend in face_dets:
                raw_nose = raw_key[6]

                # Match to nearest active face slot for stable smoothing across 2 players
                best_fid: Optional[int] = None
                best_d = 1e9
                for fid, (_flt, last_fs, _miss) in self._face_slots.items():
                    if fid in used_fids:
                        continue
                    d = _dist(last_fs.nose_tip, raw_nose)
                    if d < best_d and d < max(w, h) * 0.28:
                        best_d = d
                        best_fid = fid
                if best_fid is None:
                    best_fid = self._next_face_id
                    self._next_face_id += 1
                    flt = _PointListFilter(len(key_idx), min_cutoff=1.3, beta=0.025)
                else:
                    flt = self._face_slots[best_fid][0]
                used_fids.add(best_fid)

                sm_key = flt.update(raw_key, dt, min_cutoff * 0.85, beta * 0.6)
                l_eye = ((sm_key[0][0] + sm_key[1][0]) * 0.5, (sm_key[0][1] + sm_key[1][1]) * 0.5)
                r_eye = ((sm_key[2][0] + sm_key[3][0]) * 0.5, (sm_key[2][1] + sm_key[3][1]) * 0.5)
                mouth = ((sm_key[4][0] + sm_key[5][0]) * 0.5, (sm_key[4][1] + sm_key[5][1]) * 0.5)
                nose = sm_key[6]
                forehead = sm_key[7]
                l_cheek = sm_key[8]
                r_cheek = sm_key[9]
                chin = sm_key[10]

                eye_dist = max(20.0, _dist(l_eye, r_eye))
                jaw_w = max(40.0, _dist(l_cheek, r_cheek))
                eye_mid = ((l_eye[0] + r_eye[0]) * 0.5, (l_eye[1] + r_eye[1]) * 0.5)

                head_roll = math.atan2(r_eye[1] - l_eye[1], r_eye[0] - l_eye[0])
                head_yaw = _clamp((nose[0] - eye_mid[0]) / max(12.0, jaw_w * 0.28), -1.0, 1.0)
                face_h = max(30.0, _dist(forehead, chin))
                head_pitch = _clamp(((nose[1] - eye_mid[1]) / face_h - 0.30) * 3.8, -1.0, 1.0)

                emotion, boost, mouth_open, brow_up, smile, blink_l, blink_r = classify_emotion(blend)

                fs = FaceState(
                    bbox=bbox,
                    left_eye=l_eye,
                    right_eye=r_eye,
                    nose_tip=nose,
                    mouth_center=mouth,
                    forehead=forehead,
                    jaw_width=jaw_w,
                    eye_dist=eye_dist,
                    emotion=emotion,
                    energy_boost=boost,
                    mouth_open=mouth_open,
                    head_yaw=head_yaw,
                    head_pitch=head_pitch,
                    head_roll=head_roll,
                    eyebrow_raise=brow_up,
                    smile_score=smile,
                    blink_left=blink_l,
                    blink_right=blink_r,
                    blendshapes=blend,
                )
                self._face_slots[best_fid] = (flt, fs, 0)
                detected_faces.append(fs)

            # Brief temporal persistence per face slot
            for fid in list(self._face_slots.keys()):
                if fid not in used_fids:
                    flt, last_fs, miss = self._face_slots[fid]
                    miss += 1
                    if miss <= 3:
                        self._face_slots[fid] = (flt, last_fs, miss)
                        detected_faces.append(last_fs)
                    elif miss > 6:
                        del self._face_slots[fid]

            detected_faces.sort(key=lambda f: f.nose_tip[0])
            res.faces = detected_faces
            if detected_faces:
                res.face = max(detected_faces, key=lambda f: f.jaw_width)

        return res

    def close(self) -> None:
        if self._hand_landmarker is not None:
            try:
                self._hand_landmarker.close()
            except Exception:
                pass
            self._hand_landmarker = None
        if self._face_landmarker is not None:
            try:
                self._face_landmarker.close()
            except Exception:
                pass
            self._face_landmarker = None
