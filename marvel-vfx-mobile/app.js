// Marvel VFX Arena — Real-Time Mobile AR Hand-Gesture, Costumes & Battle Game

const HEROES = [
  { id: "doctor_strange", name: "Doctor Strange", color: "#f59e0b", ult: "Mirror Dimension" },
  { id: "doctor_doom",    name: "Doctor Doom",    color: "#22c55e", ult: "Latverian Nova" },
  { id: "iron_man",       name: "Iron Man",       color: "#22d3ee", ult: "Unibeam Overdrive" },
  { id: "thor",           name: "Thor",           color: "#60a5fa", ult: "Bifrost Strike" },
  { id: "scarlet_witch",  name: "Scarlet Witch",  color: "#f43f5e", ult: "Chaos Hex Wave" },
  { id: "spider_man",     name: "Spider-Man",     color: "#e2e8f0", ult: "Web Barrage" },
  { id: "infinity",       name: "Infinity Snap",  color: "#eab308", ult: "Infinity Snap!" },
];
const HERO_MAP = Object.fromEntries(HEROES.map((h) => [h.id, h]));
const STONE_COLORS = ["#3b82f6", "#facc15", "#ef4444", "#a855f7", "#22c55e", "#f97316"];

// ---------- Sound FX (Synthesized Web Audio — zero external files) ----------
class SoundFX {
  constructor() {
    this.ctx = null;
    this.enabled = true;
  }
  unlock() {
    if (!this.ctx) {
      const AC = window.AudioContext || window.webkitAudioContext;
      if (AC) this.ctx = new AC();
    }
    if (this.ctx && this.ctx.state === "suspended") this.ctx.resume().catch(() => {});
  }
  _tone(freq0, freq1, dur, type = "sine", vol = 0.08) {
    if (!this.enabled || !this.ctx) return;
    const t = this.ctx.currentTime;
    const osc = this.ctx.createOscillator();
    const g = this.ctx.createGain();
    osc.type = type;
    osc.frequency.setValueAtTime(freq0, t);
    osc.frequency.exponentialRampToValueAtTime(Math.max(25, freq1), t + dur);
    g.gain.setValueAtTime(vol, t);
    g.gain.exponentialRampToValueAtTime(0.001, t + dur);
    osc.connect(g).connect(this.ctx.destination);
    osc.start(t);
    osc.stop(t + dur);
  }
  bolt()   { this._tone(780, 210, 0.14, "sawtooth", 0.06); }
  heavy()  { this._tone(240, 55, 0.24, "square", 0.07); }
  ult()    { this._tone(160, 620, 0.18, "sawtooth", 0.08); this._tone(520, 48, 0.45, "triangle", 0.09); }
  shield() { this._tone(420, 680, 0.12, "triangle", 0.05); }
  heal()   { this._tone(480, 960, 0.25, "sine", 0.07); }
  ko()     { this._tone(190, 42, 0.55, "sawtooth", 0.1); this._tone(523, 784, 0.35, "triangle", 0.07); }
}

// ---------- State ----------
const state = {
  mode: "battle",        // "solo" | "battle"
  soloHero: "doctor_strange",
  p1Hero: "iron_man",
  p2Hero: "doctor_doom",
  p2IsAI: true,
  costumes: true,
  audio: true,
  facing: "user",        // "user" (front) | "environment" (rear)
  useDemo: false,
  running: false,
  aiReady: false,
  time: 0,
  lastT: performance.now(),
  fpsFrames: 0,
  fpsT0: performance.now(),
  shake: 0,
  flashAlpha: 0,
  flashColor: "#ffffff",
  demoTick: 0,
  stream: null,
  handLandmarker: null,
  faceLandmarker: null,
  prevVideoTime: -1,
  particles: [],
  shockwaves: [],
  projectiles: [],
  popups: [],
  winner: null,
  round: 1,
  aiTimer: 1.0,
  aiShield: 0,
  p1: { id: 1, hp: 100, trail: 100, ult: 0, wins: 0, shield: false, cd: 0, heavyCd: 0, healCd: 0, hitFlash: 0, prevPinch: 0, anchor: { x: 160, y: 300 } },
  p2: { id: 2, hp: 100, trail: 100, ult: 0, wins: 0, shield: false, cd: 0, heavyCd: 0, healCd: 0, hitFlash: 0, prevPinch: 0, anchor: { x: 320, y: 300 } },
  lastHands: [],
  lastFaces: [],
  smoothHands: new Map(),
};

const sfx = new SoundFX();

// ---------- DOM ----------
const $ = (id) => document.getElementById(id);
const video = $("camera");
const canvas = $("stage");
const ctx = canvas.getContext("2d");
const loadingBadge = $("loadingBadge");
const fpsPill = $("fpsPill");
const menuOverlay = $("menuOverlay");
const menuStatus = $("menuStatus");
const soloStrip = $("soloStrip");
const battleDeck = $("battleDeck");
const btnMode = $("btnMode");
const btnCostumes = $("btnCostumes");
const btnFlip = $("btnFlip");
const btnAudio = $("btnAudio");
const btnP2Mode = $("btnP2Mode");
const selP1 = $("selP1");
const selP2 = $("selP2");
const menuP1 = $("menuP1");
const menuP2 = $("menuP2");

// ---------- UI Setup ----------
function populateSelect(sel, selectedId) {
  sel.innerHTML = "";
  for (const h of HEROES) {
    const opt = document.createElement("option");
    opt.value = h.id;
    opt.textContent = h.name;
    if (h.id === selectedId) opt.selected = true;
    sel.appendChild(opt);
  }
}

function buildSoloStrip() {
  soloStrip.innerHTML = "";
  const items = [...HEROES, { id: "auto", name: "Auto Gesture", color: "#a855f7" }];
  for (const h of items) {
    const btn = document.createElement("button");
    btn.className = "hero-pill" + (state.soloHero === h.id ? " selected" : "");
    btn.textContent = h.name;
    if (state.soloHero === h.id) {
      btn.style.borderColor = h.color;
      btn.style.boxShadow = `0 0 14px ${h.color}55`;
    }
    btn.onclick = () => {
      sfx.unlock();
      state.soloHero = h.id;
      buildSoloStrip();
    };
    soloStrip.appendChild(btn);
  }
}

function syncModeUI() {
  const isBattle = state.mode === "battle";
  soloStrip.classList.toggle("hidden", isBattle);
  battleDeck.classList.toggle("hidden", !isBattle);
  btnMode.textContent = isBattle ? "✨ Solo" : "⚔ Battle";
  btnMode.classList.toggle("battle-active", isBattle);
  $("pickSolo").classList.toggle("selected", !isBattle);
  $("pickBattle").classList.toggle("selected", isBattle);
  $("pickAI").classList.toggle("selected", state.p2IsAI);
  $("pickHuman").classList.toggle("selected", !state.p2IsAI);
  btnP2Mode.textContent = state.p2IsAI ? "AI" : "2P";
  selP1.value = state.p1Hero;
  selP2.value = state.p2Hero;
  menuP1.value = state.p1Hero;
  menuP2.value = state.p2Hero;
  btnCostumes.classList.toggle("active", state.costumes);
  btnAudio.classList.toggle("active", state.audio);
  btnAudio.textContent = state.audio ? "🔊" : "🔇";
  sfx.enabled = state.audio;
  buildSoloStrip();
}

function resetRound(resetScores = false) {
  for (const f of [state.p1, state.p2]) {
    f.hp = 100;
    f.trail = 100;
    f.ult = 0;
    f.shield = false;
    f.cd = 0;
    f.heavyCd = 0;
    f.healCd = 0;
    f.hitFlash = 0;
    if (resetScores) f.wins = 0;
  }
  state.projectiles = [];
  state.popups = [];
  state.winner = null;
  state.round = resetScores ? 1 : state.round + 1;
  state.aiTimer = 0.9;
  state.aiShield = 0;
}

// ---------- Canvas Resize (Portrait & Landscape Auto-Rotate) ----------
function resizeCanvas() {
  const dpr = Math.min(window.devicePixelRatio || 1, 2);
  const w = Math.max(240, window.innerWidth);
  const h = Math.max(240, window.innerHeight);
  canvas.width = Math.round(w * dpr);
  canvas.height = Math.round(h * dpr);
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  state.viewW = w;
  state.viewH = h;
  // Keep fighter anchors inside viewport cleanly after rotating
  state.p1.anchor = { x: Math.min(w * 0.45, Math.max(w * 0.12, state.p1.anchor.x || w * 0.25)), y: Math.min(h * 0.8, Math.max(h * 0.2, state.p1.anchor.y || h * 0.45)) };
  state.p2.anchor = { x: Math.min(w * 0.90, Math.max(w * 0.55, state.p2.anchor.x || w * 0.75)), y: Math.min(h * 0.8, Math.max(h * 0.2, state.p2.anchor.y || h * 0.45)) };
}
window.addEventListener("resize", resizeCanvas);
window.addEventListener("orientationchange", () => {
  resizeCanvas();
  setTimeout(resizeCanvas, 150);
  setTimeout(resizeCanvas, 350);
});
resizeCanvas();

// ---------- Camera & MediaPipe Init ----------
async function startCamera() {
  stopCamera();
  if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
    throw new Error("Camera API blocked — use HTTPS or Demo Mode.");
  }
  const constraints = {
    audio: false,
    video: {
      facingMode: { ideal: state.facing },
      width: { ideal: 720 },
      height: { ideal: 1280 },
    },
  };
  const stream = await navigator.mediaDevices.getUserMedia(constraints);
  state.stream = stream;
  video.srcObject = stream;
  await video.play();
}

function stopCamera() {
  if (state.stream) {
    for (const t of state.stream.getTracks()) t.stop();
    state.stream = null;
  }
}

async function initMediaPipe() {
  if (state.aiReady) return;
  loadingBadge.classList.remove("hidden");
  loadingBadge.textContent = "Loading Hand & Face AI...";
  try {
    const mp = await import("https://cdn.jsdelivr.net/npm/@mediapipe/tasks-vision@0.10.18/vision_bundle.mjs");
    const vision = await mp.FilesetResolver.forVisionTasks(
      "https://cdn.jsdelivr.net/npm/@mediapipe/tasks-vision@0.10.18/wasm"
    );
    const makeHand = (delegate) =>
      mp.HandLandmarker.createFromOptions(vision, {
        baseOptions: {
          modelAssetPath: "https://storage.googleapis.com/mediapipe-models/hand_landmarker/hand_landmarker/float16/1/hand_landmarker.task",
          delegate,
        },
        runningMode: "VIDEO",
        numHands: 4,
        minHandDetectionConfidence: 0.35,
        minHandPresenceConfidence: 0.35,
        minTrackingConfidence: 0.35,
      });
    const makeFace = (delegate) =>
      mp.FaceLandmarker.createFromOptions(vision, {
        baseOptions: {
          modelAssetPath: "https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker/float16/1/face_landmarker.task",
          delegate,
        },
        runningMode: "VIDEO",
        outputFaceBlendshapes: true,
        numFaces: 2,
        minFaceDetectionConfidence: 0.35,
        minFacePresenceConfidence: 0.35,
        minTrackingConfidence: 0.35,
      });
    try {
      state.handLandmarker = await makeHand("GPU");
      state.faceLandmarker = await makeFace("GPU");
    } catch {
      state.handLandmarker = await makeHand("CPU");
      state.faceLandmarker = await makeFace("CPU");
    }
    state.aiReady = true;
    loadingBadge.classList.add("hidden");
  } catch (err) {
    loadingBadge.textContent = "AI load failed — Touch & Demo active";
    setTimeout(() => loadingBadge.classList.add("hidden"), 2800);
  }
}

// ---------- Geometry & Gesture Classifier ----------
function dist(a, b) {
  return Math.hypot(a.x - b.x, a.y - b.y);
}

function clamp(v, lo, hi) {
  return Math.max(lo, Math.min(hi, v));
}

function videoToCanvasPt(nx, ny, vw, vh, cw, ch, mirror) {
  const scale = Math.max(cw / vw, ch / vh);
  const drawW = vw * scale;
  const drawH = vh * scale;
  const offX = (cw - drawW) * 0.5;
  const offY = (ch - drawH) * 0.5;
  const mx = mirror ? 1 - nx : nx;
  return { x: offX + mx * drawW, y: offY + ny * drawH };
}

function fingerExt(lm, wrist, mcp, pip, tip) {
  const r1 = (dist(lm[tip], wrist) / Math.max(8, dist(lm[pip], wrist)) - 0.86) / 0.44;
  const r2 = (dist(lm[tip], lm[mcp]) / Math.max(6, dist(lm[pip], lm[mcp])) - 0.85) / 1.15;
  return clamp(0.65 * r1 + 0.35 * r2, 0, 1);
}

function classifyHand(lm) {
  const w = lm[0];
  const palmSz = Math.max(16, dist(w, lm[9]));
  const iE = fingerExt(lm, w, 5, 6, 8);
  const mE = fingerExt(lm, w, 9, 10, 12);
  const rE = fingerExt(lm, w, 13, 14, 16);
  const pE = fingerExt(lm, w, 17, 18, 20);
  const tOut = dist(lm[4], lm[5]) / palmSz;
  const tSpread = dist(lm[4], lm[17]) / palmSz;
  const tUp = tSpread > 1.02 || tOut > 0.72;
  const iUp = iE > 0.58, mUp = mE > 0.58, rUp = rE > 0.56, pUp = pE > 0.56;
  const extCount = (iUp ? 1 : 0) + (mUp ? 1 : 0) + (rUp ? 1 : 0) + (pUp ? 1 : 0);
  const pinchNorm = dist(lm[4], lm[8]) / palmSz;
  const pinchStrength = clamp((0.85 - pinchNorm) / 0.62, 0, 1);
  const openness = clamp((iE + mE + rE + pE + (tUp ? 1 : 0)) / 5, 0, 1);

  if (pinchNorm < 0.36 && mUp && rUp && pUp) return { gesture: "OK", pinchStrength, openness };
  if (pinchNorm < 0.35 && extCount >= 1 && (mE > 0.45 || rE > 0.45 || pE > 0.45)) return { gesture: "PINCH", pinchStrength, openness };
  if (iE < 0.38 && mE < 0.38 && rE < 0.38 && pE < 0.38 && tUp && lm[4].y < lm[2].y - palmSz * 0.25) return { gesture: "THUMBS_UP", pinchStrength, openness };
  if (iUp && pUp && !mUp && !rUp) return { gesture: tUp ? "THWIP" : "ROCK", pinchStrength, openness };
  if (iUp && tUp && tOut > 0.72 && !mUp && !rUp && !pUp) return { gesture: "FINGER_GUN", pinchStrength, openness };
  if (iUp && mUp && !rUp && !pUp) return { gesture: "PEACE", pinchStrength, openness };
  if (iUp && !mUp && !rUp && !pUp) return { gesture: "POINT", pinchStrength, openness };
  const meanE = (iE + mE + rE + pE) * 0.25;
  if (meanE >= 0.32 && meanE <= 0.68 && [iE, mE, rE, pE].every((e) => e >= 0.24 && e <= 0.78)) return { gesture: "CLAW", pinchStrength, openness };
  if (extCount >= 4 || openness > 0.72) return { gesture: "OPEN_PALM", pinchStrength, openness };
  if (extCount === 0 || openness < 0.28) return { gesture: "FIST", pinchStrength, openness };
  return { gesture: extCount >= 3 ? "OPEN_PALM" : "FIST", pinchStrength, openness };
}

function detectFrame(cw, ch, mirror) {
  if (!state.aiReady || !video.videoWidth || video.currentTime === state.prevVideoTime) {
    return { hands: state.lastHands, faces: state.lastFaces };
  }
  const nowMs = performance.now();
  state.prevVideoTime = video.currentTime;
  const vw = video.videoWidth;
  const vh = video.videoHeight;

  const hands = [];
  if (state.handLandmarker) {
    const hRes = state.handLandmarker.detectForVideo(video, nowMs);
    for (let i = 0; i < (hRes.landmarks || []).length; i++) {
      const rawLm = hRes.landmarks[i].map((p) => videoToCanvasPt(p.x, p.y, vw, vh, cw, ch, mirror));
      const palm = {
        x: (rawLm[0].x + rawLm[5].x + rawLm[9].x + rawLm[13].x + rawLm[17].x) / 5,
        y: (rawLm[0].y + rawLm[5].y + rawLm[9].y + rawLm[13].y + rawLm[17].y) / 5,
      };
      const palmR = Math.max(22, dist(rawLm[0], rawLm[9]) * 0.95);
      const tips = [rawLm[4], rawLm[8], rawLm[12], rawLm[16], rawLm[20]];
      const pinchPt = { x: (tips[0].x + tips[1].x) * 0.5, y: (tips[0].y + tips[1].y) * 0.5 };
      const dx = rawLm[8].x - rawLm[5].x;
      const dy = rawLm[8].y - rawLm[5].y;
      const dn = Math.max(1e-4, Math.hypot(dx, dy));
      const cls = classifyHand(rawLm);
      const label = hRes.handednesses?.[i]?.[0]?.categoryName || `H${i}`;
      hands.push({
        label,
        lm: rawLm,
        palm,
        palmR,
        wrist: rawLm[0],
        tips,
        pinchPt,
        dir: { x: dx / dn, y: dy / dn },
        ...cls,
      });
    }
  }

  const faces = [];
  if (state.faceLandmarker) {
    const fRes = state.faceLandmarker.detectForVideo(video, nowMs);
    for (let i = 0; i < (fRes.faceLandmarks || []).length; i++) {
      const flm = fRes.faceLandmarks[i];
      const pt = (idx) => videoToCanvasPt(flm[idx].x, flm[idx].y, vw, vh, cw, ch, mirror);
      const lEye = { x: (pt(33).x + pt(133).x) * 0.5, y: (pt(33).y + pt(133).y) * 0.5 };
      const rEye = { x: (pt(362).x + pt(263).x) * 0.5, y: (pt(362).y + pt(263).y) * 0.5 };
      const nose = pt(1);
      const forehead = pt(10);
      const mouth = { x: (pt(13).x + pt(14).x) * 0.5, y: (pt(13).y + pt(14).y) * 0.5 };
      const lC = pt(234), rC = pt(454);
      const eyeDist = Math.max(18, dist(lEye, rEye));
      const jawW = Math.max(36, dist(lC, rC));
      const roll = Math.atan2(rEye.y - lEye.y, rEye.x - lEye.x);
      let jawOpen = 0, browDown = 0, smile = 0;
      const cats = fRes.faceBlendshapes?.[i]?.categories || [];
      for (const c of cats) {
        if (c.categoryName === "jawOpen") jawOpen = c.score;
        if (c.categoryName === "browDownLeft" || c.categoryName === "browDownRight") browDown += c.score * 0.5;
        if (c.categoryName === "mouthSmileLeft" || c.categoryName === "mouthSmileRight") smile += c.score * 0.5;
      }
      let emotion = "NEUTRAL";
      if (jawOpen > 0.42) emotion = "POWER SURGE";
      else if (browDown > 0.30) emotion = "INTENSE";
      else if (smile > 0.36) emotion = "HAPPY";
      faces.push({
        lEye, rEye, nose, forehead, mouth, eyeDist, jawW, roll, jawOpen,
        emotion,
        boost: clamp(Math.max(jawOpen * 1.3, browDown * 1.35, smile * 1.15), 0.15, 1),
      });
    }
  }
  faces.sort((a, b) => a.nose.x - b.nose.x);
  state.lastHands = hands;
  state.lastFaces = faces;
  return { hands, faces };
}

// ---------- Synthetic Demo Performer (No Camera Needed) ----------
function makeDemoFrame(cw, ch) {
  state.demoTick++;
  const t = state.demoTick * 0.04;
  // Gradient arena backdrop
  const g = ctx.createLinearGradient(0, 0, 0, ch);
  g.addColorStop(0, "#101728");
  g.addColorStop(1, "#060910");
  ctx.fillStyle = g;
  ctx.fillRect(0, 0, cw, ch);

  const mkDemoHand = (cx, cy, side, gesture, pinchS) => {
    const tips = [-2.4, -1.9, -1.55, -1.2, -0.8].map((a) => ({
      x: cx + Math.cos(a) * 44,
      y: cy + Math.sin(a) * 44,
    }));
    return {
      label: side,
      lm: [tips[0], tips[1]],
      palm: { x: cx, y: cy },
      palmR: 46,
      wrist: { x: cx, y: cy + 38 },
      tips,
      pinchPt: { x: (tips[0].x + tips[1].x) * 0.5, y: (tips[0].y + tips[1].y) * 0.5 },
      dir: { x: side === "Left" ? 0.92 : -0.92, y: -0.2 },
      gesture,
      pinchStrength: pinchS,
      openness: 0.9,
    };
  };

  if (state.mode === "battle") {
    const p1x = cw * 0.25, p2x = cw * 0.75, fy = ch * 0.34;
    const drawSil = (x) => {
      ctx.fillStyle = "#1e273a";
      ctx.beginPath(); ctx.ellipse(x, ch * 0.76, 78, 128, 0, Math.PI, 0); ctx.fill();
      ctx.fillStyle = "#9fb4cc";
      ctx.beginPath(); ctx.ellipse(x, fy, 40, 52, 0, 0, Math.PI * 2); ctx.fill();
    };
    drawSil(p1x);
    if (!state.p2IsAI) drawSil(p2x);
    const f1 = { lEye: { x: p1x - 15, y: fy - 4 }, rEye: { x: p1x + 15, y: fy - 4 }, nose: { x: p1x, y: fy + 8 }, forehead: { x: p1x, y: fy - 48 }, mouth: { x: p1x, y: fy + 24 }, eyeDist: 30, jawW: 80, roll: Math.sin(t) * 0.06, jawOpen: 0.1, emotion: "INTENSE", boost: 0.7 };
    const f2 = { lEye: { x: p2x - 15, y: fy - 4 }, rEye: { x: p2x + 15, y: fy - 4 }, nose: { x: p2x, y: fy + 8 }, forehead: { x: p2x, y: fy - 48 }, mouth: { x: p2x, y: fy + 24 }, eyeDist: 30, jawW: 80, roll: -Math.sin(t) * 0.06, jawOpen: 0.1, emotion: "INTENSE", boost: 0.7 };
    const g1 = Math.floor(state.demoTick / 55) % 2 === 0 ? "OPEN_PALM" : "PINCH";
    const hands = [mkDemoHand(p1x + Math.sin(t) * 28, ch * 0.50 + Math.cos(t) * 18, "Left", g1, g1 === "PINCH" ? 0.88 : 0.1)];
    if (!state.p2IsAI) hands.push(mkDemoHand(p2x - Math.sin(t) * 28, ch * 0.50 + Math.sin(t) * 18, "Right", "POINT", 0.1));
    return { hands, faces: state.p2IsAI ? [f1] : [f1, f2] };
  }

  const cx = cw * 0.5, fy = ch * 0.34;
  ctx.fillStyle = "#1e273a";
  ctx.beginPath(); ctx.ellipse(cx, ch * 0.78, 96, 150, 0, Math.PI, 0); ctx.fill();
  ctx.fillStyle = "#9fb4cc";
  ctx.beginPath(); ctx.ellipse(cx, fy, 48, 62, 0, 0, Math.PI * 2); ctx.fill();
  const phase = Math.floor(state.demoTick / 60) % 4;
  const gL = phase === 1 ? "PINCH" : phase === 2 ? "PEACE" : "OPEN_PALM";
  const gR = phase === 1 ? "OK" : phase === 3 ? "FINGER_GUN" : "OPEN_PALM";
  const f = { lEye: { x: cx - 18, y: fy - 4 }, rEye: { x: cx + 18, y: fy - 4 }, nose: { x: cx, y: fy + 10 }, forehead: { x: cx, y: fy - 56 }, mouth: { x: cx, y: fy + 26 }, eyeDist: 36, jawW: 96, roll: Math.sin(t * 0.8) * 0.08, jawOpen: 0.1, emotion: "INTENSE", boost: 0.75 };
  return {
    hands: [
      mkDemoHand(cx - 108 + Math.sin(t) * 22, ch * 0.52 + Math.cos(t) * 18, "Left", gL, gL === "PINCH" ? 0.86 : 0.1),
      mkDemoHand(cx + 108 - Math.sin(t) * 22, ch * 0.52 + Math.sin(t) * 18, "Right", gR, gR === "OK" ? 0.85 : 0.1),
    ],
    faces: [f],
  };
}

// ---------- Drawing Helpers ----------
function spawnParticle(x, y, vx, vy, color, size = 3, life = 0.4, gravity = 0) {
  if (state.particles.length > 260) state.particles.shift();
  state.particles.push({ x, y, vx, vy, color, size, life, maxLife: life, gravity });
}

function drawPoly(cx, cy, r, sides, rot, stroke, width = 2.5, fill = null) {
  ctx.beginPath();
  for (let i = 0; i < sides; i++) {
    const a = rot + (i * Math.PI * 2) / sides;
    const x = cx + Math.cos(a) * r;
    const y = cy + Math.sin(a) * r;
    i === 0 ? ctx.moveTo(x, y) : ctx.lineTo(x, y);
  }
  ctx.closePath();
  if (fill) { ctx.fillStyle = fill; ctx.fill(); }
  if (stroke) { ctx.strokeStyle = stroke; ctx.lineWidth = width; ctx.stroke(); }
}

function drawLightning(p1, p2, color, segs = 8, jitter = 18, width = 2.5) {
  const dx = p2.x - p1.x, dy = p2.y - p1.y;
  const len = Math.hypot(dx, dy);
  if (len < 6) return;
  const nx = -dy / len, ny = dx / len;
  ctx.save();
  ctx.beginPath();
  ctx.moveTo(p1.x, p1.y);
  for (let i = 1; i < segs; i++) {
    const t = i / segs;
    const off = (Math.random() * 2 - 1) * jitter * Math.sin(t * Math.PI);
    ctx.lineTo(p1.x + dx * t + nx * off, p1.y + dy * t + ny * off);
  }
  ctx.lineTo(p2.x, p2.y);
  ctx.strokeStyle = color;
  ctx.lineWidth = width + 3;
  ctx.shadowColor = color;
  ctx.shadowBlur = 14;
  ctx.stroke();
  ctx.strokeStyle = "#fff";
  ctx.lineWidth = Math.max(1, width - 1);
  ctx.stroke();
  ctx.restore();
}

function drawEyeFlares(face, color, boost) {
  const r = face.eyeDist * 0.14 * (0.9 + boost * 0.35);
  const ca = Math.cos(face.roll), sa = Math.sin(face.roll);
  const streak = r * (3.6 + boost * 2.4);
  ctx.save();
  ctx.globalCompositeOperation = "lighter";
  ctx.shadowColor = color;
  ctx.shadowBlur = 18;
  for (const e of [face.lEye, face.rEye]) {
    ctx.fillStyle = color;
    ctx.beginPath(); ctx.arc(e.x, e.y, r + 3, 0, Math.PI * 2); ctx.fill();
    ctx.strokeStyle = color;
    ctx.lineWidth = r * 0.55;
    ctx.beginPath(); ctx.moveTo(e.x - ca * streak, e.y - sa * streak); ctx.lineTo(e.x + ca * streak, e.y + sa * streak); ctx.stroke();
    ctx.fillStyle = "#fff";
    ctx.beginPath(); ctx.arc(e.x, e.y, r * 0.55, 0, Math.PI * 2); ctx.fill();
  }
  ctx.restore();
}

// ---------- Hero Costumes (All 7 Marvel Heroes) ----------
function drawCostume(face, heroId) {
  const ex = (face.lEye.x + face.rEye.x) * 0.5;
  const ey = (face.lEye.y + face.rEye.y) * 0.5;
  const jw = face.jawW;
  const ed = face.eyeDist;
  const shY = jw * 1.15;
  const chY = jw * 1.65;

  ctx.save();
  ctx.translate(ex, ey);
  ctx.rotate(face.roll);

  const shape = (pts, fill, stroke = null, lw = 2, alpha = 0.88) => {
    ctx.save();
    ctx.globalAlpha = alpha;
    ctx.beginPath();
    pts.forEach(([x, y], i) => (i === 0 ? ctx.moveTo(x, y) : ctx.lineTo(x, y)));
    ctx.closePath();
    ctx.fillStyle = fill;
    ctx.fill();
    if (stroke) { ctx.strokeStyle = stroke; ctx.lineWidth = lw; ctx.stroke(); }
    ctx.restore();
  };

  if (heroId === "doctor_strange") {
    shape([[-jw * 0.65, shY - jw * 0.2], [jw * 0.65, shY - jw * 0.2], [jw * 0.95, chY + jw * 0.9], [-jw * 0.95, chY + jw * 0.9]], "#1e3a8a", "#172554", 2, 0.78);
    shape([[-jw * 0.52, jw * 0.4], [-jw * 0.94, jw * 0.1], [-jw * 1.45, shY + jw * 0.65], [-jw * 0.56, shY + jw * 0.9]], "#b91c1c", "#f59e0b", 2.5, 0.9);
    shape([[jw * 0.52, jw * 0.4], [jw * 0.94, jw * 0.1], [jw * 1.45, shY + jw * 0.65], [jw * 0.56, shY + jw * 0.9]], "#b91c1c", "#f59e0b", 2.5, 0.9);
    ctx.fillStyle = "#f59e0b"; ctx.beginPath(); ctx.arc(0, chY - jw * 0.15, jw * 0.16, 0, Math.PI * 2); ctx.fill();
    ctx.fillStyle = "#22c55e"; ctx.shadowColor = "#22c55e"; ctx.shadowBlur = 12; ctx.beginPath(); ctx.arc(0, chY - jw * 0.15, jw * 0.08, 0, Math.PI * 2); ctx.fill();
  } else if (heroId === "doctor_doom") {
    shape([[-jw * 0.56, -jw * 0.55], [-jw * 0.9, -jw * 0.35], [-jw * 1.48, chY + jw * 0.8], [-jw * 0.54, chY + jw * 0.8]], "#14532d", "#052e16", 2, 0.9);
    shape([[jw * 0.56, -jw * 0.55], [jw * 0.9, -jw * 0.35], [jw * 1.48, chY + jw * 0.8], [jw * 0.54, chY + jw * 0.8]], "#14532d", "#052e16", 2, 0.9);
    shape([[-jw * 0.88, -jw * 0.4], [0, -jw * 1.18], [jw * 0.88, -jw * 0.4], [jw * 0.56, -jw * 0.68], [0, -jw * 0.82], [-jw * 0.56, -jw * 0.68]], "#166534", "#052e16", 2, 0.92);
    shape([[-jw * 0.52, -ed * 0.68], [0, -ed * 0.86], [jw * 0.52, -ed * 0.68], [jw * 0.52, -ed * 0.24], [0, -ed * 0.08], [-jw * 0.52, -ed * 0.24]], "#94a3b8", "#e2e8f0", 2, 0.86);
    shape([[-jw * 0.52, ed * 0.18], [jw * 0.52, ed * 0.18], [jw * 0.45, ed * 1.28], [0, ed * 1.48], [-jw * 0.45, ed * 1.28]], "#94a3b8", "#e2e8f0", 2, 0.88);
    ctx.strokeStyle = "#1e293b"; ctx.lineWidth = 2;
    for (const gx of [-0.22, -0.11, 0, 0.11, 0.22]) { ctx.beginPath(); ctx.moveTo(gx * jw, ed * 0.72); ctx.lineTo(gx * jw, ed * 1.18); ctx.stroke(); }
  } else if (heroId === "iron_man") {
    shape([[-jw * 1.28, shY + jw * 0.1], [-jw * 0.5, shY - jw * 0.2], [jw * 0.5, shY - jw * 0.2], [jw * 1.28, shY + jw * 0.1], [jw * 1.12, chY + jw * 0.9], [-jw * 1.12, chY + jw * 0.9]], "#b91c1c", "#facc15", 2.5, 0.88);
    shape([[-jw * 0.6, -jw * 0.52], [-jw * 0.35, -jw * 0.96], [jw * 0.35, -jw * 0.96], [jw * 0.6, -jw * 0.52], [jw * 0.56, ed * 1.15], [-jw * 0.56, ed * 1.15]], "#b91c1c", "#facc15", 2, 0.84);
    shape([[-jw * 0.43, -jw * 0.72], [jw * 0.43, -jw * 0.72], [jw * 0.49, -ed * 0.18], [jw * 0.41, ed * 1.1], [0, ed * 1.38], [-jw * 0.41, ed * 1.1], [-jw * 0.49, -ed * 0.18]], "#eab308", "#fef08a", 2, 0.86);
    ctx.fillStyle = "#e0f2fe"; ctx.shadowColor = "#22d3ee"; ctx.shadowBlur = 18;
    ctx.beginPath(); ctx.arc(0, chY - jw * 0.08, jw * 0.22, 0, Math.PI * 2); ctx.fill();
  } else if (heroId === "thor") {
    shape([[-jw * 1.45, shY + jw * 0.85], [-jw * 0.7, shY - jw * 0.2], [jw * 0.7, shY - jw * 0.2], [jw * 1.45, shY + jw * 0.85], [jw * 1.2, chY + jw * 0.9], [-jw * 1.2, chY + jw * 0.9]], "#991b1b", "#450a0a", 2, 0.82);
    shape([[-jw * 0.82, shY - jw * 0.15], [jw * 0.82, shY - jw * 0.15], [jw * 0.72, chY + jw * 0.88], [-jw * 0.72, chY + jw * 0.88]], "#334155", "#cbd5e1", 2, 0.88);
    shape([[-jw * 0.58, -jw * 0.45], [0, -jw * 0.65], [jw * 0.58, -jw * 0.45], [jw * 0.54, -jw * 0.24], [0, -jw * 0.34], [-jw * 0.54, -jw * 0.24]], "#cbd5e1", "#f8fafc", 1.5, 0.9);
    shape([[-jw * 0.56, -jw * 0.38], [-jw * 1.05, -jw * 0.92], [-jw * 0.8, -jw * 0.22]], "#e2e8f0", null, 1, 0.92);
    shape([[jw * 0.56, -jw * 0.38], [jw * 1.05, -jw * 0.92], [jw * 0.8, -jw * 0.22]], "#e2e8f0", null, 1, 0.92);
    for (const rx of [-0.34, 0.34]) for (const ry of [-0.22, 0.22, 0.62]) {
      ctx.fillStyle = "#e2e8f0"; ctx.beginPath(); ctx.arc(rx * jw, chY + (ry - 0.16) * jw, jw * 0.11, 0, Math.PI * 2); ctx.fill();
      ctx.fillStyle = "#60a5fa"; ctx.shadowColor = "#60a5fa"; ctx.shadowBlur = 10; ctx.beginPath(); ctx.arc(rx * jw, chY + (ry - 0.16) * jw, jw * 0.06, 0, Math.PI * 2); ctx.fill();
    }
  } else if (heroId === "scarlet_witch") {
    shape([[-jw * 1.25, shY + jw * 0.12], [-jw * 0.48, shY - jw * 0.25], [jw * 0.48, shY - jw * 0.25], [jw * 1.25, shY + jw * 0.12], [jw * 1.02, chY + jw * 0.9], [-jw * 1.02, chY + jw * 0.9]], "#4c0519", "#f43f5e", 2, 0.85);
    shape([[-jw * 0.58, -jw * 0.28], [-jw * 0.34, -jw * 0.95], [-jw * 0.16, -jw * 0.5], [0, -jw * 0.66], [jw * 0.16, -jw * 0.5], [jw * 0.34, -jw * 0.95], [jw * 0.58, -jw * 0.28], [0, -jw * 0.2]], "#be123c", "#fb7185", 2.5, 0.92);
    ctx.shadowColor = "#f43f5e"; ctx.shadowBlur = 14; drawPoly(0, chY - jw * 0.08, jw * 0.22, 6, state.time * 0.8, "#f43f5e", 3);
  } else if (heroId === "spider_man") {
    shape([[-jw * 1.22, shY + jw * 0.1], [jw * 1.22, shY + jw * 0.1], [jw * 1.02, chY + jw * 0.9], [-jw * 1.02, chY + jw * 0.9]], "#1e3a8a", null, 1, 0.85);
    shape([[-jw * 0.62, shY - jw * 0.18], [jw * 0.62, shY - jw * 0.18], [jw * 0.42, chY + jw * 0.9], [-jw * 0.42, chY + jw * 0.9]], "#dc2626", null, 1, 0.88);
    shape([[-jw * 0.52, -jw * 0.62], [0, -jw * 0.88], [jw * 0.52, -jw * 0.62], [jw * 0.56, ed * 0.4], [jw * 0.44, ed * 1.28], [0, ed * 1.52], [-jw * 0.44, ed * 1.28], [-jw * 0.56, ed * 0.4]], "#dc2626", "#111827", 2, 0.88);
    for (const side of [-1, 1]) {
      shape([[side * ed * 0.24, -ed * 0.05], [side * ed * 0.78, -ed * 0.36], [side * ed * 0.72, ed * 0.28], [side * ed * 0.26, ed * 0.24]], "#ffffff", "#0f172a", 4, 0.98);
    }
    ctx.fillStyle = "#0f172a"; ctx.beginPath(); ctx.ellipse(0, chY - jw * 0.06, jw * 0.08, jw * 0.14, 0, 0, Math.PI * 2); ctx.fill();
  } else if (heroId === "infinity") {
    shape([[-jw * 1.4, shY + jw * 0.05], [-jw * 0.54, shY - jw * 0.22], [jw * 0.54, shY - jw * 0.22], [jw * 1.4, shY + jw * 0.05], [jw * 1.18, chY + jw * 0.92], [-jw * 1.18, chY + jw * 0.92]], "#1e293b", "#eab308", 3, 0.86);
    shape([[-jw * 0.58, -jw * 0.35], [-jw * 0.42, -jw * 0.92], [0, -jw * 0.76], [jw * 0.42, -jw * 0.92], [jw * 0.58, -jw * 0.35], [0, -jw * 0.08]], "#eab308", "#a16207", 2, 0.9);
    STONE_COLORS.forEach((sc, i) => {
      const ox = (i - 2.5) * jw * 0.22;
      const oy = chY - jw * 0.12 + Math.abs(i - 2.5) * jw * 0.05;
      ctx.fillStyle = sc; ctx.shadowColor = sc; ctx.shadowBlur = 12;
      ctx.beginPath(); ctx.arc(ox, oy, jw * 0.08, 0, Math.PI * 2); ctx.fill();
    });
  }
  ctx.restore();
}

// ---------- Hero VFX Renderer ----------
function drawHeroFX(heroId, hands, face) {
  const hero = HERO_MAP[heroId] || HERO_MAP.doctor_strange;
  const col = hero.color;
  const t = state.time;

  if (state.costumes && face) drawCostume(face, heroId);

  ctx.save();
  ctx.globalCompositeOperation = "lighter";
  ctx.shadowColor = col;
  ctx.shadowBlur = 18;

  for (const h of hands) {
    const cx = h.palm.x, cy = h.palm.y;
    const r = Math.max(36, h.palmR * 1.18);

    if (heroId === "doctor_strange") {
      if (h.gesture === "PINCH") {
        const pr = Math.max(22, 68 - 32 * h.pinchStrength);
        ctx.strokeStyle = col; ctx.lineWidth = 3; ctx.beginPath(); ctx.arc(h.pinchPt.x, h.pinchPt.y, pr, 0, Math.PI * 2); ctx.stroke();
        drawPoly(h.pinchPt.x, h.pinchPt.y, pr * 0.85, 4, t * 4, "#fef08a", 2);
        drawPoly(h.pinchPt.x, h.pinchPt.y, pr * 0.85, 4, t * 4 + Math.PI / 4, col, 2);
      } else if (h.gesture === "OK") {
        ctx.strokeStyle = "#22c55e"; ctx.lineWidth = 3; ctx.beginPath(); ctx.arc(h.pinchPt.x, h.pinchPt.y, r * 0.85, 0, Math.PI * 2); ctx.stroke();
        drawPoly(h.pinchPt.x, h.pinchPt.y, r * 0.72, 6, -t * 3, "#4ade80", 2);
      } else if (h.gesture === "PEACE") {
        for (let i = 0; i < 3; i++) { ctx.strokeStyle = col; ctx.lineWidth = 3; ctx.beginPath(); ctx.arc(cx, cy, r * (0.9 + i * 0.08), 0, Math.PI * 2); ctx.stroke(); }
        for (let k = 0; k < 4; k++) { const a = Math.random() * Math.PI * 2; spawnParticle(cx + Math.cos(a) * r, cy + Math.sin(a) * r, -Math.sin(a) * 120, Math.cos(a) * 120 + 40, col, 2.5, 0.32, 260); }
      } else {
        ctx.strokeStyle = col; ctx.lineWidth = 3.5; ctx.beginPath(); ctx.arc(cx, cy, r, 0, Math.PI * 2); ctx.stroke();
        drawPoly(cx, cy, r * 0.88, 4, t * 2.2, col, 2.5);
        drawPoly(cx, cy, r * 0.88, 4, t * 2.2 + Math.PI / 4, "#fde68a", 2.5);
        drawPoly(cx, cy, r * 0.60, 3, -t * 3.1, "#fef08a", 2);
        drawPoly(cx, cy, r * 0.60, 3, -t * 3.1 + Math.PI, col, 2);
      }
    } else if (heroId === "doctor_doom") {
      ctx.strokeStyle = col; ctx.lineWidth = 3; ctx.beginPath(); ctx.arc(cx, cy, r, 0, Math.PI * 2); ctx.stroke();
      drawPoly(cx, cy, r * 0.84, 6, -t * 2.8, "#4ade80", 2.5);
      ctx.fillStyle = "#4ade80"; ctx.beginPath(); ctx.arc(cx, cy, r * 0.28, 0, Math.PI * 2); ctx.fill();
      for (const tip of h.tips) drawLightning(h.palm, tip, "#4ade80", 5, 10, 1.8);
    } else if (heroId === "iron_man") {
      ctx.fillStyle = "#22d3ee"; ctx.beginPath(); ctx.arc(cx, cy, r * 0.44, 0, Math.PI * 2); ctx.fill();
      ctx.fillStyle = "#fff"; ctx.beginPath(); ctx.arc(cx, cy, r * 0.22, 0, Math.PI * 2); ctx.fill();
      for (let k = 0; k < 6; k++) {
        const a0 = t * 3 + (k * Math.PI) / 3;
        ctx.strokeStyle = "#22d3ee"; ctx.lineWidth = 4;
        ctx.beginPath(); ctx.arc(cx, cy, r * 0.92, a0, a0 + 0.55); ctx.stroke();
      }
    } else if (heroId === "thor") {
      ctx.fillStyle = "#60a5fa"; ctx.beginPath(); ctx.arc(cx, cy, r * 0.3, 0, Math.PI * 2); ctx.fill();
      for (const tip of h.tips) drawLightning(h.palm, tip, "#60a5fa", 5, 12, 2.2);
      drawLightning(h.palm, { x: cx + (Math.random() - 0.5) * 140, y: Math.max(20, cy - 160) }, "#93c5fd", 8, 22, 2.4);
    } else if (heroId === "scarlet_witch") {
      ctx.fillStyle = "#f43f5e"; ctx.beginPath(); ctx.arc(cx, cy, r * 0.32, 0, Math.PI * 2); ctx.fill();
      drawPoly(cx, cy, r * 0.95, 6, t * 2.2, "#fb7185", 2.5);
      for (const tip of h.tips) {
        ctx.strokeStyle = "#f43f5e"; ctx.lineWidth = 2.5;
        ctx.beginPath(); ctx.moveTo(cx, cy); ctx.quadraticCurveTo((cx + tip.x) * 0.5 + Math.sin(t * 7) * 20, (cy + tip.y) * 0.5, tip.x, tip.y); ctx.stroke();
        ctx.fillStyle = "#fda4af"; ctx.beginPath(); ctx.arc(tip.x, tip.y, 5, 0, Math.PI * 2); ctx.fill();
      }
    } else if (heroId === "spider_man") {
      const end = { x: cx + h.dir.x * 380, y: cy + h.dir.y * 380 };
      ctx.strokeStyle = "#f8fafc"; ctx.lineWidth = 3;
      ctx.beginPath(); ctx.moveTo(h.wrist.x, h.wrist.y); ctx.lineTo(end.x, end.y); ctx.stroke();
      ctx.beginPath(); ctx.arc(end.x, end.y, 14, 0, Math.PI * 2); ctx.stroke();
    } else if (heroId === "infinity") {
      STONE_COLORS.forEach((sc, idx) => {
        const ang = t * 2.2 + (idx * Math.PI * 2) / 6;
        const sx = cx + Math.cos(ang) * r;
        const sy = cy + Math.sin(ang) * r * 0.58;
        ctx.strokeStyle = sc; ctx.lineWidth = 2;
        ctx.beginPath(); ctx.moveTo(cx, cy); ctx.lineTo(sx, sy); ctx.stroke();
        ctx.fillStyle = sc; ctx.beginPath(); ctx.arc(sx, sy, 10, 0, Math.PI * 2); ctx.fill();
        ctx.fillStyle = "#fff"; ctx.beginPath(); ctx.arc(sx, sy, 4, 0, Math.PI * 2); ctx.fill();
      });
    }
  }

  if (hands.length >= 2) {
    drawLightning(hands[0].palm, hands[1].palm, col, 10, 16, 2.5);
  }
  ctx.restore();

  if (face) drawEyeFlares(face, col, face.boost || 0.65);
}

// ---------- Battle Combat Engine ----------
function addPopup(text, x, y, color) {
  for (const p of state.popups) {
    if (Math.abs(p.x - x) < 95 && Math.abs(p.y - y) < 26) y = p.y - 28;
  }
  state.popups.push({ text, x, y: Math.max(92, y), color, life: 0.95 });
}

function fireProjectile(attacker, origin, target, kind = "bolt") {
  if (state.winner) return;
  const hero = HERO_MAP[attacker.id === 1 ? state.p1Hero : state.p2Hero] || HERO_MAP.doctor_strange;
  const dx = target.x - origin.x, dy = target.y - origin.y;
  const d = Math.max(1, Math.hypot(dx, dy));
  let spd = 480, dmg = 12, rad = 13, gain = 14;
  if (kind === "ult") {
    spd = 520; dmg = 32; rad = 28; gain = 0; attacker.ult = 0;
    addPopup(hero.ult.toUpperCase(), origin.x, origin.y - 38, hero.color);
    sfx.ult();
  } else if (kind === "snap") {
    spd = 560; dmg = 22; rad = 19; gain = 22; sfx.heavy();
  } else if (kind === "heavy") {
    spd = 430; dmg = 16; rad = 17; gain = 18; sfx.heavy();
  } else {
    sfx.bolt();
  }
  attacker.ult = Math.min(100, attacker.ult + gain);
  state.projectiles.push({
    owner: attacker.id, x: origin.x, y: origin.y,
    vx: (dx / d) * spd, vy: (dy / d) * spd,
    dmg, rad, color: hero.color, kind, life: 2.4,
  });
}

function applyDamage(def, dmg, x, y, kind) {
  if (state.winner) return;
  if (def.shield && kind !== "ult") {
    const red = Math.max(2, Math.round(dmg * 0.3));
    def.hp = Math.max(0, def.hp - red);
    def.ult = Math.min(100, def.ult + 6);
    addPopup(`BLOCK -${red}`, x, y - 20, "#38bdf8");
    sfx.shield();
  } else {
    def.hp = Math.max(0, def.hp - dmg);
    def.hitFlash = 1;
    def.ult = Math.min(100, def.ult + 8);
    state.shake = Math.max(state.shake, kind === "ult" ? 12 : 6);
    addPopup(kind === "ult" || kind === "snap" ? `-${dmg} CRIT!` : `-${dmg}`, x, y - 24, "#fb7185");
  }
  if (def.hp <= 0) {
    state.winner = def.id === 1 ? 2 : 1;
    (state.winner === 1 ? state.p1 : state.p2).wins++;
    state.flashAlpha = 0.45;
    state.flashColor = "#fde047";
    sfx.ko();
  }
}

function updateBattle(cw, ch, dt, hands, faces) {
  const midX = cw * 0.5;
  const p1Hands = hands.filter((h) => h.palm.x < midX);
  const p2Hands = hands.filter((h) => h.palm.x >= midX);
  const p1Face = faces.find((f) => f.nose.x < midX) || null;
  const p2Face = faces.find((f) => f.nose.x >= midX) || null;

  if (p1Face) state.p1.anchor = { x: p1Face.nose.x, y: p1Face.nose.y + 38 };
  if (!state.p2IsAI && p2Face) state.p2.anchor = { x: p2Face.nose.x, y: p2Face.nose.y + 38 };

  const processControls = (f, opp, fHands) => {
    f.cd = Math.max(0, f.cd - dt);
    f.heavyCd = Math.max(0, f.heavyCd - dt);
    f.healCd = Math.max(0, f.healCd - dt);
    f.shield = f.touchShield > 0;
    f.touchShield = Math.max(0, (f.touchShield || 0) - dt);
    for (const h of fHands) {
      if (h.gesture === "OPEN_PALM") f.shield = true;
      if (f.prevPinch > 0.68 && h.pinchStrength < 0.36 && f.heavyCd <= 0) {
        fireProjectile(f, h.pinchPt, opp.anchor, f.ult >= 100 ? "ult" : "snap");
        f.heavyCd = 0.85;
      }
      f.prevPinch = Math.max(f.prevPinch * 0.88, h.pinchStrength);
      if (["POINT", "FINGER_GUN", "THWIP", "ROCK"].includes(h.gesture) && f.cd <= 0) {
        fireProjectile(f, h.tips[1], opp.anchor, f.ult >= 100 ? "ult" : "bolt");
        f.cd = 0.55;
      }
      if (["FIST", "CLAW"].includes(h.gesture) && f.heavyCd <= 0) {
        fireProjectile(f, h.palm, opp.anchor, f.ult >= 100 ? "ult" : "heavy");
        f.heavyCd = 0.9;
      }
      if (["PEACE", "OK"].includes(h.gesture) && f.healCd <= 0 && f.hp < 100) {
        f.hp = Math.min(100, f.hp + 6);
        f.healCd = 3.2;
        addPopup("+6 HP", f.anchor.x, f.anchor.y - 40, "#4ade80");
        sfx.heal();
      }
    }
  };

  processControls(state.p1, state.p2, p1Hands);

  let renderP2Hands = p2Hands;
  let renderP2Face = p2Face;
  if (state.p2IsAI) {
    const ax = cw * 0.76 + Math.sin(state.time * 1.1) * (cw * 0.05);
    const ay = ch * 0.44 + Math.cos(state.time * 1.3) * (ch * 0.08);
    state.p2.anchor = { x: ax, y: ay + 30 };
    state.aiShield = Math.max(0, state.aiShield - dt);
    if (state.projectiles.some((pr) => pr.owner === 1 && pr.x > midX) && Math.random() < 0.04) state.aiShield = 0.55;
    state.p2.shield = state.aiShield > 0;
    state.aiTimer -= dt;
    if (!state.winner && state.aiTimer <= 0) {
      const k = state.p2.ult >= 100 ? "ult" : Math.random() < 0.35 ? "heavy" : "bolt";
      fireProjectile(state.p2, { x: ax - 24, y: ay }, state.p1.anchor, k);
      state.aiTimer = 1.25 + Math.random() * 0.8;
    }
    const aiTip = { x: ax - 30, y: ay - 30 };
    renderP2Face = { lEye: { x: ax - 14, y: ay - 46 }, rEye: { x: ax + 14, y: ay - 46 }, nose: { x: ax, y: ay - 32 }, forehead: { x: ax, y: ay - 80 }, eyeDist: 28, jawW: 72, roll: 0, boost: 0.65 };
    renderP2Hands = [{ palm: { x: ax - 24, y: ay + 12 }, palmR: 40, wrist: { x: ax - 24, y: ay + 44 }, tips: [aiTip, aiTip, aiTip, aiTip, aiTip], pinchPt: aiTip, dir: { x: -1, y: 0 }, gesture: state.p2.shield ? "OPEN_PALM" : "POINT", pinchStrength: 0.1 }];
  } else {
    processControls(state.p2, state.p1, p2Hands);
  }

  // Center divider
  ctx.save();
  ctx.strokeStyle = "rgba(148, 163, 184, 0.55)";
  ctx.lineWidth = 2;
  ctx.beginPath(); ctx.moveTo(midX, 92); ctx.lineTo(midX, ch - 110); ctx.stroke();
  ctx.restore();

  // Render BOTH heroes simultaneously
  drawHeroFX(state.p1Hero, p1Hands, p1Face);
  drawHeroFX(state.p2Hero, renderP2Hands, renderP2Face);

  // Shields
  for (const f of [state.p1, state.p2]) {
    if (f.shield) {
      const col = HERO_MAP[f.id === 1 ? state.p1Hero : state.p2Hero].color;
      ctx.save();
      ctx.strokeStyle = col; ctx.lineWidth = 6; ctx.shadowColor = col; ctx.shadowBlur = 18;
      const sx = f.anchor.x + (f.id === 1 ? 42 : -42);
      ctx.beginPath();
      ctx.ellipse(sx, f.anchor.y, 28, 62, 0, f.id === 1 ? -1.25 : 1.9, f.id === 1 ? 1.25 : 4.4);
      ctx.stroke();
      ctx.restore();
    }
  }

  // Projectiles
  const alive = [];
  for (const pr of state.projectiles) {
    pr.life -= dt;
    pr.x += pr.vx * dt;
    pr.y += pr.vy * dt;
    if (pr.life <= 0 || pr.x < -40 || pr.x > cw + 40) continue;
    ctx.save();
    ctx.globalCompositeOperation = "lighter";
    ctx.fillStyle = pr.color; ctx.shadowColor = pr.color; ctx.shadowBlur = 20;
    ctx.beginPath(); ctx.arc(pr.x, pr.y, pr.rad, 0, Math.PI * 2); ctx.fill();
    ctx.fillStyle = "#fff"; ctx.beginPath(); ctx.arc(pr.x, pr.y, pr.rad * 0.45, 0, Math.PI * 2); ctx.fill();
    ctx.restore();

    const def = pr.owner === 1 ? state.p2 : state.p1;
    if (Math.hypot(pr.x - def.anchor.x, pr.y - def.anchor.y) < 48 + pr.rad) {
      applyDamage(def, pr.dmg, pr.x, pr.y, pr.kind);
      state.shockwaves.push({ x: pr.x, y: pr.y, r: 10, maxR: pr.kind === "ult" ? 160 : 75, color: pr.color, life: 0.35, maxLife: 0.35 });
      continue;
    }
    alive.push(pr);
  }
  state.projectiles = alive;

  // HP HUD Bars
  const barW = Math.min(cw * 0.40, 260);
  const topY = 58;
  for (const [f, isLeft] of [[state.p1, true], [state.p2, false]]) {
    const hero = HERO_MAP[f.id === 1 ? state.p1Hero : state.p2Hero];
    f.trail = f.trail > f.hp ? Math.max(f.hp, f.trail - dt * 40) : f.hp;
    const x0 = isLeft ? 10 : cw - 10 - barW;
    ctx.fillStyle = "rgba(10,14,24,0.82)";
    ctx.fillRect(x0 - 2, topY - 2, barW + 4, 24);
    ctx.fillStyle = "#f1f5f9";
    const tw = barW * (f.trail / 100);
    ctx.fillRect(isLeft ? x0 : x0 + barW - tw, topY, tw, 13);
    ctx.fillStyle = hero.color;
    const hw = barW * (f.hp / 100);
    ctx.fillRect(isLeft ? x0 : x0 + barW - hw, topY, hw, 13);
    ctx.fillStyle = f.ult >= 100 ? "#22d3ee" : "#94a3b8";
    const uw = barW * (f.ult / 100);
    ctx.fillRect(isLeft ? x0 : x0 + barW - uw, topY + 15, uw, 5);
    ctx.font = "bold 11px sans-serif";
    ctx.fillStyle = "#fff";
    ctx.textAlign = isLeft ? "left" : "right";
    const tag = `P${f.id}${f.id === 2 && state.p2IsAI ? " AI" : ""} ${hero.name} ${Math.ceil(f.hp)}`;
    ctx.fillText(tag, isLeft ? x0 + 2 : x0 + barW - 2, topY - 6);
    // Live tracking pill
    ctx.font = "bold 10px monospace";
    const locked = f.id === 1 ? (p1Hands.length > 0 || p1Face) : (state.p2IsAI || p2Hands.length > 0 || p2Face);
    ctx.fillStyle = locked ? "#4ade80" : "#fbbf24";
    const tLabel = f.id === 2 && state.p2IsAI ? "AI RIVAL" : `${f.id === 1 ? p1Hands.length : p2Hands.length}H${(f.id === 1 ? p1Face : p2Face) ? "+F" : ""}`;
    ctx.fillText(tLabel, isLeft ? x0 + 2 : x0 + barW - 2, topY + 33);
  }
  ctx.textAlign = "center";
  ctx.fillStyle = "#0b1220"; ctx.beginPath(); ctx.arc(midX, topY + 8, 16, 0, Math.PI * 2); ctx.fill();
  ctx.strokeStyle = "#f59e0b"; ctx.lineWidth = 2; ctx.stroke();
  ctx.fillStyle = "#fff"; ctx.font = "bold 11px sans-serif"; ctx.fillText("VS", midX, topY + 12);

  if (!state.p2IsAI && p2Hands.length === 0 && !p2Face) {
    ctx.fillStyle = "rgba(255,255,255,0.8)";
    ctx.font = "bold 14px sans-serif";
    ctx.fillText("P2: Step into right half", cw * 0.75, ch * 0.52);
  }

  // Hit flashes
  if (state.p1.hitFlash > 0.02) { ctx.fillStyle = `rgba(239,68,68,${state.p1.hitFlash * 0.25})`; ctx.fillRect(0, 0, midX, ch); state.p1.hitFlash *= 0.82; }
  if (state.p2.hitFlash > 0.02) { ctx.fillStyle = `rgba(239,68,68,${state.p2.hitFlash * 0.25})`; ctx.fillRect(midX, 0, midX, ch); state.p2.hitFlash *= 0.82; }

  // Floating popups
  const keepPop = [];
  for (const p of state.popups) {
    p.life -= dt; p.y -= dt * 45;
    if (p.life <= 0) continue;
    ctx.font = "900 18px sans-serif";
    ctx.textAlign = "center";
    ctx.strokeStyle = "#000"; ctx.lineWidth = 4; ctx.strokeText(p.text, p.x, p.y);
    ctx.fillStyle = p.color; ctx.fillText(p.text, p.x, p.y);
    keepPop.push(p);
  }
  state.popups = keepPop;

  // KO Banner
  if (state.winner) {
    const wh = HERO_MAP[state.winner === 1 ? state.p1Hero : state.p2Hero];
    ctx.fillStyle = "rgba(8,12,22,0.88)";
    ctx.fillRect(cw * 0.1, ch * 0.38, cw * 0.8, 120);
    ctx.strokeStyle = wh.color; ctx.lineWidth = 3; ctx.strokeRect(cw * 0.1, ch * 0.38, cw * 0.8, 120);
    ctx.fillStyle = wh.color; ctx.font = "900 28px sans-serif"; ctx.textAlign = "center";
    ctx.fillText(`K.O.! PLAYER ${state.winner} WINS`, cw * 0.5, ch * 0.38 + 52);
    ctx.fillStyle = "#fff"; ctx.font = "bold 14px sans-serif";
    ctx.fillText(`${wh.name.toUpperCase()} • Tap ↻ for Rematch`, cw * 0.5, ch * 0.38 + 86);
  }
  ctx.textAlign = "left";
}

// ---------- Main Loop ----------
function loop() {
  if (!state.running) return;
  const now = performance.now();
  const dt = Math.min(0.05, Math.max(0.004, (now - state.lastT) / 1000));
  state.lastT = now;
  state.time += dt;

  const cw = state.viewW, ch = state.viewH;
  ctx.save();
  if (state.shake > 0.5) {
    ctx.translate((Math.random() - 0.5) * state.shake, (Math.random() - 0.5) * state.shake);
    state.shake *= 0.78;
  }

  let data;
  if (state.useDemo || !state.stream || !video.videoWidth) {
    data = makeDemoFrame(cw, ch);
  } else {
    const mirror = state.facing === "user";
    const scale = Math.max(cw / video.videoWidth, ch / video.videoHeight);
    const dw = video.videoWidth * scale, dh = video.videoHeight * scale;
    const ox = (cw - dw) * 0.5, oy = (ch - dh) * 0.5;
    ctx.save();
    if (mirror) { ctx.translate(cw, 0); ctx.scale(-1, 1); }
    ctx.drawImage(video, ox, oy, dw, dh);
    ctx.restore();
    data = detectFrame(cw, ch, mirror);
  }

  if (state.mode === "battle") {
    updateBattle(cw, ch, dt, data.hands, data.faces);
  } else {
    let heroId = state.soloHero;
    if (heroId === "auto") {
      const g = new Set(data.hands.map((h) => h.gesture));
      if (g.has("PINCH")) heroId = "infinity";
      else if (g.has("THWIP") || g.has("ROCK")) heroId = "spider_man";
      else if (g.has("CLAW")) heroId = "scarlet_witch";
      else if (g.has("FIST")) heroId = "doctor_doom";
      else if (g.has("POINT") || g.has("FINGER_GUN")) heroId = "thor";
      else heroId = "doctor_strange";
    }
    drawHeroFX(heroId, data.hands, data.faces[0] || null);
  }

  // Particles & shockwaves
  ctx.save();
  ctx.globalCompositeOperation = "lighter";
  const nextP = [];
  for (const p of state.particles) {
    p.life -= dt; if (p.life <= 0) continue;
    p.vy += p.gravity * dt; p.x += p.vx * dt; p.y += p.vy * dt;
    ctx.globalAlpha = p.life / p.maxLife;
    ctx.fillStyle = p.color;
    ctx.beginPath(); ctx.arc(p.x, p.y, p.size, 0, Math.PI * 2); ctx.fill();
    nextP.push(p);
  }
  state.particles = nextP;

  const nextS = [];
  for (const sw of state.shockwaves) {
    sw.life -= dt; if (sw.life <= 0) continue;
    const prog = 1 - sw.life / sw.maxLife;
    ctx.globalAlpha = 1 - prog;
    ctx.strokeStyle = sw.color; ctx.lineWidth = 6 * (1 - prog);
    ctx.beginPath(); ctx.arc(sw.x, sw.y, sw.r + (sw.maxR - sw.r) * prog, 0, Math.PI * 2); ctx.stroke();
    nextS.push(sw);
  }
  state.shockwaves = nextS;
  ctx.restore();

  if (state.flashAlpha > 0.02) {
    ctx.fillStyle = state.flashColor;
    ctx.globalAlpha = state.flashAlpha;
    ctx.fillRect(0, 0, cw, ch);
    ctx.globalAlpha = 1;
    state.flashAlpha *= 0.82;
  }
  ctx.restore();

  state.fpsFrames++;
  if (now - state.fpsT0 >= 500) {
    fpsPill.textContent = `${((state.fpsFrames * 1000) / (now - state.fpsT0)).toFixed(0)} FPS`;
    state.fpsFrames = 0; state.fpsT0 = now;
  }
  requestAnimationFrame(loop);
}

// ---------- Event Wiring ----------
populateSelect(selP1, state.p1Hero);
populateSelect(selP2, state.p2Hero);
populateSelect(menuP1, state.p1Hero);
populateSelect(menuP2, state.p2Hero);
syncModeUI();

$("pickSolo").onclick = () => { state.mode = "solo"; syncModeUI(); };
$("pickBattle").onclick = () => { state.mode = "battle"; syncModeUI(); };
$("pickAI").onclick = () => { state.p2IsAI = true; syncModeUI(); };
$("pickHuman").onclick = () => { state.p2IsAI = false; syncModeUI(); };
menuP1.onchange = () => { state.p1Hero = menuP1.value; syncModeUI(); };
menuP2.onchange = () => { state.p2Hero = menuP2.value; syncModeUI(); };
selP1.onchange = () => { state.p1Hero = selP1.value; menuP1.value = selP1.value; };
selP2.onchange = () => { state.p2Hero = selP2.value; menuP2.value = selP2.value; };

$("btnMenu").onclick = () => menuOverlay.classList.remove("hidden");
btnMode.onclick = () => { sfx.unlock(); state.mode = state.mode === "battle" ? "solo" : "battle"; if (state.mode === "battle") resetRound(true); syncModeUI(); };
btnCostumes.onclick = () => { state.costumes = !state.costumes; syncModeUI(); };
btnAudio.onclick = () => { state.audio = !state.audio; sfx.unlock(); syncModeUI(); };
btnP2Mode.onclick = () => { state.p2IsAI = !state.p2IsAI; syncModeUI(); };
$("btnRematch").onclick = () => { sfx.unlock(); resetRound(false); };

btnFlip.onclick = async () => {
  state.facing = state.facing === "user" ? "environment" : "user";
  if (!state.useDemo) {
    try { await startCamera(); } catch { state.useDemo = true; }
  }
};

$("btnSnap").onclick = () => {
  const link = document.createElement("a");
  link.download = `marvel-vfx-${Date.now()}.png`;
  link.href = canvas.toDataURL("image/png");
  link.click();
};

// Hybrid Touch Action Pad (great backup or combo with gestures!)
$("btnBlast").onclick = () => { sfx.unlock(); fireProjectile(state.p1, { x: state.p1.anchor.x + 30, y: state.p1.anchor.y }, state.p2.anchor, state.p1.ult >= 100 ? "ult" : "heavy"); };
$("btnShield").onclick = () => { sfx.unlock(); state.p1.touchShield = 0.85; sfx.shield(); };
$("btnHeal").onclick = () => { sfx.unlock(); if (state.p1.healCd <= 0 && state.p1.hp < 100) { state.p1.hp = Math.min(100, state.p1.hp + 10); state.p1.healCd = 2.5; addPopup("+10 HP", state.p1.anchor.x, state.p1.anchor.y - 36, "#4ade80"); sfx.heal(); } };
$("btnUlt").onclick = () => { sfx.unlock(); if (state.p1.ult >= 100) fireProjectile(state.p1, { x: state.p1.anchor.x + 30, y: state.p1.anchor.y }, state.p2.anchor, "ult"); else addPopup(`ULT ${Math.round(state.p1.ult)}%`, state.p1.anchor.x, state.p1.anchor.y - 36, "#a855f7"); };

$("btnStartCam").onclick = async () => {
  sfx.unlock();
  menuStatus.textContent = "Opening camera...";
  state.useDemo = false;
  try {
    await startCamera();
    menuOverlay.classList.add("hidden");
    resetRound(true);
    if (!state.running) { state.running = true; state.lastT = performance.now(); loop(); }
    initMediaPipe();
  } catch (err) {
    menuStatus.textContent = "Camera blocked — try HTTPS URL or Demo Mode!";
  }
};

$("btnStartDemo").onclick = () => {
  sfx.unlock();
  state.useDemo = true;
  menuOverlay.classList.add("hidden");
  resetRound(true);
  if (!state.running) { state.running = true; state.lastT = performance.now(); loop(); }
};

// Register service worker for Add-to-Home-Screen installability
if ("serviceWorker" in navigator) {
  navigator.serviceWorker.register("./sw.js").catch(() => {});
}
