"""Hollywood-style additive bloom, motion-reactive & gesture-driven Marvel VFX renderer.

Upgraded features:
- Half-res multi-tier cinematic bloom (wider, silkier halo + faster frame rate)
- Camera micro-shake + subtle RGB chromatic split on snaps, claps, thunder & punches
- Tapered motion-ribbon trails driven by real hand velocity
- Continuous pinch interactions across ALL 7 heroes (focus orbs, portals, wireframe cube, singularity)
- Aimed directional beams for POINT / FINGER_GUN / THWIP gestures
- Two-hand combo VFX (ENERGY_SPHERE core, PULL_APART rift, CLAP_SHOCKWAVE, DOUBLE_PINCH tether)
- Head-roll-aligned masks, visors, crowns, eye flares & mouth-open Overdrive surges
- 3D depth-sorted Infinity Stones + glowing disintegration embers
"""

from __future__ import annotations

import math
import random
import time
from dataclasses import dataclass
from typing import List, Optional, Tuple

import cv2
import numpy as np

from costumes import draw_hero_costume
from tracker import FaceState, HandState, Point2D, TrackingResult

EFFECT_LIST: List[Tuple[str, str, str, str]] = [
    ("doctor_strange", "Doctor Strange", "Shield, Sling Ring & Time Rune", "#f59e0b"),
    ("doctor_doom", "Doctor Doom", "Emerald Aura, Mask & Singularity", "#10b981"),
    ("iron_man", "Iron Man", "Repulsor, Holo-Cube & J.A.R.V.I.S.", "#22d3ee"),
    ("thor", "Thor", "Fractal Lightning & Storm Beam", "#60a5fa"),
    ("scarlet_witch", "Scarlet Witch", "Chaos Hex, Ribbons & Grip", "#f43f5e"),
    ("spider_man", "Spider-Man", "Web Shooter, Splat & Sense", "#e2e8f0"),
    ("infinity", "Infinity Snap", "3D Stones & Cosmic Shockwave", "#eab308"),
    ("auto", "Auto Gesture", "Hands & Face Switch Hero!", "#a855f7"),
]

# Infinity stone BGR colors (Space, Mind, Reality, Power, Time, Soul)
INFINITY_STONES_BGR = [
    (255, 195, 45),   # Space (Blue)
    (45, 228, 255),   # Mind (Yellow)
    (60, 38, 255),    # Reality (Red)
    (255, 48, 200),   # Power (Purple)
    (55, 242, 95),    # Time (Green)
    (32, 148, 255),   # Soul (Orange)
]


@dataclass
class Particle:
    x: float
    y: float
    vx: float
    vy: float
    life: float
    max_life: float
    size: float
    color_bgr: Tuple[int, int, int]
    gravity: float = 0.0
    drag: float = 0.96
    spark_streak: bool = False


@dataclass
class Shockwave:
    x: float
    y: float
    radius: float
    max_radius: float
    color_bgr: Tuple[int, int, int]
    life: float
    max_life: float


def _rot_poly(cx: float, cy: float, radius: float, sides: int, angle: float) -> np.ndarray:
    pts = []
    for i in range(sides):
        a = angle + (2.0 * math.pi * i) / sides
        pts.append([int(round(cx + math.cos(a) * radius)), int(round(cy + math.sin(a) * radius))])
    return np.array(pts, dtype=np.int32)


def _rot_pt(cx: float, cy: float, ox: float, oy: float, angle: float) -> Tuple[int, int]:
    ca, sa = math.cos(angle), math.sin(angle)
    return (int(round(cx + ox * ca - oy * sa)), int(round(cy + ox * sa + oy * ca)))


def _draw_energy_trail(
    layer: np.ndarray,
    trail: List[Point2D],
    color_bgr: Tuple[int, int, int],
    core_bgr: Tuple[int, int, int] = (255, 255, 255),
    max_thick: int = 10,
) -> None:
    if len(trail) < 3:
        return
    n = len(trail)
    for i in range(1, n):
        t = i / float(n - 1)
        p0 = (int(trail[i - 1][0]), int(trail[i - 1][1]))
        p1 = (int(trail[i][0]), int(trail[i][1]))
        if math.hypot(p1[0] - p0[0], p1[1] - p0[1]) < 2.0:
            continue
        col = tuple(int(c * t * 0.92) for c in color_bgr)
        th = max(1, int(round(max_thick * t)))
        cv2.line(layer, p0, p1, col, th + 2, cv2.LINE_AA)
        if t > 0.45:
            ccol = tuple(int(c * t) for c in core_bgr)
            cv2.line(layer, p0, p1, ccol, max(1, th // 2), cv2.LINE_AA)


def _draw_lightning_bolt(
    layer: np.ndarray,
    p1: Point2D,
    p2: Point2D,
    color_bgr: Tuple[int, int, int],
    core_bgr: Tuple[int, int, int] = (255, 255, 255),
    segments: int = 10,
    jitter: float = 22.0,
    thickness: int = 3,
    branch_prob: float = 0.25,
) -> None:
    dx = p2[0] - p1[0]
    dy = p2[1] - p1[1]
    length = math.hypot(dx, dy)
    if length < 6:
        return
    nx, ny = -dy / length, dx / length
    pts = [(int(p1[0]), int(p1[1]))]
    for i in range(1, segments):
        t = i / float(segments)
        envelope = math.sin(t * math.pi)
        off = random.uniform(-jitter, jitter) * envelope
        px = p1[0] + dx * t + nx * off
        py = p1[1] + dy * t + ny * off
        pts.append((int(px), int(py)))
        if branch_prob > 0 and random.random() < branch_prob:
            b_ang = math.atan2(dy, dx) + random.uniform(-0.95, 0.95)
            b_len = length * random.uniform(0.18, 0.38)
            bp = (px + math.cos(b_ang) * b_len, py + math.sin(b_ang) * b_len)
            _draw_lightning_bolt(
                layer, (px, py), bp, color_bgr, core_bgr,
                segments=5, jitter=jitter * 0.55,
                thickness=max(1, thickness - 1), branch_prob=0.0,
            )
    pts.append((int(p2[0]), int(p2[1])))
    arr = np.array(pts, dtype=np.int32)
    outer_col = tuple(int(c * 0.55) for c in color_bgr)
    cv2.polylines(layer, [arr], False, outer_col, thickness + 5, cv2.LINE_AA)
    cv2.polylines(layer, [arr], False, color_bgr, thickness + 2, cv2.LINE_AA)
    cv2.polylines(layer, [arr], False, core_bgr, max(1, thickness - 1), cv2.LINE_AA)


def _draw_bezier_tendril(
    layer: np.ndarray,
    p0: Point2D,
    p2: Point2D,
    wave_phase: float,
    color_bgr: Tuple[int, int, int],
    core_bgr: Tuple[int, int, int] = (255, 225, 238),
    thickness: int = 3,
    amp: float = 28.0,
) -> None:
    dx, dy = p2[0] - p0[0], p2[1] - p0[1]
    length = max(1.0, math.hypot(dx, dy))
    nx, ny = -dy / length, dx / length
    c1 = (p0[0] + dx * 0.33 + nx * math.sin(wave_phase) * amp, p0[1] + dy * 0.33 + ny * math.sin(wave_phase) * amp)
    c2 = (p0[0] + dx * 0.66 - nx * math.cos(wave_phase * 1.25) * amp, p0[1] + dy * 0.66 - ny * math.cos(wave_phase * 1.25) * amp)
    ts = np.linspace(0.0, 1.0, 18)
    pts = []
    for t in ts:
        mt = 1.0 - t
        x = mt**3 * p0[0] + 3 * mt**2 * t * c1[0] + 3 * mt * t**2 * c2[0] + t**3 * p2[0]
        y = mt**3 * p0[1] + 3 * mt**2 * t * c1[1] + 3 * mt * t**2 * c2[1] + t**3 * p2[1]
        pts.append([int(x), int(y)])
    arr = np.array(pts, dtype=np.int32)
    outer = tuple(int(c * 0.5) for c in color_bgr)
    cv2.polylines(layer, [arr], False, outer, thickness + 5, cv2.LINE_AA)
    cv2.polylines(layer, [arr], False, color_bgr, thickness + 1, cv2.LINE_AA)
    cv2.polylines(layer, [arr], False, core_bgr, max(1, thickness - 1), cv2.LINE_AA)


def _draw_beam(
    layer: np.ndarray,
    origin: Point2D,
    direction: Point2D,
    length: float,
    color_bgr: Tuple[int, int, int],
    core_bgr: Tuple[int, int, int] = (255, 255, 255),
    width: int = 8,
    phase: float = 0.0,
) -> Point2D:
    ux, uy = direction
    end = (origin[0] + ux * length, origin[1] + uy * length)
    p0 = (int(origin[0]), int(origin[1]))
    p1 = (int(end[0]), int(end[1]))
    outer = tuple(int(c * 0.45) for c in color_bgr)
    cv2.line(layer, p0, p1, outer, width + 14, cv2.LINE_AA)
    cv2.line(layer, p0, p1, color_bgr, width + 5, cv2.LINE_AA)
    cv2.line(layer, p0, p1, core_bgr, max(2, width // 2), cv2.LINE_AA)
    # Pulse rings traveling along beam
    for k in range(3):
        t = ((phase * 1.8 + k / 3.0) % 1.0)
        rx = int(origin[0] + ux * length * t)
        ry = int(origin[1] + uy * length * t)
        rr = int(width * (1.2 + 0.8 * (1.0 - t)))
        cv2.circle(layer, (rx, ry), rr, color_bgr, 2, cv2.LINE_AA)
    cv2.circle(layer, p0, width + 6, color_bgr, -1, cv2.LINE_AA)
    cv2.circle(layer, p0, max(4, width // 2 + 2), core_bgr, -1, cv2.LINE_AA)
    return end


def _draw_holo_cube(
    layer: np.ndarray,
    cx: float,
    cy: float,
    size: float,
    rx: float,
    ry: float,
    color_bgr: Tuple[int, int, int],
    core_bgr: Tuple[int, int, int] = (255, 255, 255),
) -> None:
    """Project and draw a rotating 3D holographic wireframe cube."""
    verts = [(-1, -1, -1), (1, -1, -1), (1, 1, -1), (-1, 1, -1),
             (-1, -1, 1), (1, -1, 1), (1, 1, 1), (-1, 1, 1)]
    edges = [(0, 1), (1, 2), (2, 3), (3, 0),
             (4, 5), (5, 6), (6, 7), (7, 4),
             (0, 4), (1, 5), (2, 6), (3, 7)]
    crx, srx = math.cos(rx), math.sin(rx)
    cry, sry = math.cos(ry), math.sin(ry)
    proj = []
    for vx, vy, vz in verts:
        # Rotate Y then X
        x1 = vx * cry + vz * sry
        z1 = -vx * sry + vz * cry
        y2 = vy * crx - z1 * srx
        z2 = vy * srx + z1 * crx
        persp = 3.2 / (3.8 + z2)
        proj.append((int(cx + x1 * size * persp), int(cy + y2 * size * persp)))
    for a, b in edges:
        cv2.line(layer, proj[a], proj[b], color_bgr, 2, cv2.LINE_AA)
    for px, py in proj:
        cv2.circle(layer, (px, py), 3, core_bgr, -1, cv2.LINE_AA)


def _draw_eye_flare(
    glow: np.ndarray,
    face: FaceState,
    color_bgr: Tuple[int, int, int],
    core_bgr: Tuple[int, int, int] = (255, 255, 255),
    boost: float = 1.0,
) -> None:
    """Draw head-roll-aligned cinematic glowing eyes with anamorphic horizontal lens flares."""
    rad = max(5, int(face.eye_dist * 0.14 * (0.9 + 0.42 * boost)))
    ca, sa = math.cos(face.head_roll), math.sin(face.head_roll)
    streak = int(rad * (3.4 + 2.8 * boost))
    for ex, ey in (face.left_eye, face.right_eye):
        ix, iy = int(ex), int(ey)
        cv2.circle(glow, (ix, iy), rad + 4, color_bgr, -1, cv2.LINE_AA)
        cv2.circle(glow, (ix, iy), max(3, rad // 2), core_bgr, -1, cv2.LINE_AA)
        p0 = (int(ex - ca * streak), int(ey - sa * streak))
        p1 = (int(ex + ca * streak), int(ey + sa * streak))
        cv2.line(glow, p0, p1, color_bgr, max(2, int(rad * 0.44)), cv2.LINE_AA)
        q0 = (int(ex - ca * streak * 0.55), int(ey - sa * streak * 0.55))
        q1 = (int(ex + ca * streak * 0.55), int(ey + sa * streak * 0.55))
        cv2.line(glow, q0, q1, core_bgr, 1, cv2.LINE_AA)


def _draw_mouth_charge(
    glow: np.ndarray,
    face: FaceState,
    color_bgr: Tuple[int, int, int],
) -> None:
    """When user opens mouth strongly (POWER SURGE / SHOCK), build glowing vocal energy core."""
    if face.mouth_open < 0.36:
        return
    strength = min(1.0, (face.mouth_open - 0.32) / 0.5)
    mx, my = int(face.mouth_center[0]), int(face.mouth_center[1])
    rad = int(face.eye_dist * (0.18 + 0.24 * strength))
    cv2.circle(glow, (mx, my), rad + 6, color_bgr, -1, cv2.LINE_AA)
    cv2.circle(glow, (mx, my), max(4, rad // 2), (255, 255, 255), -1, cv2.LINE_AA)


def _draw_faceted_stone(
    glow: np.ndarray,
    cx: float,
    cy: float,
    r: float,
    color_bgr: Tuple[int, int, int],
    phase: float,
) -> None:
    """Draw a glowing faceted gem rather than a flat dot."""
    pts = _rot_poly(cx, cy, r, 6, phase)
    cv2.fillConvexPoly(glow, pts, color_bgr, cv2.LINE_AA)
    inner = _rot_poly(cx, cy, r * 0.52, 6, -phase * 0.6)
    cv2.fillConvexPoly(glow, inner, (255, 255, 255), cv2.LINE_AA)
    cv2.polylines(glow, [pts], True, (255, 255, 255), 1, cv2.LINE_AA)


# --------------------------------------------------------------- Engine ----
class MarvelVFXEngine:
    """Renders cinematic, motion-reactive, pinch-enabled Marvel VFX."""

    def __init__(self) -> None:
        self.particles: List[Particle] = []
        self.shockwaves: List[Shockwave] = []
        self.flash_alpha: float = 0.0
        self.flash_color: Tuple[int, int, int] = (200, 235, 255)
        self.shake_mag: float = 0.0
        self.chroma_shift: float = 0.0
        self.t: float = 0.0
        self._last_t: float = time.perf_counter()
        self.bloom_strength: float = 1.0
        self.show_hud_telemetry: bool = True
        self.show_skeleton: bool = False
        self.show_costumes: bool = True
        self.active_hero_label: str = "Doctor Strange"

    def _spawn_particle(
        self,
        x: float,
        y: float,
        vx: float,
        vy: float,
        life: float,
        size: float,
        color_bgr: Tuple[int, int, int],
        gravity: float = 0.0,
        drag: float = 0.96,
        spark_streak: bool = False,
    ) -> None:
        if len(self.particles) > 520:
            self.particles.pop(0)
        self.particles.append(Particle(x, y, vx, vy, life, life, size, color_bgr, gravity, drag, spark_streak))

    def _spawn_shockwave(self, x: float, y: float, max_r: float, color_bgr: Tuple[int, int, int], life: float = 0.55) -> None:
        self.shockwaves.append(Shockwave(x, y, 16.0, max_r, color_bgr, life, life))

    def _trigger_impact(self, x: float, y: float, color_bgr: Tuple[int, int, int], power: float = 1.0) -> None:
        self._spawn_shockwave(x, y, 420.0 * power, color_bgr, life=0.58)
        self.shake_mag = max(self.shake_mag, 10.0 * power)
        self.chroma_shift = max(self.chroma_shift, 7.0 * power)
        self.flash_alpha = max(self.flash_alpha, min(0.38, 0.24 * power))
        self.flash_color = color_bgr

    def _update_physics(self, dt: float, glow: np.ndarray) -> None:
        alive: List[Particle] = []
        for p in self.particles:
            p.life -= dt
            if p.life <= 0:
                continue
            p.vx *= p.drag
            p.vy = p.vy * p.drag + p.gravity * dt
            nx = p.x + p.vx * dt
            ny = p.y + p.vy * dt
            ratio = p.life / p.max_life
            col = tuple(int(c * ratio) for c in p.color_bgr)
            rad = max(1, int(p.size * (0.45 + 0.55 * ratio)))
            if p.spark_streak:
                cv2.line(glow, (int(p.x), int(p.y)), (int(nx), int(ny)), col, max(1, rad), cv2.LINE_AA)
            else:
                cv2.circle(glow, (int(nx), int(ny)), rad, col, -1, cv2.LINE_AA)
            p.x, p.y = nx, ny
            alive.append(p)
        self.particles = alive

        alive_sw: List[Shockwave] = []
        for sw in self.shockwaves:
            sw.life -= dt
            if sw.life <= 0:
                continue
            prog = 1.0 - (sw.life / sw.max_life)
            rad = int(sw.radius + (sw.max_radius - sw.radius) * (1.0 - (1.0 - prog) ** 2.2))
            fade = max(0.0, sw.life / sw.max_life)
            col = tuple(int(c * fade) for c in sw.color_bgr)
            thick = max(2, int(12 * fade))
            cv2.circle(glow, (int(sw.x), int(sw.y)), rad, col, thick, cv2.LINE_AA)
            cv2.circle(glow, (int(sw.x), int(sw.y)), max(2, rad - 5), (int(255 * fade), int(255 * fade), int(255 * fade)), max(1, thick // 3), cv2.LINE_AA)
            alive_sw.append(sw)
        self.shockwaves = alive_sw

    def _resolve_auto_effect(self, tr: TrackingResult) -> str:
        if not tr.hands:
            if tr.face:
                if tr.face.emotion in ("POWER SURGE", "SHOCK"):
                    return "thor"
                if tr.face.emotion in ("INTENSE", "LASER FOCUS"):
                    return "doctor_doom"
                if tr.face.emotion == "HAPPY":
                    return "iron_man"
            return "doctor_strange"
        gestures = {h.gesture for h in tr.hands}
        if tr.snap_triggered or tr.clap_triggered or "PINCH" in gestures:
            return "infinity"
        if "THWIP" in gestures or "ROCK" in gestures:
            return "spider_man"
        if "CLAW" in gestures:
            return "scarlet_witch"
        if "FIST" in gestures:
            return "doctor_doom"
        if "POINT" in gestures or "FINGER_GUN" in gestures:
            return "thor"
        if "THUMBS_UP" in gestures:
            return "iron_man"
        if "OK" in gestures or "PEACE" in gestures:
            return "doctor_strange"
        return "iron_man" if (tr.face and tr.face.emotion == "HAPPY") else "doctor_strange"

    def _render_two_hand_combo(self, glow: np.ndarray, tr: TrackingResult, theme_bgr: Tuple[int, int, int]) -> None:
        if len(tr.hands) < 2 or tr.two_hand_center is None:
            return
        mx, my = tr.two_hand_center
        h0, h1 = tr.hands[0], tr.hands[1]
        combo = tr.two_hand_combo

        if combo == "ENERGY_SPHERE":
            pulse = 1.0 + 0.14 * math.sin(self.t * 16.0)
            orb_r = int(np.clip((3600.0 / max(45.0, tr.two_hand_dist)) * pulse, 24, 92))
            cv2.circle(glow, (int(mx), int(my)), orb_r, theme_bgr, -1, cv2.LINE_AA)
            cv2.circle(glow, (int(mx), int(my)), max(10, orb_r // 2), (255, 255, 255), -1, cv2.LINE_AA)
            cv2.polylines(glow, [_rot_poly(mx, my, orb_r * 1.38, 6, self.t * 4.2)], True, theme_bgr, 3, cv2.LINE_AA)
            cv2.polylines(glow, [_rot_poly(mx, my, orb_r * 1.18, 3, -self.t * 5.0)], True, (255, 255, 255), 2, cv2.LINE_AA)
            _draw_lightning_bolt(glow, h0.palm_center, h1.palm_center, theme_bgr, (255, 255, 255), segments=10, jitter=18, thickness=3, branch_prob=0.22)
            for _ in range(4):
                a = random.uniform(0, 2.0 * math.pi)
                self._spawn_particle(
                    mx + math.cos(a) * orb_r * 1.3, my + math.sin(a) * orb_r * 1.3,
                    -math.cos(a) * 110, -math.sin(a) * 110, 0.24, 2.8, theme_bgr, spark_streak=True,
                )
        elif combo == "DOUBLE_PINCH":
            _draw_bezier_tendril(glow, h0.pinch_point, h1.pinch_point, self.t * 9.0, theme_bgr, thickness=4, amp=30.0)
            _draw_lightning_bolt(glow, h0.pinch_point, h1.pinch_point, theme_bgr, (255, 255, 255), segments=10, jitter=16, thickness=2, branch_prob=0.18)
            cv2.circle(glow, (int(mx), int(my)), 18, theme_bgr, -1, cv2.LINE_AA)
            cv2.circle(glow, (int(mx), int(my)), 8, (255, 255, 255), -1, cv2.LINE_AA)
        elif combo == "PULL_APART":
            _draw_lightning_bolt(glow, h0.palm_center, h1.palm_center, theme_bgr, (255, 255, 255), segments=16, jitter=34, thickness=4, branch_prob=0.35)
            for _ in range(6):
                t_pos = random.random()
                sx = h0.palm_center[0] + (h1.palm_center[0] - h0.palm_center[0]) * t_pos
                sy = h0.palm_center[1] + (h1.palm_center[1] - h0.palm_center[1]) * t_pos
                self._spawn_particle(sx, sy, random.uniform(-160, 160), random.uniform(-160, 160), 0.28, 3.0, theme_bgr, spark_streak=True)

    # ------------------------------------------------- 1. DOCTOR STRANGE ----
    def _fx_doctor_strange(self, glow: np.ndarray, tr: TrackingResult, boost: float) -> None:
        gold = (22, 168, 255)
        amber = (12, 112, 245)
        hot = (185, 242, 255)
        time_green = (65, 245, 95)

        for hand in tr.hands:
            _draw_energy_trail(glow, hand.trail, gold, hot, max_thick=8)
            cx, cy = hand.palm_center
            scale = hand.depth_scale * (1.0 + 0.16 * boost)
            r = max(46.0, hand.palm_radius * 1.28 * scale)
            spin = self.t * (2.2 + hand.speed * 0.004)

            if hand.gesture == "PINCH":
                # Pinching summons a precision Eldritch focus mandala RIGHT between your fingers!
                px, py = hand.pinch_point
                pr = max(24.0, (78.0 - 38.0 * hand.pinch_strength) * scale)
                cv2.circle(glow, (int(px), int(py)), int(pr), gold, 3, cv2.LINE_AA)
                cv2.polylines(glow, [_rot_poly(px, py, pr * 0.85, 4, spin * 2.2)], True, hot, 2, cv2.LINE_AA)
                cv2.polylines(glow, [_rot_poly(px, py, pr * 0.85, 4, spin * 2.2 + math.pi / 4)], True, amber, 2, cv2.LINE_AA)
                cv2.circle(glow, (int(px), int(py)), max(5, int(10 + 10 * hand.pinch_strength)), time_green if hand.pinch_strength > 0.72 else hot, -1, cv2.LINE_AA)
                for _ in range(3):
                    a = random.uniform(0, 2.0 * math.pi)
                    self._spawn_particle(px + math.cos(a) * pr, py + math.sin(a) * pr, -math.sin(a) * 95, math.cos(a) * 95, 0.28, 2.6, gold, gravity=180.0, spark_streak=True)
            elif hand.gesture == "OK":
                # Iconic Eye of Agamotto emerald Time-Stone loop!
                px, py = hand.pinch_point
                tr_r = max(36.0, hand.palm_radius * 0.95 * scale)
                cv2.circle(glow, (int(px), int(py)), int(tr_r), time_green, 3, cv2.LINE_AA)
                cv2.circle(glow, (int(px), int(py)), int(tr_r * 0.68), (180, 255, 200), 2, cv2.LINE_AA)
                cv2.polylines(glow, [_rot_poly(px, py, tr_r * 0.84, 6, -spin * 1.6)], True, time_green, 2, cv2.LINE_AA)
                cv2.ellipse(glow, (int(px), int(py)), (int(tr_r * 0.56), int(tr_r * 0.30)), 0, 0, 360, time_green, 2, cv2.LINE_AA)
                cv2.circle(glow, (int(px), int(py)), 11, (220, 255, 225), -1, cv2.LINE_AA)
            elif hand.gesture == "PEACE":
                # Multi-layered 3D Sling Ring Portal with cascading gravity sparks
                for ring_i in range(4):
                    rr = int(r * (0.90 + ring_i * 0.08))
                    cv2.circle(glow, (int(cx), int(cy)), rr, gold if ring_i % 2 == 0 else amber, 4 if ring_i == 1 else 2, cv2.LINE_AA)
                cv2.ellipse(glow, (int(cx), int(cy)), (int(r * 0.95), int(r * 0.82)), math.degrees(self.t * 0.6), 0, 360, hot, 2, cv2.LINE_AA)
                for _ in range(10):
                    ang = random.uniform(0, 2.0 * math.pi)
                    sx = cx + math.cos(ang) * r
                    sy = cy + math.sin(ang) * r
                    tx = -math.sin(ang) * random.uniform(130, 310)
                    ty = math.cos(ang) * random.uniform(130, 310) + 60
                    self._spawn_particle(sx, sy, tx, ty, random.uniform(0.22, 0.48), random.uniform(2, 4), gold, gravity=380.0, drag=0.95, spark_streak=True)
            elif hand.gesture in ("POINT", "FINGER_GUN"):
                # Crackling Eldritch Whip / aimed magic beam!
                tip = hand.fingertips[1]
                _draw_beam(glow, tip, hand.index_dir, 460.0, gold, hot, width=7, phase=self.t)
                _draw_lightning_bolt(glow, tip, (tip[0] + hand.index_dir[0] * 380, tip[1] + hand.index_dir[1] * 380), amber, hot, segments=12, jitter=16, thickness=2, branch_prob=0.18)
                cv2.polylines(glow, [_rot_poly(tip[0], tip[1], 24, 4, spin * 3.0)], True, gold, 2, cv2.LINE_AA)
            else:
                # Iconic Counter-Rotating Eldritch Mandala Shield
                cv2.circle(glow, (int(cx), int(cy)), int(r), gold, 4, cv2.LINE_AA)
                cv2.circle(glow, (int(cx), int(cy)), int(r * 0.90), hot, 2, cv2.LINE_AA)
                cv2.circle(glow, (int(cx), int(cy)), int(r * 0.66), amber, 2, cv2.LINE_AA)
                cv2.circle(glow, (int(cx), int(cy)), int(r * 0.30), gold, 3, cv2.LINE_AA)
                cv2.polylines(glow, [_rot_poly(cx, cy, r * 0.88, 4, spin)], True, gold, 3, cv2.LINE_AA)
                cv2.polylines(glow, [_rot_poly(cx, cy, r * 0.88, 4, spin + math.pi / 4.0)], True, amber, 3, cv2.LINE_AA)
                cv2.polylines(glow, [_rot_poly(cx, cy, r * 0.62, 3, -spin * 1.35)], True, hot, 2, cv2.LINE_AA)
                cv2.polylines(glow, [_rot_poly(cx, cy, r * 0.62, 3, -spin * 1.35 + math.pi)], True, gold, 2, cv2.LINE_AA)
                for k in range(28):
                    a = spin * 0.8 + (2.0 * math.pi * k) / 28.0
                    p_in = (int(cx + math.cos(a) * r * 0.92), int(cy + math.sin(a) * r * 0.92))
                    p_out = (int(cx + math.cos(a) * r * (1.08 if k % 3 == 0 else 1.02)), int(cy + math.sin(a) * r * (1.08 if k % 3 == 0 else 1.02)))
                    cv2.line(glow, p_in, p_out, hot if k % 3 == 0 else gold, 2, cv2.LINE_AA)
                for _ in range(4):
                    a = random.uniform(0, 2.0 * math.pi)
                    sx = cx + math.cos(a) * r * random.uniform(0.85, 1.06)
                    sy = cy + math.sin(a) * r * random.uniform(0.85, 1.06)
                    self._spawn_particle(sx, sy, math.cos(a) * 60 + hand.velocity[0] * 0.15, math.sin(a) * 60 - 45, random.uniform(0.24, 0.52), 2.8, gold, gravity=150.0, spark_streak=True)

        if len(tr.hands) >= 2 and tr.two_hand_combo == "":
            _draw_lightning_bolt(glow, tr.hands[0].palm_center, tr.hands[1].palm_center, gold, hot, segments=12, jitter=18, thickness=3, branch_prob=0.18)
        self._render_two_hand_combo(glow, tr, gold)

        if tr.face:
            if boost > 0.25:
                _draw_eye_flare(glow, tr.face, amber, hot, boost)
            _draw_mouth_charge(glow, tr.face, gold)

    # ---------------------------------------------------- 2. DOCTOR DOOM ----
    def _fx_doctor_doom(self, base: np.ndarray, glow: np.ndarray, tr: TrackingResult, boost: float) -> None:
        grade = base.astype(np.float32)
        grade[:, :, 0] *= 0.66
        grade[:, :, 1] = np.clip(grade[:, :, 1] * 0.94 + 8.0, 0, 255)
        grade[:, :, 2] *= 0.58
        base[:] = grade.astype(np.uint8)

        doom_green = (92, 255, 48)
        deep_emerald = (38, 175, 18)
        bright_core = (225, 255, 212)

        for hand in tr.hands:
            _draw_energy_trail(glow, hand.trail, doom_green, bright_core, max_thick=9)
            cx, cy = hand.palm_center
            scale = hand.depth_scale * (1.0 + 0.18 * boost)
            r = max(44.0, hand.palm_radius * 1.15 * scale)
            spin = self.t * (2.8 + hand.speed * 0.005)

            if hand.gesture == "PINCH":
                # Volatile emerald singularity compressed between thumb & index
                px, py = hand.pinch_point
                orb_r = int((14 + 28 * hand.pinch_strength) * scale)
                cv2.circle(glow, (int(px), int(py)), orb_r, doom_green, -1, cv2.LINE_AA)
                cv2.circle(glow, (int(px), int(py)), max(6, orb_r // 2), bright_core, -1, cv2.LINE_AA)
                cv2.polylines(glow, [_rot_poly(px, py, orb_r * 1.8, 6, -spin * 2.5)], True, doom_green, 2, cv2.LINE_AA)
                for tip in hand.fingertips:
                    _draw_lightning_bolt(glow, (px, py), tip, doom_green, bright_core, segments=5, jitter=10, thickness=2, branch_prob=0.12)
            elif hand.gesture in ("POINT", "FINGER_GUN"):
                tip = hand.fingertips[1]
                _draw_beam(glow, tip, hand.index_dir, 460.0, doom_green, bright_core, width=8, phase=self.t * 1.2)
            else:
                cv2.circle(glow, (int(cx), int(cy)), int(r), doom_green, 3, cv2.LINE_AA)
                cv2.circle(glow, (int(cx), int(cy)), int(r * 0.72), deep_emerald, 3, cv2.LINE_AA)
                cv2.polylines(glow, [_rot_poly(cx, cy, r * 0.86, 6, -spin)], True, doom_green, 3, cv2.LINE_AA)
                cv2.circle(glow, (int(cx), int(cy)), int(r * (0.24 if hand.gesture != "FIST" else 0.36)), doom_green, -1, cv2.LINE_AA)
                cv2.circle(glow, (int(cx), int(cy)), int(r * 0.13), bright_core, -1, cv2.LINE_AA)
                for tip in hand.fingertips:
                    _draw_lightning_bolt(glow, (cx, cy), tip, doom_green, bright_core, segments=6, jitter=12, thickness=2, branch_prob=0.12)
                for _ in range(5):
                    sx = cx + random.uniform(-r * 0.85, r * 0.85)
                    sy = cy + random.uniform(-r * 0.5, r * 0.5)
                    self._spawn_particle(sx, sy, random.uniform(-30, 30) + hand.velocity[0] * 0.1, random.uniform(-160, -60), random.uniform(0.35, 0.75), random.uniform(2.5, 4.8), doom_green, gravity=-30.0)

        if len(tr.hands) >= 2 and tr.two_hand_combo == "":
            _draw_lightning_bolt(glow, tr.hands[0].palm_center, tr.hands[1].palm_center, doom_green, bright_core, segments=14, jitter=26, thickness=4, branch_prob=0.28)
        self._render_two_hand_combo(glow, tr, doom_green)

        # Head-roll-aligned metallic Doom mask frame + piercing emerald eyes
        if tr.face:
            f = tr.face
            _draw_eye_flare(glow, f, doom_green, bright_core, max(0.62, boost))
            _draw_mouth_charge(glow, f, doom_green)
            ex_m = 0.5 * (f.left_eye[0] + f.right_eye[0])
            ey_m = 0.5 * (f.left_eye[1] + f.right_eye[1])
            half_w = f.jaw_width * 0.52
            brow_pts = np.array(
                [
                    _rot_pt(ex_m, ey_m, -half_w, -f.eye_dist * 0.55, f.head_roll),
                    _rot_pt(ex_m, ey_m, 0.0, -f.eye_dist * 0.22, f.head_roll),
                    _rot_pt(ex_m, ey_m, half_w, -f.eye_dist * 0.55, f.head_roll),
                ],
                dtype=np.int32,
            )
            cv2.polylines(glow, [brow_pts], False, deep_emerald, 3, cv2.LINE_AA)
            # Jaw mask cheek contour
            jaw_pts = np.array(
                [
                    _rot_pt(ex_m, ey_m, -half_w * 0.92, f.eye_dist * 0.20, f.head_roll),
                    _rot_pt(ex_m, ey_m, -half_w * 0.65, f.eye_dist * 1.35, f.head_roll),
                    _rot_pt(ex_m, ey_m, half_w * 0.65, f.eye_dist * 1.35, f.head_roll),
                    _rot_pt(ex_m, ey_m, half_w * 0.92, f.eye_dist * 0.20, f.head_roll),
                ],
                dtype=np.int32,
            )
            cv2.polylines(glow, [jaw_pts], False, deep_emerald, 2, cv2.LINE_AA)
            # Crown rune arc hugging forehead
            arc_r = int(f.jaw_width * 0.50)
            cv2.ellipse(glow, (int(f.forehead[0]), int(f.forehead[1] + arc_r * 0.42)), (arc_r, int(arc_r * 0.36)), math.degrees(f.head_roll), 205, 335, doom_green, 2, cv2.LINE_AA)

    # ------------------------------------------------------- 3. IRON MAN ----
    def _fx_iron_man(self, glow: np.ndarray, tr: TrackingResult, boost: float) -> None:
        cyan = (255, 224, 48)
        ice = (255, 250, 225)
        amber = (36, 178, 255)

        for hand in tr.hands:
            _draw_energy_trail(glow, hand.trail, cyan, ice, max_thick=7)
            cx, cy = hand.palm_center
            scale = hand.depth_scale * (1.0 + 0.20 * boost)
            r = max(36.0, hand.palm_radius * 0.96 * scale)
            pulse = 1.0 + 0.08 * math.sin(self.t * 14.0)
            spin = self.t * (3.8 + hand.speed * 0.004)

            if hand.gesture == "PINCH":
                # Drag & rotate a 3D J.A.R.V.I.S. holographic wireframe cube right at your pinch point!
                px, py = hand.pinch_point
                cube_sz = max(24.0, (68.0 - 28.0 * hand.pinch_strength) * scale)
                _draw_holo_cube(glow, px, py, cube_sz, self.t * 1.6 + hand.angle_rad, self.t * 2.1, cyan, ice)
                cv2.circle(glow, (int(px), int(py)), 6, amber, -1, cv2.LINE_AA)
                cv2.line(glow, (int(px), int(py)), (int(px + 42), int(py - 34)), amber, 1, cv2.LINE_AA)
                cv2.putText(glow, f"PINCH {int(hand.pinch_strength * 100)}%", (int(px + 44), int(py - 30)), cv2.FONT_HERSHEY_SIMPLEX, 0.36, ice, 1, cv2.LINE_AA)
            elif hand.gesture in ("POINT", "FINGER_GUN"):
                tip = hand.fingertips[1]
                _draw_beam(glow, tip, hand.index_dir, 500.0, cyan, ice, width=7, phase=self.t * 1.4)
                cv2.circle(glow, (int(tip[0]), int(tip[1])), 16, amber, 2, cv2.LINE_AA)
            else:
                cv2.circle(glow, (int(cx), int(cy)), int(r * 0.50 * pulse), cyan, -1, cv2.LINE_AA)
                cv2.circle(glow, (int(cx), int(cy)), int(r * 0.26 * pulse), ice, -1, cv2.LINE_AA)
                for k in range(8):
                    a0 = math.degrees(spin) + k * 45
                    cv2.ellipse(glow, (int(cx), int(cy)), (int(r * 0.95), int(r * 0.95)), 0, a0, a0 + 26, cyan, 4, cv2.LINE_AA)
                cv2.circle(glow, (int(cx), int(cy)), int(r * 1.15), cyan, 2, cv2.LINE_AA)
                cv2.polylines(glow, [_rot_poly(cx, cy, r * 0.72, 3, -spin * 0.7)], True, ice, 2, cv2.LINE_AA)
                for _ in range(4):
                    a = random.uniform(0, 2.0 * math.pi)
                    self._spawn_particle(cx + math.cos(a) * r * 0.5, cy + math.sin(a) * r * 0.5, math.cos(a) * 165, math.sin(a) * 165, 0.22, 2.4, cyan, spark_streak=True)

        self._render_two_hand_combo(glow, tr, cyan)

        # Head-roll-aligned J.A.R.V.I.S. Holographic Visor HUD
        if tr.face:
            f = tr.face
            spin_d = math.degrees(self.t * 1.8)
            for ex, ey in (f.left_eye, f.right_eye):
                er = int(f.eye_dist * 0.21)
                cv2.circle(glow, (int(ex), int(ey)), er, cyan, 2, cv2.LINE_AA)
                cv2.ellipse(glow, (int(ex), int(ey)), (er + 5, er + 5), 0, spin_d, spin_d + 95, ice, 2, cv2.LINE_AA)
                cv2.ellipse(glow, (int(ex), int(ey)), (er + 5, er + 5), 0, spin_d + 180, spin_d + 275, amber, 2, cv2.LINE_AA)

            cx_f = int(f.nose_tip[0])
            cy_f = int(0.5 * (f.left_eye[1] + f.right_eye[1]))
            vr = int(f.jaw_width * 0.88)
            roll_deg = math.degrees(f.head_roll)
            cv2.ellipse(glow, (cx_f, cy_f), (vr, int(vr * 0.78)), roll_deg, 150, 210, cyan, 2, cv2.LINE_AA)
            cv2.ellipse(glow, (cx_f, cy_f), (vr, int(vr * 0.78)), roll_deg, -30, 30, cyan, 2, cv2.LINE_AA)
            tx = cx_f + vr + 12
            for ti in range(4):
                ty = cy_f - 28 + ti * 16
                bar_w = int(18 + 20 * (0.5 + 0.5 * math.sin(self.t * 3.5 + ti)))
                cv2.line(glow, (tx, ty), (tx + bar_w, ty), amber if ti == 1 else cyan, 2, cv2.LINE_AA)
            _draw_mouth_charge(glow, f, cyan)

    # ----------------------------------------------------------- 4. THOR ----
    def _fx_thor(self, base: np.ndarray, glow: np.ndarray, tr: TrackingResult, boost: float) -> None:
        grade = base.astype(np.float32)
        grade[:, :, 0] = np.clip(grade[:, :, 0] * 1.12 + 10.0, 0, 255)
        grade[:, :, 1] *= 0.96
        grade[:, :, 2] *= 0.76
        base[:] = grade.astype(np.uint8)

        bolt_blue = (255, 198, 68)
        white_core = (255, 255, 255)

        for hand in tr.hands:
            _draw_energy_trail(glow, hand.trail, bolt_blue, white_core, max_thick=9)
            cx, cy = hand.palm_center
            cv2.circle(glow, (int(cx), int(cy)), int(hand.palm_radius * 0.36), bolt_blue, -1, cv2.LINE_AA)
            if hand.gesture in ("POINT", "FINGER_GUN"):
                tip = hand.fingertips[1]
                end = (tip[0] + hand.index_dir[0] * 480, tip[1] + hand.index_dir[1] * 480)
                _draw_lightning_bolt(glow, tip, end, bolt_blue, white_core, segments=14, jitter=28, thickness=4, branch_prob=0.35)
                _draw_lightning_bolt(glow, tip, end, bolt_blue, white_core, segments=10, jitter=16, thickness=2, branch_prob=0.18)
            elif hand.gesture == "PINCH":
                px, py = hand.pinch_point
                _draw_lightning_bolt(glow, hand.fingertips[0], hand.fingertips[1], bolt_blue, white_core, segments=6, jitter=14, thickness=3, branch_prob=0.25)
                cv2.circle(glow, (int(px), int(py)), int(10 + 14 * hand.pinch_strength), bolt_blue, -1, cv2.LINE_AA)
                cv2.circle(glow, (int(px), int(py)), 6, white_core, -1, cv2.LINE_AA)
            else:
                tips = hand.fingertips
                for i in range(len(tips)):
                    _draw_lightning_bolt(glow, (cx, cy), tips[i], bolt_blue, white_core, segments=6, jitter=16, thickness=3, branch_prob=0.22)
                    if i < len(tips) - 1:
                        _draw_lightning_bolt(glow, tips[i], tips[i + 1], bolt_blue, white_core, segments=5, jitter=10, thickness=2, branch_prob=0.05)

            # High-voltage sky arcs scale with hand openness, speed, or face hype
            if hand.openness > 0.58 or hand.speed > 260 or boost > 0.28:
                tx = cx + random.uniform(-170, 170)
                ty = max(0, cy - random.uniform(150, 290))
                _draw_lightning_bolt(glow, (cx, cy), (tx, ty), bolt_blue, white_core, segments=10, jitter=30, thickness=3, branch_prob=0.38)

            for _ in range(4):
                self._spawn_particle(cx, cy, random.uniform(-220, 220), random.uniform(-220, 220), 0.18, 2.4, bolt_blue, spark_streak=True)

        if len(tr.hands) >= 2 and tr.two_hand_combo == "":
            _draw_lightning_bolt(glow, tr.hands[0].palm_center, tr.hands[1].palm_center, bolt_blue, white_core, segments=14, jitter=34, thickness=4, branch_prob=0.35)
        self._render_two_hand_combo(glow, tr, bolt_blue)

        if tr.face:
            _draw_eye_flare(glow, tr.face, bolt_blue, white_core, max(0.75, boost))
            _draw_mouth_charge(glow, tr.face, bolt_blue)

    # -------------------------------------------------- 5. SCARLET WITCH ----
    def _fx_scarlet_witch(self, base: np.ndarray, glow: np.ndarray, tr: TrackingResult, boost: float) -> None:
        grade = base.astype(np.float32)
        grade[:, :, 0] *= 0.84
        grade[:, :, 1] *= 0.70
        grade[:, :, 2] = np.clip(grade[:, :, 2] * 1.08 + 9.0, 0, 255)
        base[:] = grade.astype(np.uint8)

        scarlet = (72, 34, 255)
        magenta = (138, 26, 245)

        for hand in tr.hands:
            _draw_energy_trail(glow, hand.trail, scarlet, (240, 200, 255), max_thick=10)
            cx, cy = hand.palm_center
            scale = hand.depth_scale * (1.0 + 0.22 * boost)
            r = max(38.0, hand.palm_radius * 1.05 * scale)
            speed_amp = 22.0 + min(30.0, hand.speed * 0.04)

            if hand.gesture == "PINCH":
                px, py = hand.pinch_point
                cv2.circle(glow, (int(px), int(py)), int(14 + 22 * hand.pinch_strength), scarlet, -1, cv2.LINE_AA)
                cv2.circle(glow, (int(px), int(py)), 8, (255, 220, 240), -1, cv2.LINE_AA)
                for i in range(4):
                    ang = self.t * 4.5 + i * math.pi * 0.5
                    end = (px + math.cos(ang) * 58 * scale, py + math.sin(ang) * 58 * scale)
                    _draw_bezier_tendril(glow, (px, py), end, self.t * 9.0 + i, scarlet if i % 2 == 0 else magenta, thickness=3, amp=22.0)
            elif hand.gesture in ("POINT", "FINGER_GUN"):
                tip = hand.fingertips[1]
                end = _draw_beam(glow, tip, hand.index_dir, 460.0, scarlet, (255, 215, 240), width=7, phase=self.t * 1.3)
                _draw_bezier_tendril(glow, tip, end, self.t * 8.0, magenta, thickness=2, amp=26.0)
            else:
                cv2.circle(glow, (int(cx), int(cy)), int(r * 0.34), scarlet, -1, cv2.LINE_AA)
                cv2.circle(glow, (int(cx), int(cy)), int(r * 0.16), (225, 195, 255), -1, cv2.LINE_AA)
                cv2.polylines(glow, [_rot_poly(cx, cy, r, 6, self.t * 2.1)], True, magenta, 2, cv2.LINE_AA)
                cv2.polylines(glow, [_rot_poly(cx, cy, r * 0.72, 5, -self.t * 2.8)], True, scarlet, 2, cv2.LINE_AA)
                for i, tip in enumerate(hand.fingertips):
                    _draw_bezier_tendril(glow, tip, (cx, cy), self.t * 7.5 + i * 1.3, scarlet if i % 2 == 0 else magenta, thickness=3, amp=speed_amp)
                    cv2.circle(glow, (int(tip[0]), int(tip[1])), 7, scarlet, -1, cv2.LINE_AA)
                    if hand.gesture == "CLAW":
                        # Extra telekinetic hex halo on each curled claw tip
                        cv2.circle(glow, (int(tip[0]), int(tip[1])), 15, magenta, 2, cv2.LINE_AA)
                for _ in range(4):
                    self._spawn_particle(
                        cx + random.uniform(-r, r), cy + random.uniform(-r, r),
                        random.uniform(-45, 45) + hand.velocity[0] * 0.12, random.uniform(-110, -25),
                        random.uniform(0.35, 0.70), random.uniform(2.5, 4.5), scarlet, gravity=-20.0,
                    )

        if len(tr.hands) >= 2 and tr.two_hand_combo == "":
            for i in range(2):
                _draw_bezier_tendril(glow, tr.hands[0].palm_center, tr.hands[1].palm_center, self.t * 6.5 + i * math.pi, scarlet if i == 0 else magenta, thickness=4, amp=42.0)
        self._render_two_hand_combo(glow, tr, scarlet)

        if tr.face:
            _draw_eye_flare(glow, tr.face, scarlet, (240, 200, 255), max(0.68, boost))
            _draw_mouth_charge(glow, tr.face, scarlet)

    # ----------------------------------------------------- 6. SPIDER-MAN ----
    def _fx_spider_man(self, glow: np.ndarray, tr: TrackingResult, boost: float) -> None:
        web_col = (244, 247, 252)
        sense_col = (55, 65, 255)
        h, w = glow.shape[:2]

        for hand in tr.hands:
            _draw_energy_trail(glow, hand.trail, (210, 220, 238), web_col, max_thick=5)
            wx, wy = hand.wrist
            cx, cy = hand.palm_center

            if hand.gesture == "PINCH":
                # Taut glowing web line stretched between thumb & index
                cv2.line(glow, (int(hand.fingertips[0][0]), int(hand.fingertips[0][1])), (int(hand.fingertips[1][0]), int(hand.fingertips[1][1])), web_col, 3, cv2.LINE_AA)
                cv2.circle(glow, (int(hand.pinch_point[0]), int(hand.pinch_point[1])), 8, (255, 255, 255), -1, cv2.LINE_AA)
            elif hand.gesture in ("THWIP", "ROCK", "OPEN_PALM", "POINT", "FINGER_GUN"):
                ux, uy = hand.index_dir if hand.gesture in ("POINT", "FINGER_GUN") else (
                    (cx - wx) / max(1.0, math.hypot(cx - wx, cy - wy)),
                    (cy - wy) / max(1.0, math.hypot(cx - wx, cy - wy)),
                )
                reach = w * 0.72
                end_x = max(8, min(w - 8, cx + ux * reach))
                end_y = max(8, min(h - 8, cy + uy * reach))
                nx, ny = -uy, ux
                s_pts = []
                for spread in (-14, 0, 14):
                    p_end = (int(end_x + nx * spread * 2.2), int(end_y + ny * spread * 2.2))
                    cv2.line(glow, (int(wx), int(wy)), p_end, web_col, 3 if spread == 0 else 2, cv2.LINE_AA)
                    s_pts.append(p_end)
                for step in range(1, 14):
                    t_s = step / 14.0
                    p_l = (int(wx + (s_pts[0][0] - wx) * t_s), int(wy + (s_pts[0][1] - wy) * t_s))
                    p_r = (int(wx + (s_pts[2][0] - wx) * t_s), int(wy + (s_pts[2][1] - wy) * t_s))
                    cv2.line(glow, p_l, p_r, (200, 212, 228), 1, cv2.LINE_AA)
                cv2.circle(glow, (int(wx), int(wy)), 10, (255, 255, 255), -1, cv2.LINE_AA)
                # Web splat ring at anchor point
                cv2.circle(glow, (int(end_x), int(end_y)), 18, web_col, 2, cv2.LINE_AA)
                cv2.circle(glow, (int(end_x), int(end_y)), 8, web_col, -1, cv2.LINE_AA)

        # Two-hand taut web bridge
        if len(tr.hands) >= 2:
            _draw_bezier_tendril(glow, tr.hands[0].wrist, tr.hands[1].wrist, self.t * 4.0, (215, 225, 240), web_col, thickness=2, amp=12.0)

        # Dynamic Spider-Sense lightning spikes orbiting head
        if tr.face:
            f = tr.face
            fx = f.forehead[0]
            fy = f.forehead[1] - f.jaw_width * 0.14
            pulse_amp = 18.0 + 18.0 * max(boost, tr.motion_energy)
            for k in range(10):
                ang = math.radians(-162 + k * 36) + f.head_roll * 0.5
                r0 = f.jaw_width * 0.56
                r1 = r0 + 24 + pulse_amp * abs(math.sin(self.t * 14.0 + k))
                p0 = (fx + math.cos(ang) * r0, fy + math.sin(ang) * r0)
                p1 = (fx + math.cos(ang) * r1, fy + math.sin(ang) * r1)
                _draw_lightning_bolt(glow, p0, p1, sense_col, (255, 255, 255), segments=4, jitter=6, thickness=2, branch_prob=0.0)

    # ---------------------------------------------- 7. INFINITY GAUNTLET ----
    def _fx_infinity(self, glow: np.ndarray, tr: TrackingResult, boost: float) -> None:
        gold = (45, 208, 255)
        for hand in tr.hands:
            _draw_energy_trail(glow, hand.trail, gold, (255, 255, 255), max_thick=8)
            if hand.gesture == "PINCH":
                cx, cy = hand.pinch_point
                r = max(24.0, hand.palm_radius * (1.15 - 0.72 * hand.pinch_strength) * hand.depth_scale)
                spin_spd = 1.9 + 5.0 * hand.pinch_strength
            else:
                cx, cy = hand.palm_center
                r = max(46.0, hand.palm_radius * 1.18 * hand.depth_scale)
                spin_spd = 1.9 + hand.speed * 0.004

            # Subtle tilted orbital ellipse
            cv2.ellipse(glow, (int(cx), int(cy)), (int(r), int(r * 0.58)), math.degrees(self.t * 0.5), 0, 360, gold, 2, cv2.LINE_AA)

            # 3D depth-sorted Infinity Stones (front stones larger & brighter, back stones smaller)
            stones = []
            for idx, col in enumerate(INFINITY_STONES_BGR):
                ang = self.t * spin_spd + (2.0 * math.pi * idx) / 6.0
                z = math.sin(ang)  # -1 (back) .. +1 (front)
                sx = cx + math.cos(ang) * r
                sy = cy + math.sin(ang) * r * 0.58
                depth_k = 0.72 + 0.45 * (z * 0.5 + 0.5)
                stones.append((z, sx, sy, 14.0 * depth_k, col))
            stones.sort(key=lambda item: item[0])

            for _z, sx, sy, sr, col in stones:
                cv2.line(glow, (int(cx), int(cy)), (int(sx), int(sy)), col, 2, cv2.LINE_AA)
                _draw_faceted_stone(glow, sx, sy, sr, col, self.t * 2.5)
                if random.random() < 0.42:
                    self._spawn_particle(sx, sy, random.uniform(-45, 45), random.uniform(-75, -10), 0.36, 2.5, col, spark_streak=True)

            if hand.gesture == "PINCH" and hand.pinch_strength > 0.65:
                # Converging white-gold singularity charge ready to snap!
                cv2.circle(glow, (int(cx), int(cy)), int(14 + 14 * hand.pinch_strength), (200, 245, 255), -1, cv2.LINE_AA)

        self._render_two_hand_combo(glow, tr, gold)

    # ------------------------------------------------------------ Render ----
    def render(self, frame_bgr: np.ndarray, tr: TrackingResult, effect_id: str = "doctor_strange") -> np.ndarray:
        now = time.perf_counter()
        dt = float(np.clip(now - self._last_t, 0.001, 0.06))
        self._last_t = now
        self.t += dt

        out = frame_bgr.copy()
        h, w = out.shape[:2]
        glow = np.zeros_like(frame_bgr)

        active_id = self._resolve_auto_effect(tr) if effect_id == "auto" else effect_id
        label_map = {eid: ename for eid, ename, _desc, _hex in EFFECT_LIST}
        self.active_hero_label = label_map.get(active_id, "Doctor Strange")
        boost = tr.face.energy_boost if tr.face else 0.0

        # Trigger snap / clap cinematic impacts in EVERY mode!
        if tr.snap_triggered or tr.clap_triggered:
            origin = tr.snap_origin or (tr.hands[0].palm_center if tr.hands else (w * 0.5, h * 0.5))
            impact_col = (45, 208, 255) if active_id in ("doctor_strange", "infinity") else (
                (92, 255, 48) if active_id == "doctor_doom" else (
                    (255, 200, 65) if active_id == "thor" else (
                        (72, 34, 255) if active_id == "scarlet_witch" else (255, 224, 48)
                    )
                )
            )
            self._trigger_impact(origin[0], origin[1], impact_col, power=1.25 if tr.clap_triggered else 1.0)
            burst_count = 60 if active_id == "infinity" else 36
            for _ in range(burst_count):
                a = random.uniform(0, 2.0 * math.pi)
                spd = random.uniform(110, 420)
                col = random.choice(INFINITY_STONES_BGR) if active_id == "infinity" else impact_col
                self._spawn_particle(origin[0], origin[1], math.cos(a) * spd, math.sin(a) * spd, random.uniform(0.38, 0.88), random.uniform(2.5, 5.5), col, gravity=95.0, drag=0.94, spark_streak=True)

        # Optional crisp landmark skeleton
        if self.show_skeleton:
            connections = ((0, 1), (1, 2), (2, 3), (3, 4), (0, 5), (5, 6), (6, 7), (7, 8),
                           (5, 9), (9, 10), (10, 11), (11, 12), (9, 13), (13, 14), (14, 15), (15, 16),
                           (13, 17), (17, 18), (18, 19), (19, 20), (0, 17))
            for hand in tr.hands:
                pts = hand.landmarks
                if len(pts) >= 21:
                    for a, b in connections:
                        cv2.line(out, (int(pts[a][0]), int(pts[a][1])), (int(pts[b][0]), int(pts[b][1])), (95, 230, 165), 1, cv2.LINE_AA)
                for p in pts:
                    cv2.circle(out, (int(p[0]), int(p[1])), 3, (150, 255, 210), -1, cv2.LINE_AA)

        if self.show_costumes and tr.face is not None:
            draw_hero_costume(out, glow, tr.face, active_id)

        if active_id == "doctor_strange":
            self._fx_doctor_strange(glow, tr, boost)
        elif active_id == "doctor_doom":
            self._fx_doctor_doom(out, glow, tr, boost)
        elif active_id == "iron_man":
            self._fx_iron_man(glow, tr, boost)
        elif active_id == "thor":
            self._fx_thor(out, glow, tr, boost)
        elif active_id == "scarlet_witch":
            self._fx_scarlet_witch(out, glow, tr, boost)
        elif active_id == "spider_man":
            self._fx_spider_man(glow, tr, boost)
        elif active_id == "infinity":
            self._fx_infinity(glow, tr, boost)

        self._update_physics(dt, glow)

        # Half-res multi-tier cinematic additive bloom (wider halo + faster!)
        if self.bloom_strength > 0:
            small = cv2.resize(glow, (max(1, w // 2), max(1, h // 2)), interpolation=cv2.INTER_AREA)
            core_s = cv2.GaussianBlur(small, (9, 9), 0)
            wide_s = cv2.GaussianBlur(small, (27, 27), 0)
            core_blur = cv2.resize(core_s, (w, h), interpolation=cv2.INTER_LINEAR)
            wide_blur = cv2.resize(wide_s, (w, h), interpolation=cv2.INTER_LINEAR)
            hdr = (
                out.astype(np.float32)
                + glow.astype(np.float32) * (0.95 * self.bloom_strength)
                + core_blur.astype(np.float32) * (0.78 * self.bloom_strength)
                + wide_blur.astype(np.float32) * (0.62 * self.bloom_strength)
            )
            out = np.clip(hdr, 0.0, 255.0).astype(np.uint8)

        # Impact RGB chromatic aberration split (subtle movie-trailer punch)
        if self.chroma_shift > 0.6:
            sh = int(round(self.chroma_shift))
            shifted = out.copy()
            shifted[:, sh:, 2] = out[:, :-sh, 2]
            shifted[:, :-sh, 0] = out[:, sh:, 0]
            out = shifted
            self.chroma_shift *= 0.78

        # Impact camera micro-shake
        if self.shake_mag > 0.5:
            sx = int(round(random.uniform(-self.shake_mag, self.shake_mag)))
            sy = int(round(random.uniform(-self.shake_mag, self.shake_mag)))
            M = np.float32([[1, 0, sx], [0, 1, sy]])
            out = cv2.warpAffine(out, M, (w, h), borderMode=cv2.BORDER_REFLECT_101)
            self.shake_mag *= 0.76

        # Snap/clap flash
        if self.flash_alpha > 0.01:
            flash = np.full_like(out, self.flash_color)
            out = cv2.addWeighted(out, 1.0 - self.flash_alpha, flash, self.flash_alpha, 0)
            self.flash_alpha *= 0.80

        # Crisp HUD Telemetry badge
        if self.show_hud_telemetry:
            h_txt = " | ".join(
                f"{hnd.handedness}:{hnd.gesture}" + (f" ({int(hnd.pinch_strength * 100)}%)" if hnd.gesture == "PINCH" else "")
                for hnd in tr.hands
            ) if tr.hands else "Show 1 or 2 hands"
            combo_txt = f"  [{tr.two_hand_combo}]" if tr.two_hand_combo else ""
            e_txt = f"FACE: {tr.face.emotion}" if tr.face else "FACE: Searching"
            cv2.rectangle(out, (14, 14), (560, 58), (18, 14, 10), -1)
            cv2.rectangle(out, (14, 14), (560, 58), (82, 68, 52), 1)
            cv2.putText(out, f"{self.active_hero_label.upper()}  //  {e_txt}{combo_txt}", (24, 33), cv2.FONT_HERSHEY_SIMPLEX, 0.48, (238, 211, 34), 1, cv2.LINE_AA)
            cv2.putText(out, h_txt, (24, 50), cv2.FONT_HERSHEY_SIMPLEX, 0.40, (215, 224, 238), 1, cv2.LINE_AA)

        return out


# ------------------------------------------------------ Synthetic Demo ----
class SyntheticMarvelDemo:
    """Animated 2-hand + face demo showcasing OPEN_PALM, PINCH, PEACE, POINT & snaps without a webcam."""

    def __init__(self, width: int = 960, height: int = 540) -> None:
        self.w = width
        self.h = height
        self._tick = 0
        self._trail_l: List[Point2D] = []
        self._trail_r: List[Point2D] = []

    def next_frame(self) -> Tuple[np.ndarray, TrackingResult]:
        self._tick += 1
        t = self._tick * 0.055
        w, h = self.w, self.h

        # Moody studio gradient with subtle floor line
        bg = np.zeros((h, w, 3), dtype=np.uint8)
        y_g = np.linspace(0, 1, h)[:, None]
        bg[:, :, 0] = (34 + 18 * y_g).astype(np.uint8)
        bg[:, :, 1] = (28 + 14 * y_g).astype(np.uint8)
        bg[:, :, 2] = (26 + 16 * y_g).astype(np.uint8)
        cv2.line(bg, (0, int(h * 0.82)), (w, int(h * 0.82)), (48, 56, 72), 2)

        cx, cy = w // 2, int(h * 0.52)
        cv2.ellipse(bg, (cx, int(h * 0.86)), (148, 175), 0, 180, 360, (44, 48, 58), -1)

        # Head with gentle roll
        fx, fy = cx, int(h * 0.34 + math.sin(t * 0.8) * 6)
        roll = math.sin(t * 0.7) * 0.08
        cv2.ellipse(bg, (fx, fy), (54, 68), math.degrees(roll), 0, 360, (148, 174, 204), -1)
        cv2.ellipse(bg, (fx, fy - 24), (54, 46), math.degrees(roll), 180, 360, (32, 34, 42), -1)
        l_eye = (fx - 20.0, fy - 4.0 - math.sin(roll) * 20.0)
        r_eye = (fx + 20.0, fy - 4.0 + math.sin(roll) * 20.0)
        mouth = (float(fx), fy + 28.0)
        cv2.circle(bg, (int(l_eye[0]), int(l_eye[1])), 5, (30, 32, 38), -1)
        cv2.circle(bg, (int(r_eye[0]), int(r_eye[1])), 5, (30, 32, 38), -1)
        cv2.ellipse(bg, (int(mouth[0]), int(mouth[1])), (16, 6), 0, 0, 180, (90, 72, 74), 2)

        # Cycle demo gestures smoothly so user sees pinch, portal, beam & shield in action
        phase = (self._tick // 45) % 4
        if phase == 0:
            g_l, g_r, pinch_s = "OPEN_PALM", "OPEN_PALM", 0.1
        elif phase == 1:
            g_l, g_r, pinch_s = "PINCH", "PEACE", 0.88
        elif phase == 2:
            g_l, g_r, pinch_s = "POINT", "OPEN_PALM", 0.15
        else:
            g_l, g_r, pinch_s = "OPEN_PALM", "PINCH", 0.90

        lh = (cx - 175.0 + math.sin(t * 1.15) * 42.0, cy + 12.0 + math.cos(t * 1.35) * 32.0)
        rh = (cx + 175.0 - math.sin(t * 1.15) * 42.0, cy + 12.0 + math.sin(t * 1.25) * 32.0)
        self._trail_l.append(lh)
        self._trail_r.append(rh)
        if len(self._trail_l) > 12:
            self._trail_l.pop(0)
        if len(self._trail_r) > 12:
            self._trail_r.pop(0)

        def _make_hand(palm: Point2D, side: str, gest: str, trail: List[Point2D]) -> HandState:
            px, py = palm
            wrist = (px, py + 44.0)
            cv2.line(bg, (cx + (-105 if side == "Left" else 105), int(h * 0.68)), (int(wrist[0]), int(wrist[1])), (46, 52, 64), 34, cv2.LINE_AA)
            cv2.circle(bg, (int(px), int(py)), 26, (148, 174, 204), -1, cv2.LINE_AA)
            tips = []
            for ang_deg in (-145, -112, -88, -64, -36):
                ar = math.radians(ang_deg)
                tx = px + math.cos(ar) * 56.0
                ty = py + math.sin(ar) * 56.0
                tips.append((tx, ty))
                cv2.line(bg, (int(px), int(py)), (int(tx), int(ty)), (148, 174, 204), 11, cv2.LINE_AA)
            lms = [wrist] + [palm] * 3 + [tips[0]] + [palm] * 3 + [tips[1]] + [palm] * 3 + [tips[2]] + [palm] * 3 + [tips[3]] + [palm] * 3 + [tips[4]]
            pinch_pt = ((tips[0][0] + tips[1][0]) * 0.5, (tips[0][1] + tips[1][1]) * 0.5)
            vx = (trail[-1][0] - trail[0][0]) * 4.5 if len(trail) > 1 else 0.0
            vy = (trail[-1][1] - trail[0][1]) * 4.5 if len(trail) > 1 else 0.0
            return HandState(
                handedness=side,
                landmarks=lms,
                palm_center=palm,
                palm_radius=58.0,
                wrist=wrist,
                fingertips=tips,
                gesture=gest,
                pinch_dist=0.2 if gest == "PINCH" else 0.85,
                pinch_strength=pinch_s if gest == "PINCH" else 0.12,
                pinch_point=pinch_pt,
                angle_rad=-math.pi / 2,
                openness=1.0 if gest == "OPEN_PALM" else 0.55,
                index_dir=(-0.6 if side == "Left" else 0.6, -0.8),
                velocity=(vx, vy),
                speed=math.hypot(vx, vy),
                depth_scale=1.0,
                trail=list(trail),
            )

        h_left = _make_hand(lh, "Left", g_l, self._trail_l)
        h_right = _make_hand(rh, "Right", g_r, self._trail_r)
        face = FaceState(
            bbox=(fx - 54, fy - 68, 108, 136),
            left_eye=l_eye,
            right_eye=r_eye,
            nose_tip=(float(fx), fy + 10.0),
            mouth_center=mouth,
            forehead=(float(fx), fy - 62.0),
            jaw_width=108.0,
            eye_dist=40.0,
            emotion="INTENSE" if phase % 2 == 0 else "LASER FOCUS",
            energy_boost=0.55 + 0.35 * math.sin(t * 1.4),
            mouth_open=0.1,
            head_roll=roll,
        )
        snap = (self._tick % 85 == 0)
        tr = TrackingResult(
            hands=[h_left, h_right],
            face=face,
            two_hand_dist=math.hypot(rh[0] - lh[0], rh[1] - lh[1]),
            two_hand_center=((lh[0] + rh[0]) * 0.5, (lh[1] + rh[1]) * 0.5),
            two_hand_combo="DOUBLE_PINCH" if (g_l == "PINCH" and g_r == "PINCH") else "",
            snap_triggered=snap,
            snap_origin=h_right.pinch_point if snap else None,
            motion_energy=0.35 + 0.25 * abs(math.sin(t)),
        )
        return bg, tr
