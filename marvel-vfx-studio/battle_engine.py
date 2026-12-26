"""2-Player Real-Time Marvel Hero Battle Engine (Virtual Health, Shields, Ultimates & KO)."""

from __future__ import annotations

import math
import random
import time
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

import cv2
import numpy as np

from costumes import draw_hero_costume
from tracker import FaceState, HandState, Point2D, TrackingResult
from vfx_engine import (
    EFFECT_LIST,
    INFINITY_STONES_BGR,
    MarvelVFXEngine,
    _draw_faceted_stone,
    _draw_lightning_bolt,
    _rot_poly,
)

# Playable battle heroes (excludes "auto")
BATTLE_HEROES: List[Tuple[str, str, Tuple[int, int, int], str]] = [
    ("doctor_strange", "Doctor Strange", (22, 168, 255), "Mirror Dimension"),
    ("doctor_doom", "Doctor Doom", (92, 255, 48), "Latverian Nova"),
    ("iron_man", "Iron Man", (255, 224, 48), "Unibeam Overdrive"),
    ("thor", "Thor", (255, 198, 68), "Bifrost Strike"),
    ("scarlet_witch", "Scarlet Witch", (72, 34, 255), "Chaos Hex Wave"),
    ("spider_man", "Spider-Man", (240, 245, 252), "Web Barrage"),
    ("infinity", "Infinity Snap", (45, 208, 255), "Infinity Snap!"),
]

HERO_INFO: Dict[str, Tuple[str, Tuple[int, int, int], str]] = {
    hid: (hname, hbgr, hult) for hid, hname, hbgr, hult in BATTLE_HEROES
}


@dataclass
class Projectile:
    owner: int                  # 1 or 2
    hero_id: str
    x: float
    y: float
    vx: float
    vy: float
    radius: float
    damage: int
    color_bgr: Tuple[int, int, int]
    kind: str = "bolt"          # "bolt" | "heavy" | "snap" | "ult" | "web"
    life: float = 2.4


@dataclass
class FloatingText:
    text: str
    x: float
    y: float
    vy: float
    color_bgr: Tuple[int, int, int]
    life: float
    max_life: float
    scale: float = 0.72


@dataclass
class FighterState:
    pid: int                    # 1 (left) or 2 (right)
    hero_id: str = "doctor_strange"
    hp: float = 100.0
    max_hp: float = 100.0
    hp_trail: float = 100.0     # delayed white damage bar
    ult: float = 0.0            # 0..100
    wins: int = 0
    shielding: bool = False
    hit_flash: float = 0.0
    attack_cd: float = 0.0
    heavy_cd: float = 0.0
    heal_cd: float = 0.0
    anchor: Point2D = (240.0, 270.0)
    prev_pinch: float = 0.0
    prev_hands: List[HandState] = field(default_factory=list)


class MarvelBattleEngine:
    """Runs live 2-player gesture battles inside Marvel VFX Studio (Human vs Human OR Human vs AI Bot)."""

    def __init__(self) -> None:
        self.p1 = FighterState(pid=1, hero_id="doctor_strange", anchor=(230.0, 270.0))
        self.p2 = FighterState(pid=2, hero_id="doctor_doom", anchor=(730.0, 270.0))
        self.p2_is_ai: bool = False  # Default to real Human P2 so second-player tracking always runs immediately!
        self.show_costumes: bool = True
        self.projectiles: List[Projectile] = []
        self.popups: List[FloatingText] = []
        self.winner: Optional[int] = None
        self.round_num: int = 1
        self.t: float = 0.0
        self._last_t: float = time.perf_counter()
        self._ai_timer: float = 0.8
        self._ai_shield_timer: float = 0.0
        self._vfx_p1 = MarvelVFXEngine()
        self._vfx_p2 = MarvelVFXEngine()
        # Sub-renderers skip their own HUD & bloom so battle compositing runs cleanly in one pass
        self._vfx_p1.show_hud_telemetry = False
        self._vfx_p2.show_hud_telemetry = False
        self._vfx_p1.bloom_strength = 0.0
        self._vfx_p2.bloom_strength = 0.0

    def set_heroes(self, p1_hero: str, p2_hero: str) -> None:
        if p1_hero in HERO_INFO:
            self.p1.hero_id = p1_hero
        if p2_hero in HERO_INFO:
            self.p2.hero_id = p2_hero

    def reset_round(self, reset_scores: bool = False) -> None:
        for p in (self.p1, self.p2):
            p.hp = p.max_hp
            p.hp_trail = p.max_hp
            p.ult = 0.0
            p.shielding = False
            p.hit_flash = 0.0
            p.attack_cd = 0.25
            p.heavy_cd = 0.35
            p.heal_cd = 0.0
            if reset_scores:
                p.wins = 0
        self.projectiles.clear()
        self.popups.clear()
        self.winner = None
        if reset_scores:
            self.round_num = 1
        else:
            self.round_num += 1
        self._ai_timer = 0.9
        self._ai_shield_timer = 0.0

    def _spawn_popup(self, text: str, x: float, y: float, color_bgr: Tuple[int, int, int], scale: float = 0.72, life: float = 0.95) -> None:
        # Stagger vertically if another popup is nearby so combat text never overlaps
        for existing in self.popups:
            if abs(existing.x - x) < 110.0 and abs(existing.y - y) < 28.0:
                y = existing.y - 30.0
        self.popups.append(FloatingText(text, x, max(82.0, y), -52.0, color_bgr, life, life, scale))

    def _fire(self, attacker: FighterState, origin: Point2D, target: Point2D, kind: str) -> None:
        hname, col, ult_name = HERO_INFO.get(attacker.hero_id, HERO_INFO["doctor_strange"])
        dx = target[0] - origin[0]
        dy = target[1] - origin[1]
        d = max(1.0, math.hypot(dx, dy))
        ux, uy = dx / d, dy / d

        if kind == "ult":
            spd, rad, dmg, ult_gain = 640.0, 38.0, 32, 0.0
            attacker.ult = 0.0
            self._spawn_popup(ult_name.upper(), origin[0], origin[1] - 42, col, scale=0.78, life=1.15)
        elif kind == "snap":
            spd, rad, dmg, ult_gain = 720.0, 24.0, 22, 22.0
        elif kind == "heavy":
            spd, rad, dmg, ult_gain = 560.0, 20.0, 16, 18.0
        else:
            spd, rad, dmg, ult_gain = 650.0, 14.0, 12, 14.0

        attacker.ult = min(100.0, attacker.ult + ult_gain)
        self.projectiles.append(
            Projectile(
                owner=attacker.pid,
                hero_id=attacker.hero_id,
                x=origin[0],
                y=origin[1],
                vx=ux * spd,
                vy=uy * spd,
                radius=rad,
                damage=dmg,
                color_bgr=col,
                kind="web" if (attacker.hero_id == "spider_man" and kind == "bolt") else kind,
            )
        )

    def _apply_damage(self, defender: FighterState, dmg: int, hit_x: float, hit_y: float, kind: str) -> None:
        if self.winner is not None:
            return
        if defender.shielding and kind != "ult":
            reduced = max(2, int(round(dmg * 0.30)))
            defender.hp = max(0.0, defender.hp - reduced)
            defender.ult = min(100.0, defender.ult + 6.0)
            self._spawn_popup(f"BLOCK -{reduced}", hit_x, hit_y - 24, (238, 224, 90), scale=0.62)
        else:
            defender.hp = max(0.0, defender.hp - dmg)
            defender.hit_flash = 1.0
            defender.ult = min(100.0, defender.ult + 8.0)
            tag = f"-{dmg} CRIT!" if kind in ("snap", "ult") else f"-{dmg}"
            col = (60, 65, 255) if kind in ("snap", "ult") else (110, 185, 255)
            self._spawn_popup(tag, hit_x, hit_y - 26, col, scale=0.92 if kind == "ult" else 0.72)

        if defender.hp <= 0.0:
            self.winner = 2 if defender.pid == 1 else 1
            winner_f = self.p1 if self.winner == 1 else self.p2
            winner_f.wins += 1

    def _process_fighter_controls(
        self,
        f: FighterState,
        opp: FighterState,
        hands: List[HandState],
        dt: float,
    ) -> None:
        f.attack_cd = max(0.0, f.attack_cd - dt)
        f.heavy_cd = max(0.0, f.heavy_cd - dt)
        f.heal_cd = max(0.0, f.heal_cd - dt)
        f.shielding = False
        f.prev_hands = hands

        if not hands or self.winner is not None:
            return

        # Track fighter's anchor position from their primary hand/face
        f.anchor = (
            0.75 * f.anchor[0] + 0.25 * hands[0].palm_center[0],
            0.75 * f.anchor[1] + 0.25 * hands[0].palm_center[1],
        )

        # Two-hand Ultimate trigger: bring both hands close on your side with full Ult
        if len(hands) >= 2 and f.ult >= 100.0:
            d_hands = math.hypot(hands[0].palm_center[0] - hands[1].palm_center[0], hands[0].palm_center[1] - hands[1].palm_center[1])
            if d_hands < max(110.0, hands[0].palm_radius * 2.5):
                mid = ((hands[0].palm_center[0] + hands[1].palm_center[0]) * 0.5, (hands[0].palm_center[1] + hands[1].palm_center[1]) * 0.5)
                self._fire(f, mid, opp.anchor, "ult")
                return

        for h in hands:
            g = h.gesture
            # Block incoming projectiles with OPEN_PALM shield
            if g == "OPEN_PALM":
                f.shielding = True

            # Snap / Pinch release -> Critical strike!
            if f.prev_pinch > 0.68 and h.pinch_strength < 0.36 and f.heavy_cd <= 0.0:
                self._fire(f, h.pinch_point, opp.anchor, "ult" if f.ult >= 100.0 else "snap")
                f.heavy_cd = 0.85
            f.prev_pinch = max(f.prev_pinch * 0.88, h.pinch_strength)

            # Aimed energy bolts
            if g in ("POINT", "FINGER_GUN", "THWIP", "ROCK") and f.attack_cd <= 0.0:
                self._fire(f, h.fingertips[1], opp.anchor, "ult" if f.ult >= 100.0 else "bolt")
                f.attack_cd = 0.52

            # Heavy punch / Fist blast
            if g in ("FIST", "CLAW") and f.heavy_cd <= 0.0 and (h.speed > 130.0 or g == "FIST"):
                self._fire(f, h.palm_center, opp.anchor, "ult" if f.ult >= 100.0 else "heavy")
                f.heavy_cd = 0.92

            # Tactical self-heal with PEACE / OK
            if g in ("PEACE", "OK") and f.heal_cd <= 0.0 and f.hp < f.max_hp:
                heal = min(6.0, f.max_hp - f.hp)
                f.hp += heal
                f.heal_cd = 3.2
                self._spawn_popup(f"+{int(round(heal))} HP", f.anchor[0], f.anchor[1] - 48, (75, 245, 110), scale=0.65)

    def _update_ai_p2(self, w: int, h: int, dt: float) -> Tuple[List[HandState], Optional[FaceState]]:
        """Virtual AI rival controller on the right half of the arena."""
        p2 = self.p2
        p1 = self.p1
        p2.attack_cd = max(0.0, p2.attack_cd - dt)
        p2.heavy_cd = max(0.0, p2.heavy_cd - dt)
        p2.heal_cd = max(0.0, p2.heal_cd - dt)

        # Hover naturally on the right side
        tx = w * 0.76 + math.sin(self.t * 1.1) * (w * 0.05)
        ty = h * 0.52 + math.cos(self.t * 1.45) * (h * 0.12)
        p2.anchor = (tx, ty)

        # Block incoming player projectiles reactively
        incoming = any(pr.owner == 1 and pr.x > w * 0.45 for pr in self.projectiles)
        if incoming and random.random() < 0.06:
            self._ai_shield_timer = 0.55
        self._ai_shield_timer = max(0.0, self._ai_shield_timer - dt)
        p2.shielding = self._ai_shield_timer > 0.0

        # Periodic attacks & ultimates
        self._ai_timer -= dt
        gesture = "OPEN_PALM" if p2.shielding else "OPEN_PALM"
        if self.winner is None and self._ai_timer <= 0.0:
            if p2.ult >= 100.0:
                self._fire(p2, (tx - 35, ty), p1.anchor, "ult")
                gesture = "FIST"
            elif random.random() < 0.35:
                self._fire(p2, (tx - 35, ty), p1.anchor, "heavy")
                gesture = "FIST"
            else:
                self._fire(p2, (tx - 40, ty - 10), p1.anchor, "bolt")
                gesture = "POINT"
            self._ai_timer = random.uniform(1.15, 1.85)

        # Build a clean virtual rival hand + face for rendering hero VFX on right half
        palm = (tx, ty)
        wrist = (tx, ty + 44.0)
        tips = [
            (tx - 48, ty - 18), (tx - 38, ty - 48), (tx, ty - 56),
            (tx + 34, ty - 46), (tx + 50, ty - 18),
        ]
        lms = [wrist] + [palm] * 3 + [tips[0]] + [palm] * 3 + [tips[1]] + [palm] * 3 + [tips[2]] + [palm] * 3 + [tips[3]] + [palm] * 3 + [tips[4]]
        ai_hand = HandState(
            handedness="AI",
            landmarks=lms,
            palm_center=palm,
            palm_radius=54.0,
            wrist=wrist,
            fingertips=tips,
            gesture=gesture,
            pinch_dist=0.75,
            pinch_strength=0.15,
            pinch_point=tips[1],
            angle_rad=-math.pi * 0.5,
            openness=1.0 if p2.shielding else 0.5,
            index_dir=(-0.95, 0.0),
            depth_scale=1.0,
        )
        fx, fy = int(tx), int(h * 0.34 + math.sin(self.t * 1.1) * 6)
        ai_face = FaceState(
            bbox=(fx - 50, fy - 64, 100, 128),
            left_eye=(fx - 18.0, fy - 4.0),
            right_eye=(fx + 18.0, fy - 4.0),
            nose_tip=(float(fx), fy + 10.0),
            mouth_center=(float(fx), fy + 26.0),
            forehead=(float(fx), fy - 58.0),
            jaw_width=98.0,
            eye_dist=36.0,
            emotion="INTENSE" if p2.hp > 35 else "POWER SURGE",
            energy_boost=0.65,
            mouth_open=0.15 if p2.hp > 35 else 0.55,
        )
        return [ai_hand], ai_face

    def _draw_hero_aura_only(self, out: np.ndarray, glow: np.ndarray, hero_id: str, tr: TrackingResult, engine: MarvelVFXEngine, x_slice: Optional[slice] = None) -> None:
        boost = tr.face.energy_boost if tr.face else 0.45
        if x_slice is not None and hero_id in ("doctor_doom", "thor", "scarlet_witch"):
            # Grade only this player's half of the arena so the opponent's costume colors stay vibrant!
            half_out = out[:, x_slice].copy()
            if hero_id == "doctor_doom":
                engine._fx_doctor_doom(half_out, np.zeros_like(half_out), TrackingResult(), boost)
            elif hero_id == "thor":
                engine._fx_thor(half_out, np.zeros_like(half_out), TrackingResult(), boost)
            elif hero_id == "scarlet_witch":
                engine._fx_scarlet_witch(half_out, np.zeros_like(half_out), TrackingResult(), boost)
            out[:, x_slice] = half_out
            # Run VFX onto shared glow without re-grading the whole frame
            dummy = out.copy()
            if hero_id == "doctor_doom":
                engine._fx_doctor_doom(dummy, glow, tr, boost)
            elif hero_id == "thor":
                engine._fx_thor(dummy, glow, tr, boost)
            elif hero_id == "scarlet_witch":
                engine._fx_scarlet_witch(dummy, glow, tr, boost)
            return
        if hero_id == "doctor_strange":
            engine._fx_doctor_strange(glow, tr, boost)
        elif hero_id == "doctor_doom":
            engine._fx_doctor_doom(out, glow, tr, boost)
        elif hero_id == "iron_man":
            engine._fx_iron_man(glow, tr, boost)
        elif hero_id == "thor":
            engine._fx_thor(out, glow, tr, boost)
        elif hero_id == "scarlet_witch":
            engine._fx_scarlet_witch(out, glow, tr, boost)
        elif hero_id == "spider_man":
            engine._fx_spider_man(glow, tr, boost)
        elif hero_id == "infinity":
            engine._fx_infinity(glow, tr, boost)

    def _draw_hp_hud(self, out: np.ndarray, w: int, h: int) -> None:
        # Top-left P1 bar & top-right P2 bar
        bar_w = int(w * 0.37)
        bar_h = 22
        y_top = 24

        for f, is_left in ((self.p1, True), (self.p2, False)):
            hname, col, _ult = HERO_INFO.get(f.hero_id, HERO_INFO["doctor_strange"])
            x0 = 24 if is_left else w - 24 - bar_w
            x1 = x0 + bar_w

            # Back plate
            cv2.rectangle(out, (x0 - 4, y_top - 4), (x1 + 4, y_top + bar_h + 16), (14, 18, 28), -1)
            cv2.rectangle(out, (x0 - 4, y_top - 4), (x1 + 4, y_top + bar_h + 16), col, 1)

            # Delayed white damage trail
            trail_w = int(bar_w * (max(0.0, f.hp_trail) / f.max_hp))
            hp_w = int(bar_w * (max(0.0, f.hp) / f.max_hp))
            if is_left:
                cv2.rectangle(out, (x0, y_top), (x0 + trail_w, y_top + bar_h), (235, 240, 250), -1)
                cv2.rectangle(out, (x0, y_top), (x0 + hp_w, y_top + bar_h), col, -1)
            else:
                cv2.rectangle(out, (x1 - trail_w, y_top), (x1, y_top + bar_h), (235, 240, 250), -1)
                cv2.rectangle(out, (x1 - hp_w, y_top), (x1, y_top + bar_h), col, -1)

            # ULT meter strip right below HP bar
            ult_y = y_top + bar_h + 5
            ult_w = int(bar_w * (f.ult / 100.0))
            ult_col = (55, 235, 255) if f.ult >= 100.0 else (180, 150, 70)
            cv2.rectangle(out, (x0, ult_y), (x1, ult_y + 6), (26, 32, 46), -1)
            if is_left:
                cv2.rectangle(out, (x0, ult_y), (x0 + ult_w, ult_y + 6), ult_col, -1)
            else:
                cv2.rectangle(out, (x1 - ult_w, ult_y), (x1, ult_y + 6), ult_col, -1)

            # Labels
            tag = f"P{f.pid}" + (" (AI)" if (f.pid == 2 and self.p2_is_ai) else "")
            hp_txt = f"{tag} {hname.upper()}  {int(math.ceil(f.hp))} HP"
            if f.ult >= 100.0:
                hp_txt += "  [ULT READY]"
            cv2.putText(out, hp_txt, (x0 + 4, y_top - 8), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (245, 248, 255), 1, cv2.LINE_AA)

            # Round win pips
            for wi in range(3):
                px = (x0 + 10 + wi * 16) if is_left else (x1 - 10 - wi * 16)
                py = ult_y + 18
                cv2.circle(out, (px, py), 5, (45, 215, 255) if wi < f.wins else (58, 68, 86), -1 if wi < f.wins else 1, cv2.LINE_AA)

        # Center VS badge + pill for round number
        cv2.circle(out, (w // 2, y_top + 13), 24, (14, 18, 28), -1)
        cv2.circle(out, (w // 2, y_top + 13), 24, (238, 211, 34), 2, cv2.LINE_AA)
        cv2.putText(out, "VS", (w // 2 - 12, y_top + 18), cv2.FONT_HERSHEY_SIMPLEX, 0.56, (255, 255, 255), 2, cv2.LINE_AA)
        cv2.rectangle(out, (w // 2 - 18, y_top + 40), (w // 2 + 18, y_top + 58), (14, 18, 28), -1)
        cv2.rectangle(out, (w // 2 - 18, y_top + 40), (w // 2 + 18, y_top + 58), (90, 120, 180), 1)
        cv2.putText(out, f"R{self.round_num}", (w // 2 - 11, y_top + 53), cv2.FONT_HERSHEY_SIMPLEX, 0.44, (235, 242, 255), 1, cv2.LINE_AA)

    def render(self, frame_bgr: np.ndarray, tr: TrackingResult) -> np.ndarray:
        now = time.perf_counter()
        dt = float(np.clip(now - self._last_t, 0.001, 0.06))
        self._last_t = now
        self.t += dt

        out = frame_bgr.copy()
        h, w = out.shape[:2]
        mid_x = w * 0.5
        glow = np.zeros_like(out)

        # Subtle glowing arena center divider
        cv2.line(glow, (int(mid_x), 68), (int(mid_x), h - 18), (90, 120, 180), 2, cv2.LINE_AA)

        # Partition detected hands & faces to P1 (left) and P2 (right)
        p1_hands = [hd for hd in tr.hands if hd.palm_center[0] < mid_x]
        p2_hands = [hd for hd in tr.hands if hd.palm_center[0] >= mid_x]
        all_faces = tr.faces if tr.faces else ([tr.face] if tr.face else [])
        p1_face = next((fc for fc in all_faces if fc.nose_tip[0] < mid_x), None)
        p2_face = next((fc for fc in all_faces if fc.nose_tip[0] >= mid_x), None)

        if self.p2_is_ai:
            ai_hands, ai_face = self._update_ai_p2(w, h, dt)
            p2_hands = ai_hands
            p2_face = ai_face
            # Draw sleek holographic AI rival silhouette on right half
            ax, ay = int(self.p2.anchor[0]), int(h * 0.86)
            cv2.ellipse(out, (ax, ay), (95, 140), 0, 180, 360, (34, 42, 60), -1)
            cv2.circle(out, (int(ai_face.nose_tip[0]), int(ai_face.nose_tip[1])), 44, (62, 74, 98), -1)
            cv2.circle(glow, (int(ai_face.nose_tip[0]), int(ai_face.nose_tip[1])), 48, HERO_INFO[self.p2.hero_id][1], 2, cv2.LINE_AA)
        else:
            if p2_face:
                self.p2.anchor = (p2_face.nose_tip[0], p2_face.nose_tip[1] + 40)
            self._process_fighter_controls(self.p2, self.p1, p2_hands, dt)

        if p1_face:
            self.p1.anchor = (p1_face.nose_tip[0], p1_face.nose_tip[1] + 40)
        self._process_fighter_controls(self.p1, self.p2, p1_hands, dt)

        # Render distinct hero COSTUMES + VFX on BOTH players simultaneously!
        if self.show_costumes:
            if p1_face is not None:
                draw_hero_costume(out, glow, p1_face, self.p1.hero_id)
            if p2_face is not None:
                draw_hero_costume(out, glow, p2_face, self.p2.hero_id)
        tr_p1 = TrackingResult(hands=p1_hands, face=p1_face)
        tr_p2 = TrackingResult(hands=p2_hands, face=p2_face)
        self._draw_hero_aura_only(out, glow, self.p1.hero_id, tr_p1, self._vfx_p1, x_slice=slice(0, int(mid_x)))
        self._draw_hero_aura_only(out, glow, self.p2.hero_id, tr_p2, self._vfx_p2, x_slice=slice(int(mid_x), w))

        # Subtle live tracking status pills so both players know they're locked in
        p1_stat = f"P1: {len(p1_hands)}H" + (" + F" if p1_face else "")
        p2_stat = "P2: AI RIVAL" if self.p2_is_ai else (f"P2: {len(p2_hands)}H" + (" + F" if p2_face else ""))
        p1_col = (80, 235, 130) if (p1_hands or p1_face) else (90, 175, 255)
        p2_col = (80, 235, 130) if (self.p2_is_ai or p2_hands or p2_face) else (90, 175, 255)
        cv2.putText(out, p1_stat, (28, 86), cv2.FONT_HERSHEY_SIMPLEX, 0.44, p1_col, 1, cv2.LINE_AA)
        cv2.putText(out, p2_stat, (w - 135, 86), cv2.FONT_HERSHEY_SIMPLEX, 0.44, p2_col, 1, cv2.LINE_AA)
        if not self.p2_is_ai and not p2_hands and p2_face is None:
            cv2.putText(out, "PLAYER 2: STEP INTO RIGHT HALF", (int(w * 0.56), int(h * 0.52)), cv2.FONT_HERSHEY_SIMPLEX, 0.56, (180, 210, 250), 2, cv2.LINE_AA)

        # Draw active blocking shields
        for f in (self.p1, self.p2):
            if f.shielding:
                col = HERO_INFO[f.hero_id][1]
                sx = int(f.anchor[0] + (58 if f.pid == 1 else -58))
                sy = int(f.anchor[1])
                ang0, ang1 = (-75, 75) if f.pid == 1 else (105, 255)
                cv2.ellipse(glow, (sx, sy), (46, 86), 0, ang0, ang1, col, 6, cv2.LINE_AA)
                cv2.ellipse(glow, (sx, sy), (38, 76), 0, ang0, ang1, (255, 255, 255), 2, cv2.LINE_AA)

        # Update & draw flying projectiles
        alive_p: List[Projectile] = []
        for pr in self.projectiles:
            pr.life -= dt
            if pr.life <= 0:
                continue
            pr.x += pr.vx * dt
            pr.y += pr.vy * dt
            if pr.x < -50 or pr.x > w + 50 or pr.y < -50 or pr.y > h + 50:
                continue

            # Draw projectile styled per hero
            px, py, rad = int(pr.x), int(pr.y), int(pr.radius)
            if pr.kind == "ult":
                cv2.circle(glow, (px, py), rad + 10, pr.color_bgr, -1, cv2.LINE_AA)
                cv2.circle(glow, (px, py), max(8, rad // 2), (255, 255, 255), -1, cv2.LINE_AA)
                cv2.polylines(glow, [_rot_poly(px, py, rad * 1.4, 6, self.t * 8.0)], True, pr.color_bgr, 3, cv2.LINE_AA)
            elif pr.hero_id == "infinity":
                _draw_faceted_stone(glow, px, py, rad * 1.15, random.choice(INFINITY_STONES_BGR), self.t * 9.0)
            elif pr.hero_id == "thor":
                tail = (pr.x - pr.vx * 0.06, pr.y - pr.vy * 0.06)
                _draw_lightning_bolt(glow, tail, (pr.x, pr.y), pr.color_bgr, (255, 255, 255), segments=6, jitter=12, thickness=3, branch_prob=0.2)
            else:
                tail = (int(pr.x - pr.vx * 0.055), int(pr.y - pr.vy * 0.055))
                cv2.line(glow, tail, (px, py), pr.color_bgr, max(4, rad), cv2.LINE_AA)
                cv2.circle(glow, (px, py), rad, pr.color_bgr, -1, cv2.LINE_AA)
                cv2.circle(glow, (px, py), max(3, rad // 2), (255, 255, 255), -1, cv2.LINE_AA)

            # Hit detection against opponent zone
            defender = self.p2 if pr.owner == 1 else self.p1
            dx = pr.x - defender.anchor[0]
            dy = pr.y - defender.anchor[1]
            if math.hypot(dx, dy) < (66.0 + pr.radius):
                self._apply_damage(defender, pr.damage, pr.x, pr.y, pr.kind)
                self._vfx_p1._trigger_impact(pr.x, pr.y, pr.color_bgr, power=1.2 if pr.kind == "ult" else 0.65)
                continue
            alive_p.append(pr)
        self.projectiles = alive_p

        # Update sub-engine particles & shockwaves
        self._vfx_p1._update_physics(dt, glow)
        self._vfx_p2._update_physics(dt, glow)

        # Half-res cinematic bloom pass
        small = cv2.resize(glow, (max(1, w // 2), max(1, h // 2)), interpolation=cv2.INTER_AREA)
        blur = cv2.resize(cv2.GaussianBlur(small, (19, 19), 0), (w, h), interpolation=cv2.INTER_LINEAR)
        out = np.clip(out.astype(np.float32) + glow.astype(np.float32) * 0.95 + blur.astype(np.float32) * 0.68, 0, 255).astype(np.uint8)

        # Smooth HP drain bars & hit flashes
        for f, x_slice in ((self.p1, slice(0, int(mid_x))), (self.p2, slice(int(mid_x), w))):
            if f.hp_trail > f.hp:
                f.hp_trail = max(f.hp, f.hp_trail - dt * 42.0)
            else:
                f.hp_trail = f.hp
            if f.hit_flash > 0.02:
                flash = np.full_like(out[:, x_slice], (40, 40, 235))
                out[:, x_slice] = cv2.addWeighted(out[:, x_slice], 1.0 - f.hit_flash * 0.35, flash, f.hit_flash * 0.35, 0)
                f.hit_flash *= 0.80

        # Impact shake
        if self._vfx_p1.shake_mag > 0.5:
            sx = int(round(random.uniform(-self._vfx_p1.shake_mag, self._vfx_p1.shake_mag)))
            sy = int(round(random.uniform(-self._vfx_p1.shake_mag, self._vfx_p1.shake_mag)))
            out = cv2.warpAffine(out, np.float32([[1, 0, sx], [0, 1, sy]]), (w, h), borderMode=cv2.BORDER_REFLECT_101)
            self._vfx_p1.shake_mag *= 0.76

        # Floating damage / heal / block popups
        alive_pop: List[FloatingText] = []
        for pop in self.popups:
            pop.life -= dt
            if pop.life <= 0:
                continue
            pop.y += pop.vy * dt
            cv2.putText(out, pop.text, (int(pop.x - 36), int(pop.y)), cv2.FONT_HERSHEY_SIMPLEX, pop.scale, (0, 0, 0), 4, cv2.LINE_AA)
            cv2.putText(out, pop.text, (int(pop.x - 36), int(pop.y)), cv2.FONT_HERSHEY_SIMPLEX, pop.scale, pop.color_bgr, 2, cv2.LINE_AA)
            alive_pop.append(pop)
        self.popups = alive_pop

        # Draw crisp Health / ULT HUD
        self._draw_hp_hud(out, w, h)

        # Winner / KO Banner
        if self.winner is not None:
            wf = self.p1 if self.winner == 1 else self.p2
            wname, wcol, _ = HERO_INFO.get(wf.hero_id, HERO_INFO["doctor_strange"])
            cv2.rectangle(out, (int(w * 0.20), int(h * 0.36)), (int(w * 0.80), int(h * 0.62)), (10, 14, 22), -1)
            cv2.rectangle(out, (int(w * 0.20), int(h * 0.36)), (int(w * 0.80), int(h * 0.62)), wcol, 3)
            cv2.putText(out, f"K.O.!  PLAYER {self.winner} WINS", (int(w * 0.27), int(h * 0.47)), cv2.FONT_HERSHEY_SIMPLEX, 1.05, wcol, 3, cv2.LINE_AA)
            cv2.putText(out, f"{wname.upper()}  —  Press [SPACE] for Rematch", (int(w * 0.27), int(h * 0.56)), cv2.FONT_HERSHEY_SIMPLEX, 0.58, (235, 242, 255), 1, cv2.LINE_AA)
        else:
            cv2.putText(
                out,
                "POINT/GUN: Bolt | FIST: Heavy | PINCH+SNAP: Crit | OPEN PALM: Shield | PEACE/OK: Heal | SPACE: Rematch",
                (int(w * 0.08), h - 14),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.42,
                (195, 210, 228),
                1,
                cv2.LINE_AA,
            )

        return out
