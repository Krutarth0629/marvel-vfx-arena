# Marvel VFX Studio

Real-time **Marvel hand-gesture & face-expression VFX** desktop app built with OpenCV, MediaPipe Tasks (`hand_landmarker.task` + `face_landmarker.task`), and a dark cinema `tkinter` UI.

## How to Run

Double-click **`Run_Marvel_VFX.bat`**, or run:

```powershell
cd E:\CV\marvel-vfx-studio
python app.py
```

If no webcam is attached, the app automatically falls back to the built-in **Demo Scene** so you can preview every effect immediately.

## Sources

- **Camera Selector Dropdown + `↻` Refresh** — Auto-detects all connected & virtual webcams (`Camera 0`, `Camera 1`, `Camera 2`, Camo, USB webcams, OBS Virtual Camera, etc.) and switches live on selection
- **Use Cam (`C`)** — Activate or cycle through all detected webcams
- **Video File** — Test on any `.mp4`, `.avi`, `.mov`, `.mkv`, or `.webm` clip
- **Demo** — Built-in animated 2-hand + face silhouette
- **Phone Cam URL** — Connect to an IP webcam stream (e.g., `http://192.168.1.x:8080/video`)

## Hand Gestures, Face & Two-Hand Combos

- **Pinch** — Continuously controls focus size & energy at your pinching fingertips (Eldritch mini-mandala, Doom singularity, 3D Iron Man holo-cube, Spider-Man taut web, converging Infinity Stones).
- **Pinch Release / Snap** — Fires a radial shockwave, spark burst, camera shake & subtle RGB chromatic split in any mode.
- **Point / Finger Gun** — Aims a live directional energy beam (Eldritch whip, Doom beam, Repulsor laser, Thor lightning lance, Scarlet beam).
- **OK / Peace** — Doctor Strange Time-Stone loop (`OK`) or swirling Sling Ring Portal (`Peace`).
- **Claw / Fist** — Scarlet Witch telekinetic hex halos, Doom power slam, or heavy charge.
- **Thwip / Rock** — Spider-Man web shooter with anchor splat ring.
- **Hands Close / Pull Apart / Clap** — Builds a shared Energy Sphere core, tears lightning arcs apart, or unleashes a Clap Shockwave!
- **Face Expressions & Head Tilt** — Masks, visors, crowns, and eye flares tilt naturally with your head (`roll`), while smiling, squinting (`LASER FOCUS`), or opening your mouth (`POWER SURGE`) boosts energy intensity.

## Battle Mode (2-Player Hero Fight!)

Click **`⚔ Battle Mode (B)`** in the top bar (or press **`B`**) to fight with virtual health bars, ultimates, and shields:

- **Player 1 (Left Half)** and **Player 2 (Right Half)** each select their own Marvel hero from the bottom bar dropdowns.
- **Defaults to `P2: Human`** with **split-frame dual-player tracking** (`tracker.split_mode`) — runs left/right half MediaPipe crops + lower thresholds so both players' hands & faces stay accurately locked in! Click **`P2: Human`** to switch to **`P2: AI Bot`** anytime for solo practice.
- **Real-Time Hero Costumes**: Toggle **`Costumes`** in FX Controls (ON by default) for head-roll-aligned masks, helmets, crowns, capes, armored chests, and glowing emblems on all 7 heroes in both Solo & Battle Mode!
- **Full-Portrait & Fullscreen Mode**: Click **`▯ Portrait (P)`** (or press **`P`**) for a vertical `9:16` portrait view, and **`⛶ Full (F)`** (or press **`F`**) to hide the sidebar and play fullscreen (`Esc` exits).
- **Combat Gestures**:
  - `POINT` / `FINGER_GUN` / `THWIP` → Energy Bolt (`12 DMG`)
  - `FIST` / `CLAW` → Heavy Power Blast (`16 DMG`)
  - `PINCH` Release / `SNAP` → Critical Strike (`22 DMG`)
  - `OPEN_PALM` → Energy Shield (blocks **70%** incoming damage)
  - `PEACE` / `OK` → Tactical Heal (`+6 HP`)
  - **ULT (100% Charge)** → Next attack or 2-hand combo fires a massive Hero Ultimate (`32 DMG`)!
- Press **`Space`** for an instant Rematch after K.O.

## Effects & Hotkeys

| Key | Effect |
| --- | --- |
| `1` | Doctor Strange — Eldritch Mandala Shield & Sling Ring (`Peace` sign) |
| `2` | Doctor Doom — Emerald Aura, Rune Rings, Lightning & Mask Contour |
| `3` | Iron Man — Arc Repulsor & J.A.R.V.I.S. Visor HUD |
| `4` | Thor — Mjolnir Fractal Lightning & Storm Grade |
| `5` | Scarlet Witch — Chaos Magic Hex & Bezier Tendrils |
| `6` | Spider-Man — Web Shooter & Spider-Sense |
| `7` | Infinity Snap — 6 Orbiting Stones & Cosmic Shockwave |
| `0` | Auto Gesture — Hands & expression switch heroes live |
| `B` | Toggle Battle Mode |
| `P` | Toggle Portrait `9:16` Mode |
| `F` | Toggle Fullscreen Game Mode (hides sidebar) |
| `C` | Cycle between detected webcams |
| `S` | Save PNG snapshot to `captures/` |
| `R` | Start / Stop MP4 recording to `captures/` |
| `M` | Toggle camera mirror |
| `H` | Toggle HUD telemetry overlay |
| `K` | Toggle hand landmark skeleton |
