"""Real-time Marvel hero costumes (helmets, masks, crowns, capes, chest armor & Arc Reactors)."""

from __future__ import annotations

import math
from typing import List, Tuple

import cv2
import numpy as np

from tracker import FaceState


def _pt(cx: float, cy: float, ox: float, oy: float, ca: float, sa: float) -> Tuple[int, int]:
    return (int(round(cx + ox * ca - oy * sa)), int(round(cy + ox * sa + oy * ca)))


def _poly(cx: float, cy: float, offsets: List[Tuple[float, float]], ca: float, sa: float) -> np.ndarray:
    return np.array([_pt(cx, cy, ox, oy, ca, sa) for ox, oy in offsets], dtype=np.int32)


def _blend_poly(out: np.ndarray, pts: np.ndarray, bgr: Tuple[int, int, int], alpha: float) -> None:
    overlay = out.copy()
    cv2.fillConvexPoly(overlay, pts, bgr, cv2.LINE_AA)
    cv2.addWeighted(overlay, alpha, out, 1.0 - alpha, 0, out)


def _blend_mask_polys(
    out: np.ndarray,
    polys: List[Tuple[np.ndarray, Tuple[int, int, int], float]],
) -> None:
    """Alpha-composite multiple costume polygons onto `out` in a single fast copy."""
    overlay = out.copy()
    for pts, bgr, alpha in polys:
        if alpha >= 0.99:
            cv2.fillPoly(out, [pts], bgr, cv2.LINE_AA)
        else:
            cv2.fillPoly(overlay, [pts], bgr, cv2.LINE_AA)
    # Use the highest alpha for shared overlay for crisp speed & consistent finish
    max_a = max((a for _p, _c, a in polys if a < 0.99), default=0.0)
    if max_a > 0.0:
        cv2.addWeighted(overlay, max_a, out, 1.0 - max_a, 0, out)


def _eye_cutout_pts(cx: float, cy: float, ed: float, side: int, ca: float, sa: float, height_k: float = 0.20) -> np.ndarray:
    sx = side * ed * 0.50
    w = ed * 0.27
    h = ed * height_k
    if side < 0:
        offsets = [(sx - w, -h * 1.1), (sx + w * 0.95, -h * 0.35), (sx + w * 0.75, h * 0.9), (sx - w * 0.85, h * 0.7)]
    else:
        offsets = [(sx - w * 0.95, -h * 0.35), (sx + w, -h * 1.1), (sx + w * 0.85, h * 0.7), (sx - w * 0.75, h * 0.9)]
    return _poly(cx, cy, offsets, ca, sa)


def draw_hero_costume(out: np.ndarray, glow: np.ndarray, face: FaceState, hero_id: str) -> None:
    """Overlay head-roll-aligned armor, mask, crown, cape & chest emblem onto `out` and `glow`."""
    ex = 0.5 * (face.left_eye[0] + face.right_eye[0])
    ey = 0.5 * (face.left_eye[1] + face.right_eye[1])
    jw = face.jaw_width
    ed = face.eye_dist
    ca, sa = math.cos(face.head_roll), math.sin(face.head_roll)

    # Shoulder & chest anchor derived naturally from jaw width & head angle
    sh_y = jw * 1.18
    ch_y = jw * 1.66

    if hero_id == "doctor_strange":
        crimson = (32, 22, 168)
        dark_red = (18, 12, 108)
        gold = (45, 195, 255)
        time_green = (72, 240, 105)
        tunic = (118, 56, 28)

        # Cloak of Levitation high iconic collar & shoulders
        cape_l = _poly(ex, ey, [(-jw * 0.54, jw * 0.42), (-jw * 0.94, jw * 0.14), (-jw * 1.48, sh_y + jw * 0.65), (-jw * 0.58, sh_y + jw * 0.95)], ca, sa)
        cape_r = _poly(ex, ey, [(jw * 0.54, jw * 0.42), (jw * 0.94, jw * 0.14), (jw * 1.48, sh_y + jw * 0.65), (jw * 0.58, sh_y + jw * 0.95)], ca, sa)
        robe = _poly(ex, ey, [(-jw * 0.64, sh_y - jw * 0.25), (jw * 0.64, sh_y - jw * 0.25), (jw * 0.95, ch_y + jw * 0.9), (-jw * 0.95, ch_y + jw * 0.9)], ca, sa)
        _blend_mask_polys(out, [(robe, tunic, 0.72), (cape_l, crimson, 0.88), (cape_r, crimson, 0.88)])
        cv2.polylines(out, [cape_l, cape_r], True, gold, 2, cv2.LINE_AA)
        cv2.polylines(out, [robe], True, dark_red, 2, cv2.LINE_AA)

        # Gold Eye of Agamotto medallion on chest
        am_x, am_y = _pt(ex, ey, 0.0, ch_y - jw * 0.18, ca, sa)
        cv2.circle(out, (am_x, am_y), max(10, int(jw * 0.16)), gold, -1, cv2.LINE_AA)
        cv2.ellipse(out, (am_x, am_y), (max(8, int(jw * 0.13)), max(5, int(jw * 0.07))), math.degrees(face.head_roll), 0, 360, (24, 30, 36), 2, cv2.LINE_AA)
        cv2.circle(glow, (am_x, am_y), max(5, int(jw * 0.07)), time_green, -1, cv2.LINE_AA)

    elif hero_id == "doctor_doom":
        hood = (34, 88, 28)
        hood_dark = (22, 56, 18)
        steel = (146, 152, 158)
        steel_hi = (208, 214, 222)
        emerald = (86, 255, 52)

        # Hooded emerald cloak framing head & draping across shoulders
        cloak = _poly(ex, ey, [
            (-jw * 0.82, -jw * 0.62), (0.0, -jw * 1.18), (jw * 0.82, -jw * 0.62),
            (jw * 1.45, sh_y + jw * 0.85), (-jw * 1.45, sh_y + jw * 0.85),
        ], ca, sa)
        # Keep inner face window open by drawing side hood drapes + armored faceplate
        hood_l = _poly(ex, ey, [(-jw * 0.56, -jw * 0.55), (-jw * 0.88, -jw * 0.35), (-jw * 1.50, ch_y + jw * 0.8), (-jw * 0.55, ch_y + jw * 0.8)], ca, sa)
        hood_r = _poly(ex, ey, [(jw * 0.56, -jw * 0.55), (jw * 0.88, -jw * 0.35), (jw * 1.50, ch_y + jw * 0.8), (jw * 0.55, ch_y + jw * 0.8)], ca, sa)
        hood_top = _poly(ex, ey, [(-jw * 0.86, -jw * 0.42), (0.0, -jw * 1.18), (jw * 0.86, -jw * 0.42), (jw * 0.58, -jw * 0.68), (0.0, -jw * 0.82), (-jw * 0.58, -jw * 0.68)], ca, sa)
        _blend_mask_polys(out, [(hood_l, hood, 0.88), (hood_r, hood, 0.88), (hood_top, hood, 0.90)])
        cv2.polylines(out, [hood_l, hood_r, hood_top], True, hood_dark, 2, cv2.LINE_AA)

        # Brushed-steel Doom faceplate (jaw, nose bridge, brow) leaving piercing eye slits open
        mask_brow = _poly(ex, ey, [(-jw * 0.54, -ed * 0.68), (0.0, -ed * 0.85), (jw * 0.54, -ed * 0.68), (jw * 0.54, -ed * 0.24), (0.0, -ed * 0.08), (-jw * 0.54, -ed * 0.24)], ca, sa)
        mask_jaw = _poly(ex, ey, [(-jw * 0.54, ed * 0.16), (jw * 0.54, ed * 0.16), (jw * 0.46, ed * 1.28), (0.0, ed * 1.48), (-jw * 0.46, ed * 1.28)], ca, sa)
        _blend_mask_polys(out, [(mask_brow, steel, 0.86), (mask_jaw, steel, 0.88)])
        cv2.polylines(out, [mask_brow, mask_jaw], True, steel_hi, 2, cv2.LINE_AA)
        # Metallic mouth grille slits
        for gx in (-0.22, -0.11, 0.0, 0.11, 0.22):
            p0 = _pt(ex, ey, gx * jw, ed * 0.72, ca, sa)
            p1 = _pt(ex, ey, gx * jw, ed * 1.20, ca, sa)
            cv2.line(out, p0, p1, (48, 54, 58), 2, cv2.LINE_AA)
        # Glowing emerald shoulder clasp discs
        for side in (-1, 1):
            cx_c, cy_c = _pt(ex, ey, side * jw * 0.58, sh_y - jw * 0.08, ca, sa)
            cv2.circle(out, (cx_c, cy_c), max(8, int(jw * 0.12)), steel_hi, -1, cv2.LINE_AA)
            cv2.circle(glow, (cx_c, cy_c), max(4, int(jw * 0.06)), emerald, -1, cv2.LINE_AA)
        # Glowing eye slits
        for side in (-1, 1):
            ep = _eye_cutout_pts(ex, ey, ed, side, ca, sa, height_k=0.14)
            cv2.fillConvexPoly(glow, ep, emerald, cv2.LINE_AA)

    elif hero_id == "iron_man":
        red = (26, 26, 198)
        gold = (48, 198, 245)
        cyan = (255, 232, 90)

        # Mark-85 helmet red dome + iconic gold faceplate
        dome = _poly(ex, ey, [(-jw * 0.62, -jw * 0.52), (-jw * 0.36, -jw * 0.96), (jw * 0.36, -jw * 0.96), (jw * 0.62, -jw * 0.52), (jw * 0.58, ed * 1.15), (-jw * 0.58, ed * 1.15)], ca, sa)
        faceplate = _poly(ex, ey, [(-jw * 0.44, -jw * 0.72), (jw * 0.44, -jw * 0.72), (jw * 0.50, -ed * 0.18), (jw * 0.42, ed * 1.12), (0.0, ed * 1.38), (-jw * 0.42, ed * 1.12), (-jw * 0.50, -ed * 0.18)], ca, sa)
        # Armor chest & pauldrons
        chest = _poly(ex, ey, [(-jw * 1.28, sh_y + jw * 0.10), (-jw * 0.52, sh_y - jw * 0.20), (jw * 0.52, sh_y - jw * 0.20), (jw * 1.28, sh_y + jw * 0.10), (jw * 1.15, ch_y + jw * 0.95), (-jw * 1.15, ch_y + jw * 0.95)], ca, sa)
        _blend_mask_polys(out, [(chest, red, 0.85), (dome, red, 0.82), (faceplate, gold, 0.84)])
        cv2.polylines(out, [dome, faceplate, chest], True, (220, 240, 255), 2, cv2.LINE_AA)
        # Cheek/chin red seam line
        chin_l = _pt(ex, ey, -jw * 0.26, ed * 0.96, ca, sa)
        chin_r = _pt(ex, ey, jw * 0.26, ed * 0.96, ca, sa)
        cv2.line(out, chin_l, chin_r, red, 3, cv2.LINE_AA)

        # Glowing angular visor eye slits
        for side in (-1, 1):
            ep = _eye_cutout_pts(ex, ey, ed, side, ca, sa, height_k=0.14)
            cv2.fillConvexPoly(out, ep, (255, 255, 255), cv2.LINE_AA)
            cv2.fillConvexPoly(glow, ep, cyan, cv2.LINE_AA)

        # Iconic glowing Arc Reactor on chest
        ar_x, ar_y = _pt(ex, ey, 0.0, ch_y - jw * 0.10, ca, sa)
        ar_r = max(12, int(jw * 0.22))
        cv2.circle(out, (ar_x, ar_y), ar_r + 4, gold, 3, cv2.LINE_AA)
        cv2.circle(glow, (ar_x, ar_y), ar_r, cyan, -1, cv2.LINE_AA)
        cv2.circle(glow, (ar_x, ar_y), max(5, ar_r // 2), (255, 255, 255), -1, cv2.LINE_AA)

    elif hero_id == "thor":
        crimson = (32, 24, 178)
        armor = (58, 62, 72)
        silver = (212, 218, 228)
        bolt = (255, 204, 72)

        # Billowing crimson cape & Asgardian armored chestplate
        cape = _poly(ex, ey, [(-jw * 1.48, sh_y + jw * 0.85), (-jw * 0.72, sh_y - jw * 0.20), (jw * 0.72, sh_y - jw * 0.20), (jw * 1.48, sh_y + jw * 0.85), (jw * 1.25, ch_y + jw * 0.95), (-jw * 1.25, ch_y + jw * 0.95)], ca, sa)
        plate = _poly(ex, ey, [(-jw * 0.85, sh_y - jw * 0.15), (jw * 0.85, sh_y - jw * 0.15), (jw * 0.74, ch_y + jw * 0.9), (-jw * 0.74, ch_y + jw * 0.9)], ca, sa)
        _blend_mask_polys(out, [(cape, crimson, 0.82), (plate, armor, 0.86)])
        cv2.polylines(out, [plate], True, silver, 2, cv2.LINE_AA)

        # Iconic winged metallic helm band
        helm = _poly(ex, ey, [(-jw * 0.60, -jw * 0.45), (0.0, -jw * 0.66), (jw * 0.60, -jw * 0.45), (jw * 0.56, -jw * 0.24), (0.0, -jw * 0.34), (-jw * 0.56, -jw * 0.24)], ca, sa)
        wing_l = _poly(ex, ey, [(-jw * 0.58, -jw * 0.38), (-jw * 1.05, -jw * 0.92), (-jw * 0.82, -jw * 0.22)], ca, sa)
        wing_r = _poly(ex, ey, [(jw * 0.58, -jw * 0.38), (jw * 1.05, -jw * 0.92), (jw * 0.82, -jw * 0.22)], ca, sa)
        _blend_mask_polys(out, [(helm, silver, 0.90), (wing_l, silver, 0.92), (wing_r, silver, 0.92)])
        # 6 glowing silver chest armor discs
        for rx in (-0.34, 0.34):
            for ry in (-0.22, 0.22, 0.64):
                dx, dy = _pt(ex, ey, rx * jw, ch_y + (ry - 0.15) * jw, ca, sa)
                cv2.circle(out, (dx, dy), max(7, int(jw * 0.11)), silver, -1, cv2.LINE_AA)
                cv2.circle(glow, (dx, dy), max(4, int(jw * 0.06)), bolt, -1, cv2.LINE_AA)

    elif hero_id == "scarlet_witch":
        crimson = (48, 22, 222)
        dark_wine = (36, 14, 96)
        glow_red = (78, 38, 255)

        # Iconic Scarlet Witch horned tiara / crown
        tiara = _poly(ex, ey, [
            (-jw * 0.58, -jw * 0.28), (-jw * 0.34, -jw * 0.95), (-jw * 0.16, -jw * 0.52),
            (0.0, -jw * 0.68), (jw * 0.16, -jw * 0.52), (jw * 0.34, -jw * 0.95),
            (jw * 0.58, -jw * 0.28), (jw * 0.34, -jw * 0.36), (0.0, -jw * 0.20), (-jw * 0.34, -jw * 0.36),
        ], ca, sa)
        jacket = _poly(ex, ey, [(-jw * 1.25, sh_y + jw * 0.15), (-jw * 0.50, sh_y - jw * 0.28), (jw * 0.50, sh_y - jw * 0.28), (jw * 1.25, sh_y + jw * 0.15), (jw * 1.05, ch_y + jw * 0.92), (-jw * 1.05, ch_y + jw * 0.92)], ca, sa)
        _blend_mask_polys(out, [(jacket, dark_wine, 0.84), (tiara, crimson, 0.92)])
        cv2.polylines(out, [tiara], True, glow_red, 2, cv2.LINE_AA)
        cv2.polylines(glow, [tiara], True, glow_red, 2, cv2.LINE_AA)
        # Glowing chest hex core
        hx, hy = _pt(ex, ey, 0.0, ch_y - jw * 0.10, ca, sa)
        pts_h = np.array([_pt(hx, hy, math.cos(math.pi / 3 * i) * jw * 0.22, math.sin(math.pi / 3 * i) * jw * 0.22, ca, sa) for i in range(6)], dtype=np.int32)
        cv2.polylines(glow, [pts_h], True, glow_red, 3, cv2.LINE_AA)

    elif hero_id == "spider_man":
        sp_red = (34, 28, 212)
        sp_blue = (118, 42, 22)
        black = (18, 18, 22)
        white = (248, 250, 255)

        # Full red webbed mask over head + red/blue torso suit
        mask = _poly(ex, ey, [
            (-jw * 0.52, -jw * 0.62), (0.0, -jw * 0.88), (jw * 0.52, -jw * 0.62),
            (jw * 0.58, ed * 0.40), (jw * 0.44, ed * 1.28), (0.0, ed * 1.52),
            (-jw * 0.44, ed * 1.28), (-jw * 0.58, ed * 0.40),
        ], ca, sa)
        torso_blue = _poly(ex, ey, [(-jw * 1.25, sh_y + jw * 0.12), (jw * 1.25, sh_y + jw * 0.12), (jw * 1.05, ch_y + jw * 0.92), (-jw * 1.05, ch_y + jw * 0.92)], ca, sa)
        torso_red = _poly(ex, ey, [(-jw * 0.62, sh_y - jw * 0.18), (jw * 0.62, sh_y - jw * 0.18), (jw * 0.44, ch_y + jw * 0.92), (-jw * 0.44, ch_y + jw * 0.92)], ca, sa)
        _blend_mask_polys(out, [(torso_blue, sp_blue, 0.84), (torso_red, sp_red, 0.88), (mask, sp_red, 0.86)])

        # Mask web lines radiating from nose bridge
        nx, ny = _pt(ex, ey, 0.0, ed * 0.25, ca, sa)
        for ang_d in range(0, 360, 40):
            ar = math.radians(ang_d) + face.head_roll
            px = int(nx + math.cos(ar) * jw * 0.52)
            py = int(ny + math.sin(ar) * jw * 0.62)
            cv2.line(out, (nx, ny), (px, py), black, 1, cv2.LINE_AA)
        cv2.ellipse(out, (nx, ny), (max(10, int(jw * 0.30)), max(10, int(jw * 0.36))), math.degrees(face.head_roll), 0, 360, black, 1, cv2.LINE_AA)

        # Iconic expressive angled white Spider-Man eye lenses
        for side in (-1, 1):
            ep = _eye_cutout_pts(ex, ey, ed, side, ca, sa, height_k=0.34)
            cv2.fillConvexPoly(out, ep, white, cv2.LINE_AA)
            cv2.polylines(out, [ep], True, black, 4, cv2.LINE_AA)

        # Black chest spider emblem
        sx, sy = _pt(ex, ey, 0.0, ch_y - jw * 0.05, ca, sa)
        cv2.ellipse(out, (sx, sy), (max(5, int(jw * 0.08)), max(8, int(jw * 0.14))), math.degrees(face.head_roll), 0, 360, black, -1, cv2.LINE_AA)
        for side in (-1, 1):
            for ly in (-0.16, -0.06, 0.06, 0.18):
                cv2.line(out, (sx, sy), _pt(sx, sy, side * jw * 0.26, ly * jw, ca, sa), black, 2, cv2.LINE_AA)

    elif hero_id == "infinity":
        gold = (42, 198, 245)
        bronze = (28, 122, 175)
        navy = (88, 38, 24)
        stone_cols = [(255, 195, 45), (45, 228, 255), (60, 38, 255), (255, 48, 200), (55, 242, 95), (32, 148, 255)]

        # Thanos / Cosmic Golden Battle Helm & Shoulder Pauldrons
        helm = _poly(ex, ey, [(-jw * 0.60, -jw * 0.35), (-jw * 0.44, -jw * 0.94), (0.0, -jw * 0.78), (jw * 0.44, -jw * 0.94), (jw * 0.60, -jw * 0.35), (jw * 0.42, -jw * 0.22), (0.0, -jw * 0.06), (-jw * 0.42, -jw * 0.22)], ca, sa)
        armor = _poly(ex, ey, [(-jw * 1.42, sh_y + jw * 0.05), (-jw * 0.56, sh_y - jw * 0.25), (jw * 0.56, sh_y - jw * 0.25), (jw * 1.42, sh_y + jw * 0.05), (jw * 1.22, ch_y + jw * 0.95), (-jw * 1.22, ch_y + jw * 0.95)], ca, sa)
        _blend_mask_polys(out, [(armor, navy, 0.85), (helm, gold, 0.90)])
        cv2.polylines(out, [armor], True, gold, 3, cv2.LINE_AA)
        cv2.polylines(out, [helm], True, bronze, 2, cv2.LINE_AA)

        # 6 glowing Infinity Stones embedded across chest arc!
        for i, scol in enumerate(stone_cols):
            ox = (i - 2.5) * jw * 0.22
            oy = ch_y - jw * 0.14 + abs(i - 2.5) * jw * 0.05
            sx, sy = _pt(ex, ey, ox, oy, ca, sa)
            cv2.circle(glow, (sx, sy), max(6, int(jw * 0.085)), scol, -1, cv2.LINE_AA)
            cv2.circle(out, (sx, sy), max(3, int(jw * 0.04)), (255, 255, 255), -1, cv2.LINE_AA)
