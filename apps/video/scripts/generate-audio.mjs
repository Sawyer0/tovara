import crypto from "node:crypto";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const SCRIPT_DIR = path.dirname(fileURLToPath(import.meta.url));
const VIDEO_ROOT = path.resolve(SCRIPT_DIR, "..");
const AUDIO_OUT_DIR = path.join(VIDEO_ROOT, "public/audio");
const CUES_OUT_PATH = path.join(VIDEO_ROOT, "src/data/audio-cues.json");

const SAMPLE_RATE = 48000;
const CHANNELS = 2;
const BITS_PER_SAMPLE = 16;
const BLOCK_ALIGN = CHANNELS * (BITS_PER_SAMPLE / 8); // 4
const BYTE_RATE = SAMPLE_RATE * BLOCK_ALIGN; // 192000
const MASTER_SEED = 0x544f5641; // "TOVA"

function clamp(x, lo, hi) {
  return x < lo ? lo : x > hi ? hi : x;
}

function clamp01(x) {
  return x < 0 ? 0 : x > 1 ? 1 : x;
}

function mulberry32(seed) {
  let state = seed >>> 0;
  return () => {
    state = (state + 0x6d2b79f5) >>> 0;
    let t = Math.imul(state ^ (state >>> 15), 1 | state);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

function makeNoiseBuffer(len, seed) {
  const rng = mulberry32(seed);
  const out = new Float64Array(len);
  for (let i = 0; i < len; i += 1) {
    out[i] = rng() * 2 - 1;
  }
  return out;
}

function midiToHz(midi) {
  return 440 * Math.pow(2, (midi - 69) / 12);
}

function raisedCosine(t) {
  return 0.5 - 0.5 * Math.cos(Math.PI * clamp01(t));
}

function panGains(pan) {
  const theta = ((clamp(pan, -1, 1) + 1) * Math.PI) / 4;
  return [Math.cos(theta), Math.sin(theta)];
}

function softLimit(x) {
  return Math.abs(x) <= 0.85 ? x : Math.tanh(x);
}

function createBiquad(type, fc, q) {
  const safeFc = clamp(fc, 20, SAMPLE_RATE * 0.45);
  const w0 = (2 * Math.PI * safeFc) / SAMPLE_RATE;
  const cosW0 = Math.cos(w0);
  const sinW0 = Math.sin(w0);
  const alpha = sinW0 / (2 * q);

  let b0 = 0;
  let b1 = 0;
  let b2 = 0;
  if (type === "lowpass") {
    b0 = (1 - cosW0) / 2;
    b1 = 1 - cosW0;
    b2 = (1 - cosW0) / 2;
  } else if (type === "highpass") {
    b0 = (1 + cosW0) / 2;
    b1 = -(1 + cosW0);
    b2 = (1 + cosW0) / 2;
  } else {
    throw new Error(`Unsupported biquad type: ${type}`);
  }

  const a0 = 1 + alpha;
  const a1 = -2 * cosW0;
  const a2 = 1 - alpha;
  const nb0 = b0 / a0;
  const nb1 = b1 / a0;
  const nb2 = b2 / a0;
  const na1 = a1 / a0;
  const na2 = a2 / a0;

  let x1 = 0;
  let x2 = 0;
  let y1 = 0;
  let y2 = 0;

  return (x) => {
    const y = nb0 * x + nb1 * x1 + nb2 * x2 - na1 * y1 - na2 * y2;
    x2 = x1;
    x1 = x;
    y2 = y1;
    y1 = y;
    return y;
  };
}

function createDynamicBandpass(fc0, q0) {
  let b0 = 0;
  let b2 = 0;
  let a1 = 0;
  let a2 = 0;
  let x1 = 0;
  let x2 = 0;
  let y1 = 0;
  let y2 = 0;

  const update = (fc, q) => {
    const safeFc = clamp(fc, 60, SAMPLE_RATE * 0.45);
    const w0 = (2 * Math.PI * safeFc) / SAMPLE_RATE;
    const cosW0 = Math.cos(w0);
    const sinW0 = Math.sin(w0);
    const alpha = sinW0 / (2 * q);
    const a0 = 1 + alpha;
    // Constant 0 dB peak gain RBJ bandpass
    b0 = alpha / a0;
    b2 = -alpha / a0;
    a1 = (-2 * cosW0) / a0;
    a2 = (1 - alpha) / a0;
  };

  update(fc0, q0);

  return {
    update,
    process(x) {
      const y = b0 * x + b2 * x2 - a1 * y1 - a2 * y2;
      x2 = x1;
      x1 = x;
      y2 = y1;
      y1 = y;
      return y;
    },
  };
}

function applyLowPass4PoleStereo(L, R, fc) {
  const qs = [0.5412, 1.3065];
  for (const q of qs) {
    const fl = createBiquad("lowpass", fc, q);
    const fr = createBiquad("lowpass", fc, q);
    for (let i = 0; i < L.length; i += 1) {
      L[i] = fl(L[i]);
      R[i] = fr(R[i]);
    }
  }
}

function applyHighPassStereo(L, R, fc, q = 0.7071) {
  const fl = createBiquad("highpass", fc, q);
  const fr = createBiquad("highpass", fc, q);
  for (let i = 0; i < L.length; i += 1) {
    L[i] = fl(L[i]);
    R[i] = fr(R[i]);
  }
}

function applyEdgeFades(L, R, fadeInSec, fadeOutSec) {
  const n = L.length;
  const inFrames = Math.min(Math.round(fadeInSec * SAMPLE_RATE), n);
  const outFrames = Math.min(Math.round(fadeOutSec * SAMPLE_RATE), n);
  for (let i = 0; i < inFrames; i += 1) {
    const g = raisedCosine(i / Math.max(1, inFrames - 1));
    L[i] *= g;
    R[i] *= g;
  }
  for (let i = 0; i < outFrames; i += 1) {
    const idx = n - 1 - i;
    const g = raisedCosine(i / Math.max(1, outFrames - 1));
    L[idx] *= g;
    R[idx] *= g;
  }
}

function normalizeToPeakDb(L, R, targetDbFs) {
  let maxAbs = 0;
  for (let i = 0; i < L.length; i += 1) {
    const al = Math.abs(L[i]);
    const ar = Math.abs(R[i]);
    if (al > maxAbs) maxAbs = al;
    if (ar > maxAbs) maxAbs = ar;
  }
  if (maxAbs <= 1e-12) {
    throw new Error("Generated silent buffer before normalization");
  }
  const targetLin = Math.pow(10, targetDbFs / 20);
  const gain = targetLin / maxAbs;
  for (let i = 0; i < L.length; i += 1) {
    L[i] *= gain;
    R[i] *= gain;
  }
}

function zeroEndpoints(L, R, extraIndices = []) {
  const n = L.length;
  L[0] = 0;
  R[0] = 0;
  L[n - 1] = 0;
  R[n - 1] = 0;
  for (const idx of extraIndices) {
    if (idx >= 0 && idx < n) {
      L[idx] = 0;
      R[idx] = 0;
    }
  }
}

function addPadChord(L, R, startSec, endSec, midis, amp, detuneHz, coreMix, panPositions) {
  const startIdx = Math.max(0, Math.round(startSec * SAMPLE_RATE));
  const endIdx = Math.min(L.length, Math.round(endSec * SAMPLE_RATE));
  const durSec = (endIdx - startIdx) / SAMPLE_RATE;
  const fadeSec = Math.min(1.05, durSec * 0.3);

  for (let v = 0; v < midis.length; v += 1) {
    const f = midiToHz(midis[v]);
    const pan = panPositions[v % panPositions.length];
    const [gl, gr] = panGains(pan);
    const phase = (v * 1.13 + startSec * 0.71) % (2 * Math.PI);
    const wCore = 2 * Math.PI * f;
    const wL = 2 * Math.PI * (f - detuneHz);
    const wR = 2 * Math.PI * (f + detuneHz);
    const vAmp = amp / Math.sqrt(midis.length);

    for (let i = startIdx; i < endIdx; i += 1) {
      const t = (i - startIdx) / SAMPLE_RATE;
      const envIn = t < fadeSec ? raisedCosine(t / fadeSec) : 1;
      const rem = durSec - t;
      const envOut = rem < fadeSec ? raisedCosine(rem / fadeSec) : 1;
      const env = envIn * envOut;

      const core =
        Math.sin(wCore * t + phase) + 0.08 * Math.sin(2 * wCore * t + phase * 1.5);
      const shimL = Math.sin(wL * t + phase);
      const shimR = Math.sin(wR * t + phase);

      const sL = coreMix * core + (1 - coreMix) * shimL;
      const sR = coreMix * core + (1 - coreMix) * shimR;
      L[i] += sL * env * vAmp * gl;
      R[i] += sR * env * vAmp * gr;
    }
  }
}

function addFeltMarimba(L, R, onsetSec, midi, amp, pan) {
  const startIdx = Math.round(onsetSec * SAMPLE_RATE);
  const durSec = 1.35;
  const count = Math.min(Math.round(durSec * SAMPLE_RATE), L.length - startIdx);
  if (count <= 0) return;

  const f = midiToHz(midi);
  const [gl, gr] = panGains(pan);
  const w1 = 2 * Math.PI * f;
  const w2 = 2 * Math.PI * f * 2;
  const w4 = 2 * Math.PI * f * 3.98;

  for (let k = 0; k < count; k += 1) {
    const t = k / SAMPLE_RATE;
    const atk = 1 - Math.exp(-t / 0.005);
    const body =
      Math.sin(w1 * t) * Math.exp(-t / 0.42) +
      0.14 * Math.sin(w2 * t) * Math.exp(-t / 0.16) +
      0.04 * Math.sin(w4 * t) * Math.exp(-t / 0.045);
    const sample = body * atk * amp;
    const idx = startIdx + k;
    L[idx] += sample * gl;
    R[idx] += sample * gr;
  }
}

function synthCalmPulse() {
  const durSec = 30;
  const n = durSec * SAMPLE_RATE; // 1,440,000
  const L = new Float64Array(n);
  const R = new Float64Array(n);
  const pans = [-0.28, -0.1, 0.1, 0.28];

  // Phrase A (0..15s): Fmaj9 -> C/E -> Dm9 -> F6
  addPadChord(L, R, 0.0, 5.0, [53, 57, 60, 64, 67], 0.34, 0.03, 0.78, pans);
  addPadChord(L, R, 4.0, 9.0, [52, 55, 60, 67], 0.32, 0.03, 0.78, pans);
  addPadChord(L, R, 8.0, 12.0, [50, 57, 60, 64], 0.33, 0.03, 0.78, pans);
  addPadChord(L, R, 11.0, 14.96, [53, 57, 60, 62], 0.32, 0.03, 0.78, pans);

  // Phrase B (15..30s): Bbmaj7 -> C -> Dm9 -> F
  addPadChord(L, R, 15.04, 20.0, [46, 53, 57, 62, 65], 0.34, 0.03, 0.78, pans);
  addPadChord(L, R, 19.0, 24.0, [48, 55, 60, 64], 0.32, 0.03, 0.78, pans);
  addPadChord(L, R, 23.0, 27.0, [50, 57, 60, 64], 0.33, 0.03, 0.78, pans);
  addPadChord(L, R, 26.0, 29.98, [53, 57, 60, 65], 0.34, 0.03, 0.78, pans);

  // Warm felt-marimba fifths locked to 60/120 BPM (0.5s / 1.0s grid)
  const patternA = [
    [0.0, 65, 0.24, -0.18],
    [0.5, 72, 0.16, 0.12],
    [1.5, 69, 0.19, -0.1],
    [2.0, 65, 0.22, 0.16],
    [3.0, 67, 0.21, -0.15],
    [4.0, 64, 0.23, 0.12],
    [4.5, 72, 0.15, -0.12],
    [5.5, 67, 0.18, 0.16],
    [6.0, 72, 0.22, -0.18],
    [7.0, 69, 0.19, 0.1],
    [8.0, 62, 0.24, -0.14],
    [8.5, 69, 0.16, 0.14],
    [9.5, 72, 0.18, -0.12],
    [10.0, 64, 0.21, 0.16],
    [11.0, 65, 0.23, -0.15],
    [11.5, 69, 0.16, 0.12],
    [12.0, 72, 0.22, -0.1],
    [13.0, 65, 0.2, 0.14],
  ];
  const patternB = [
    [15.5, 65, 0.21, -0.16],
    [16.0, 70, 0.23, 0.14],
    [16.5, 74, 0.16, -0.1],
    [17.5, 69, 0.19, 0.15],
    [18.0, 65, 0.21, -0.14],
    [19.0, 67, 0.23, 0.12],
    [19.5, 72, 0.16, -0.12],
    [20.5, 76, 0.17, 0.16],
    [21.0, 67, 0.21, -0.18],
    [22.0, 72, 0.2, 0.12],
    [23.0, 62, 0.24, -0.14],
    [23.5, 69, 0.16, 0.14],
    [24.5, 72, 0.18, -0.12],
    [25.0, 64, 0.21, 0.16],
    [26.0, 65, 0.24, -0.16],
    [26.5, 72, 0.17, 0.12],
    [27.0, 69, 0.2, -0.1],
    [28.0, 65, 0.19, 0.14],
  ];

  for (const [sec, midi, amp, pan] of [...patternA, ...patternB]) {
    addFeltMarimba(L, R, sec, midi, amp, pan);
  }

  applyHighPassStereo(L, R, 45);
  applyLowPass4PoleStereo(L, R, 1950);

  // Clean fade-in (0.35s), mid-point breath around 15.0s (+/-25ms exact zero window), fade-out (0.75s)
  const mid = 15 * SAMPLE_RATE; // 720,000
  const zeroHalf = Math.round(0.025 * SAMPLE_RATE); // 1,200 frames (+/-25ms)
  const downFrames = Math.round(0.42 * SAMPLE_RATE);
  const upFrames = Math.round(0.22 * SAMPLE_RATE);
  const fadeInFrames = Math.round(0.35 * SAMPLE_RATE);
  const fadeOutFrames = Math.round(0.75 * SAMPLE_RATE);

  for (let i = 0; i < n; i += 1) {
    let g = 1;
    if (i < fadeInFrames) {
      g *= raisedCosine(i / Math.max(1, fadeInFrames - 1));
    }
    if (i >= n - fadeOutFrames) {
      g *= raisedCosine((n - 1 - i) / Math.max(1, fadeOutFrames - 1));
    }
    if (i >= mid - zeroHalf - downFrames && i < mid - zeroHalf) {
      const u = (mid - zeroHalf - i) / downFrames;
      g *= raisedCosine(u);
    } else if (i >= mid - zeroHalf && i <= mid + zeroHalf) {
      g = 0;
    } else if (i > mid + zeroHalf && i <= mid + zeroHalf + upFrames) {
      const u = (i - (mid + zeroHalf)) / upFrames;
      g *= raisedCosine(u);
    }
    L[i] *= g;
    R[i] *= g;
  }

  normalizeToPeakDb(L, R, -5.0);
  zeroEndpoints(L, R, [mid - 1, mid]);
  return { file: "tovi-drop-pulse.wav", leadMode: "bed", L, R };
}

function synthClick() {
  const n = Math.round(0.1 * SAMPLE_RATE);
  const L = new Float64Array(n);
  const R = new Float64Array(n);
  const noise = makeNoiseBuffer(n, MASTER_SEED + 1);
  const bp = createDynamicBandpass(1650, 1.8);
  const pre = Math.round(0.004 * SAMPLE_RATE);
  let phase = 0;

  for (let i = pre; i < n; i += 1) {
    const t = (i - pre) / SAMPLE_RATE;
    const freq = 260 + 360 * Math.exp(-t / 0.0055);
    phase += (2 * Math.PI * freq) / SAMPLE_RATE;
    const body = 0.74 * Math.sin(phase) * Math.exp(-t / 0.009);
    const tap = 0.48 * bp.process(noise[i]) * Math.exp(-t / 0.0038);
    const s = body + tap;
    L[i] = s;
    R[i] = s;
  }

  applyLowPass4PoleStereo(L, R, 3000);
  applyEdgeFades(L, R, 0.002, 0.012);
  normalizeToPeakDb(L, R, -7.0);
  zeroEndpoints(L, R);
  return { file: "click.wav", leadMode: "percussive", L, R };
}

function synthPop() {
  const n = Math.round(0.15 * SAMPLE_RATE);
  const L = new Float64Array(n);
  const R = new Float64Array(n);
  const pre = Math.round(0.005 * SAMPLE_RATE);
  let phase = 0;

  for (let i = pre; i < n; i += 1) {
    const t = (i - pre) / SAMPLE_RATE;
    const freq =
      340 +
      130 * (1 - Math.exp(-t / 0.008)) * Math.exp(-t / 0.032) -
      120 * Math.exp(-t / 0.008);
    phase += (2 * Math.PI * freq) / SAMPLE_RATE;
    const env = (1 - Math.exp(-t / 0.0035)) * Math.exp(-t / 0.034);
    const s = (Math.sin(phase) + 0.14 * Math.sin(2 * phase)) * env;
    L[i] = s;
    R[i] = s;
  }

  applyLowPass4PoleStereo(L, R, 2200);
  applyEdgeFades(L, R, 0.003, 0.018);
  normalizeToPeakDb(L, R, -7.5);
  zeroEndpoints(L, R);
  return { file: "pop.wav", leadMode: "percussive", L, R };
}

function synthWhoosh() {
  const n = Math.round(0.32 * SAMPLE_RATE);
  const durSec = n / SAMPLE_RATE;
  const L = new Float64Array(n);
  const R = new Float64Array(n);
  const nL = makeNoiseBuffer(n, MASTER_SEED + 2);
  const nR = makeNoiseBuffer(n, MASTER_SEED + 3);
  const bpL = createDynamicBandpass(320, 1.7);
  const bpR = createDynamicBandpass(320 * 1.04, 1.7);
  const crestSec = 0.088;

  for (let i = 0; i < n; i += 1) {
    const t = i / SAMPLE_RATE;
    const u = i / Math.max(1, n - 1);
    const env =
      t <= crestSec
        ? Math.pow(raisedCosine(t / crestSec), 1.25)
        : Math.pow(raisedCosine((durSec - t) / Math.max(1e-6, durSec - crestSec)), 1.65);

    const fc = 320 + (1250 - 320) * Math.pow(u, 0.85);
    bpL.update(fc, 1.7);
    bpR.update(fc * 1.04, 1.7);
    const fl = bpL.process(nL[i]);
    const fr = bpR.process(nR[i]);

    const mid = 0.5 * (fl + fr);
    const side = 0.5 * (fl - fr);
    const wL = 0.78 * mid + 0.22 * side;
    const wR = 0.78 * mid - 0.22 * side;
    const [gl, gr] = panGains(-0.22 + 0.44 * u);
    L[i] = wL * env * gl;
    R[i] = wR * env * gr;
  }

  applyHighPassStereo(L, R, 160);
  applyLowPass4PoleStereo(L, R, 2200);
  applyEdgeFades(L, R, 0.015, 0.03);
  normalizeToPeakDb(L, R, -8.0);
  zeroEndpoints(L, R);
  return { file: "whoosh.wav", leadMode: "envelope-crest", L, R };
}

function synthSwitch() {
  const n = Math.round(0.15 * SAMPLE_RATE);
  const L = new Float64Array(n);
  const R = new Float64Array(n);
  const noise = makeNoiseBuffer(n, MASTER_SEED + 4);
  const bp1 = createDynamicBandpass(1400, 1.9);
  const bp2 = createDynamicBandpass(1950, 2.0);
  const t1 = Math.round(0.006 * SAMPLE_RATE);
  const t2 = Math.round(0.038 * SAMPLE_RATE);

  for (let i = 0; i < n; i += 1) {
    let s = 0;
    if (i >= t1) {
      const d1 = (i - t1) / SAMPLE_RATE;
      s +=
        0.56 * Math.sin(2 * Math.PI * 460 * d1) * Math.exp(-d1 / 0.0085) +
        0.42 * bp1.process(noise[i]) * Math.exp(-d1 / 0.0042);
    }
    if (i >= t2) {
      const d2 = (i - t2) / SAMPLE_RATE;
      s +=
        0.64 * Math.sin(2 * Math.PI * 690 * d2) * Math.exp(-d2 / 0.009) +
        0.44 * bp2.process(noise[i]) * Math.exp(-d2 / 0.0045);
    }
    L[i] = s;
    R[i] = s;
  }

  applyLowPass4PoleStereo(L, R, 3000);
  applyEdgeFades(L, R, 0.003, 0.018);
  normalizeToPeakDb(L, R, -7.5);
  zeroEndpoints(L, R);
  return { file: "switch.wav", leadMode: "percussive", L, R };
}

function synthPageTurn() {
  const n = Math.round(0.3 * SAMPLE_RATE);
  const L = new Float64Array(n);
  const R = new Float64Array(n);
  const nL = makeNoiseBuffer(n, MASTER_SEED + 5);
  const nR = makeNoiseBuffer(n, MASTER_SEED + 6);
  const grainRng = mulberry32(MASTER_SEED + 7);
  const grain = new Float64Array(64);
  for (let g = 0; g < grain.length; g += 1) {
    grain[g] = 0.72 + 0.28 * grainRng();
  }

  const bpL = createDynamicBandpass(680, 1.55);
  const bpR = createDynamicBandpass(680 * 1.03, 1.55);
  const peakU = 0.36;

  for (let i = 0; i < n; i += 1) {
    const u = i / Math.max(1, n - 1);
    const env =
      u <= peakU
        ? Math.pow(raisedCosine(u / peakU), 1.2)
        : Math.pow(raisedCosine((1 - u) / (1 - peakU)), 1.55);

    const fc = 680 + (1660 - 680) * u;
    bpL.update(fc, 1.55);
    bpR.update(fc * 1.03, 1.55);

    const gMod = grain[Math.floor(i / 24) % grain.length];
    const fl = bpL.process(nL[i]) * gMod;
    const fr = bpR.process(nR[i]) * gMod;
    const mid = 0.5 * (fl + fr);
    const side = 0.5 * (fl - fr);
    const pL = 0.72 * mid + 0.28 * side;
    const pR = 0.72 * mid - 0.28 * side;
    const [gl, gr] = panGains(0.2 - 0.4 * u);
    L[i] = pL * env * gl;
    R[i] = pR * env * gr;
  }

  applyHighPassStereo(L, R, 300);
  applyLowPass4PoleStereo(L, R, 2500);
  applyEdgeFades(L, R, 0.015, 0.03);
  normalizeToPeakDb(L, R, -9.0);
  zeroEndpoints(L, R);
  return { file: "page-turn.wav", leadMode: "envelope-crest", L, R };
}

function synthCalmChime() {
  const n = Math.round(1.1 * SAMPLE_RATE);
  const L = new Float64Array(n);
  const R = new Float64Array(n);
  const notes = [
    { onset: 0.004, midi: 77, pan: -0.14, tau: 0.46, amp: 0.62 }, // F5
    { onset: 0.052, midi: 84, pan: 0.14, tau: 0.42, amp: 0.42 }, // C6
  ];

  for (const note of notes) {
    const start = Math.round(note.onset * SAMPLE_RATE);
    const f = midiToHz(note.midi);
    const [gl, gr] = panGains(note.pan);
    for (let i = start; i < n; i += 1) {
      const t = (i - start) / SAMPLE_RATE;
      const atk = 1 - Math.exp(-t / 0.009);
      const tone =
        Math.sin(2 * Math.PI * f * t) * Math.exp(-t / note.tau) +
        0.16 * Math.sin(2 * Math.PI * f * 2 * t) * Math.exp(-t / (note.tau * 0.45)) +
        0.03 * Math.sin(2 * Math.PI * f * 3 * t) * Math.exp(-t / (note.tau * 0.22));
      const s = tone * atk * note.amp;
      L[i] += s * gl;
      R[i] += s * gr;
    }
  }

  applyLowPass4PoleStereo(L, R, 2600);
  applyEdgeFades(L, R, 0.004, 0.12);
  normalizeToPeakDb(L, R, -7.0);
  zeroEndpoints(L, R);
  return { file: "calm-chime.wav", leadMode: "percussive", L, R };
}

function synthSoftSwell() {
  const n = Math.round(0.92 * SAMPLE_RATE);
  const durSec = n / SAMPLE_RATE;
  const L = new Float64Array(n);
  const R = new Float64Array(n);
  const midis = [53, 60, 67];
  const pans = [-0.22, 0, 0.22];
  const crestSec = 0.58;

  for (let v = 0; v < midis.length; v += 1) {
    const f = midiToHz(midis[v]);
    const [gl, gr] = panGains(pans[v]);
    const ph = v * 0.9;
    const wCore = 2 * Math.PI * f;
    const wL = 2 * Math.PI * (f - 0.03);
    const wR = 2 * Math.PI * (f + 0.03);

    for (let i = 0; i < n; i += 1) {
      const t = i / SAMPLE_RATE;
      const env =
        t <= crestSec
          ? Math.pow(raisedCosine(t / crestSec), 1.45)
          : Math.pow(raisedCosine((durSec - t) / Math.max(1e-6, durSec - crestSec)), 1.5);
      const core = Math.sin(wCore * t + ph) + 0.07 * Math.sin(2 * wCore * t + ph);
      const sL = (0.8 * core + 0.2 * Math.sin(wL * t + ph)) * env * gl;
      const sR = (0.8 * core + 0.2 * Math.sin(wR * t + ph)) * env * gr;
      L[i] += sL;
      R[i] += sR;
    }
  }

  applyHighPassStereo(L, R, 55);
  applyLowPass4PoleStereo(L, R, 1700);
  applyEdgeFades(L, R, 0.03, 0.08);
  normalizeToPeakDb(L, R, -8.0);
  zeroEndpoints(L, R);
  return { file: "soft-swell.wav", leadMode: "envelope-crest", L, R };
}

function encodeWav(L, R) {
  const numFrames = L.length;
  const dataSize = numFrames * BLOCK_ALIGN;
  const buf = Buffer.alloc(44 + dataSize);

  buf.write("RIFF", 0, 4, "ascii");
  buf.writeUInt32LE(36 + dataSize, 4);
  buf.write("WAVE", 8, 4, "ascii");
  buf.write("fmt ", 12, 4, "ascii");
  buf.writeUInt32LE(16, 16);
  buf.writeUInt16LE(1, 20); // PCM
  buf.writeUInt16LE(CHANNELS, 22);
  buf.writeUInt32LE(SAMPLE_RATE, 24);
  buf.writeUInt32LE(BYTE_RATE, 28);
  buf.writeUInt16LE(BLOCK_ALIGN, 32);
  buf.writeUInt16LE(BITS_PER_SAMPLE, 34);
  buf.write("data", 36, 4, "ascii");
  buf.writeUInt32LE(dataSize, 40);

  let offset = 44;
  for (let i = 0; i < numFrames; i += 1) {
    const qL = Math.round(clamp(softLimit(L[i]), -1, 1) * 32767);
    const qR = Math.round(clamp(softLimit(R[i]), -1, 1) * 32767);
    buf.writeInt16LE(qL, offset);
    buf.writeInt16LE(qR, offset + 2);
    offset += 4;
  }
  return buf;
}

function roundTo(val, digits) {
  const p = Math.pow(10, digits);
  return Math.round(val * p) / p;
}

function dbFromLin(x) {
  return x <= 1e-6 ? -120 : 20 * Math.log10(x);
}

function measureWavBuffer(buf, fileName, leadMode) {
  if (buf.length < 44) throw new Error(`${fileName}: buffer too short`);
  const riff = buf.toString("ascii", 0, 4);
  const chunkSize = buf.readUInt32LE(4);
  const wave = buf.toString("ascii", 8, 12);
  const fmt = buf.toString("ascii", 12, 16);
  const fmtSize = buf.readUInt32LE(16);
  const audioFormat = buf.readUInt16LE(20);
  const channels = buf.readUInt16LE(22);
  const sampleRate = buf.readUInt32LE(24);
  const byteRate = buf.readUInt32LE(28);
  const blockAlign = buf.readUInt16LE(32);
  const bitsPerSample = buf.readUInt16LE(34);
  const dataId = buf.toString("ascii", 36, 40);
  const dataSize = buf.readUInt32LE(40);

  if (
    riff !== "RIFF" ||
    wave !== "WAVE" ||
    fmt !== "fmt " ||
    fmtSize !== 16 ||
    audioFormat !== 1 ||
    channels !== CHANNELS ||
    sampleRate !== SAMPLE_RATE ||
    byteRate !== BYTE_RATE ||
    blockAlign !== BLOCK_ALIGN ||
    bitsPerSample !== BITS_PER_SAMPLE ||
    dataId !== "data" ||
    chunkSize !== 36 + dataSize ||
    buf.length !== 44 + dataSize
  ) {
    throw new Error(`${fileName}: RIFF/WAVE header verification failed`);
  }

  const frames = dataSize / BLOCK_ALIGN;
  let peakAbs = 0;
  let sumSqStereo = 0;
  let sumSqMono = 0;
  let sumL2 = 0;
  let sumR2 = 0;
  let sumLR = 0;

  const hpfL1 = createBiquad("highpass", 4000, 0.5412);
  const hpfL2 = createBiquad("highpass", 4000, 1.3065);
  const hpfR1 = createBiquad("highpass", 4000, 0.5412);
  const hpfR2 = createBiquad("highpass", 4000, 1.3065);
  let sumSqHi4k = 0;

  const normL = new Float64Array(frames);
  const normR = new Float64Array(frames);
  let startSampleMax = 0;
  let endSampleMax = 0;

  for (let i = 0; i < frames; i += 1) {
    const off = 44 + i * 4;
    const iL = buf.readInt16LE(off);
    const iR = buf.readInt16LE(off + 2);
    const aL = Math.abs(iL);
    const aR = Math.abs(iR);
    if (aL > peakAbs) peakAbs = aL;
    if (aR > peakAbs) peakAbs = aR;
    if (i === 0) startSampleMax = Math.max(aL, aR);
    if (i === frames - 1) endSampleMax = Math.max(aL, aR);

    const sL = iL / 32768;
    const sR = iR / 32768;
    normL[i] = sL;
    normR[i] = sR;

    sumSqStereo += 0.5 * (sL * sL + sR * sR);
    const m = 0.5 * (sL + sR);
    sumSqMono += m * m;
    sumL2 += sL * sL;
    sumR2 += sR * sR;
    sumLR += sL * sR;

    const hiL = hpfL2(hpfL1(sL));
    const hiR = hpfR2(hpfR1(sR));
    sumSqHi4k += 0.5 * (hiL * hiL + hiR * hiR);
  }

  const peakDbFs = roundTo(dbFromLin(peakAbs / 32768), 2);
  const rmsLin = Math.sqrt(sumSqStereo / frames);
  const rmsMonoLin = Math.sqrt(sumSqMono / frames);
  const hi4kRmsLin = Math.sqrt(sumSqHi4k / frames);
  const rmsDbFs = roundTo(dbFromLin(rmsLin), 2);
  const monoLossDb = roundTo(dbFromLin(rmsMonoLin) - dbFromLin(rmsLin), 2);
  const stereoCorr =
    sumL2 > 0 && sumR2 > 0 ? roundTo(sumLR / Math.sqrt(sumL2 * sumR2), 3) : 1;
  const hi4kRelDb = roundTo(dbFromLin(hi4kRmsLin) - dbFromLin(rmsLin), 1);

  let leadSec = 0;
  if (leadMode === "percussive") {
    const threshold = peakAbs * 0.1; // -20 dB
    let idx = 0;
    for (let i = 0; i < frames; i += 1) {
      const off = 44 + i * 4;
      const m = Math.max(Math.abs(buf.readInt16LE(off)), Math.abs(buf.readInt16LE(off + 2)));
      if (m >= threshold) {
        idx = i;
        break;
      }
    }
    leadSec = roundTo(idx / SAMPLE_RATE, 4);
  } else if (leadMode === "envelope-crest") {
    const win = Math.round(0.008 * SAMPLE_RATE); // 8ms = 384 frames
    let acc = 0;
    let bestAcc = -1;
    let bestCenter = 0;
    for (let i = 0; i < frames; i += 1) {
      const e = 0.5 * (normL[i] * normL[i] + normR[i] * normR[i]);
      acc += e;
      if (i >= win) {
        const old = 0.5 * (normL[i - win] * normL[i - win] + normR[i - win] * normR[i - win]);
        acc -= old;
      }
      if (i >= win - 1 && acc > bestAcc) {
        bestAcc = acc;
        bestCenter = i - (win - 1) / 2;
      }
    }
    leadSec = roundTo(bestCenter / SAMPLE_RATE, 4);
  }

  const leadFrames30 = Math.round(leadSec * 30);
  const sha256 = crypto.createHash("sha256").update(buf).digest("hex");

  const metrics = {
    file: `audio/${fileName}`,
    durationSec: roundTo(frames / SAMPLE_RATE, 4),
    peakDbFs,
    leadSec,
    leadFrames30,
    rmsDbFs,
    sampleRate,
    channels,
    bitsPerSample,
    frames,
    leadMode,
    startSampleMax,
    endSampleMax,
    monoLossDb,
    stereoCorr,
    hi4kRelDb,
    sha256,
  };

  if (leadMode === "bed") {
    const mid = 15 * SAMPLE_RATE; // 720,000
    const checkHalf = Math.round(0.02 * SAMPLE_RATE); // +/-20ms
    let mid15AbsMax = 0;
    for (let i = mid - checkHalf; i <= mid + checkHalf; i += 1) {
      const off = 44 + i * 4;
      const m = Math.max(Math.abs(buf.readInt16LE(off)), Math.abs(buf.readInt16LE(off + 2)));
      if (m > mid15AbsMax) mid15AbsMax = m;
    }
    metrics.mid15AbsMax = mid15AbsMax;
    metrics.mid15PeakDbFs = roundTo(dbFromLin(mid15AbsMax / 32768), 2);

    // Silence spans below -50 dBFS (ignoring tiny leading start silence at 0s if < 0.05s)
    const silenceThreshLin = Math.pow(10, -50 / 20);
    const silenceSpans = [];
    let runStart = -1;
    for (let i = 0; i < frames; i += 1) {
      const peakLin = Math.max(Math.abs(normL[i]), Math.abs(normR[i]));
      if (peakLin < silenceThreshLin) {
        if (runStart < 0) runStart = i;
      } else if (runStart >= 0) {
        const durSec = (i - runStart) / SAMPLE_RATE;
        if (durSec >= 0.05) {
          silenceSpans.push({
            startSec: roundTo(runStart / SAMPLE_RATE, 3),
            endSec: roundTo(i / SAMPLE_RATE, 3),
            durSec: roundTo(durSec, 3),
          });
        }
        runStart = -1;
      }
    }
    if (runStart >= 0) {
      const durSec = (frames - runStart) / SAMPLE_RATE;
      if (durSec >= 0.05) {
        silenceSpans.push({
          startSec: roundTo(runStart / SAMPLE_RATE, 3),
          endSec: roundTo(frames / SAMPLE_RATE, 3),
          durSec: roundTo(durSec, 3),
        });
      }
    }
    metrics.silenceSpansBelow50dB = silenceSpans;
  }

  return metrics;
}

function assertMetrics(metrics, fileName) {
  const fail = (msg) => {
    throw new Error(`[audio self-assert] ${fileName}: ${msg}`);
  };
  if (metrics.startSampleMax !== 0) fail(`startSampleMax=${metrics.startSampleMax} !== 0`);
  if (metrics.endSampleMax !== 0) fail(`endSampleMax=${metrics.endSampleMax} !== 0`);
  if (metrics.monoLossDb < -1.0) fail(`monoLossDb=${metrics.monoLossDb} < -1.0 dB`);
  if (metrics.stereoCorr < 0.7) fail(`stereoCorr=${metrics.stereoCorr} < 0.70`);

  if (metrics.leadMode === "bed") {
    if (metrics.frames !== 1440000) fail(`expected 1440000 frames, got ${metrics.frames}`);
    if (metrics.peakDbFs < -6.0 || metrics.peakDbFs > -4.0) {
      fail(`bed peakDbFs=${metrics.peakDbFs} outside [-6.0, -4.0]`);
    }
    if (metrics.mid15AbsMax !== 0) {
      fail(`mid15AbsMax=${metrics.mid15AbsMax} !== 0`);
    }
    for (const span of metrics.silenceSpansBelow50dB) {
      if (span.durSec >= 0.55) {
        fail(`silence span ${span.startSec}..${span.endSec} (${span.durSec}s) >= 0.55s`);
      }
    }
  } else if (metrics.peakDbFs >= -3.0) {
    fail(`SFX peakDbFs=${metrics.peakDbFs} >= -3.0 dBFS`);
  }
}

function atomicWrite(targetPath, data) {
  fs.mkdirSync(path.dirname(targetPath), { recursive: true });
  const tmpPath = `${targetPath}.tmp.${process.pid}`;
  try {
    fs.writeFileSync(tmpPath, data);
    fs.renameSync(tmpPath, targetPath);
  } catch (err) {
    try {
      fs.unlinkSync(tmpPath);
    } catch {
      // ignore
    }
    throw err;
  }
}

function main() {
  const generators = [
    synthCalmPulse,
    synthClick,
    synthPop,
    synthWhoosh,
    synthSwitch,
    synthPageTurn,
    synthCalmChime,
    synthSoftSwell,
  ];

  fs.mkdirSync(AUDIO_OUT_DIR, { recursive: true });
  const cues = {};

  for (const gen of generators) {
    const { file, leadMode, L, R } = gen();
    const wavBuf = encodeWav(L, R);
    const outPath = path.join(AUDIO_OUT_DIR, file);
    atomicWrite(outPath, wavBuf);

    // Re-read quantized bytes written to disk so every metric comes strictly from disk output.
    const writtenBuf = fs.readFileSync(outPath);
    const metrics = measureWavBuffer(writtenBuf, file, leadMode);
    assertMetrics(metrics, file);
    cues[file] = metrics;

    console.log(
      `OK ${file.padEnd(20)} frames=${String(metrics.frames).padStart(7)} ` +
        `bytes=${String(writtenBuf.length).padStart(7)} peak=${metrics.peakDbFs.toFixed(2)}dBFS ` +
        `rms=${metrics.rmsDbFs.toFixed(2)}dBFS lead=${metrics.leadSec.toFixed(4)}s(${metrics.leadFrames30}f) ` +
        `corr=${metrics.stereoCorr.toFixed(3)} mono=${metrics.monoLossDb.toFixed(2)}dB hi4k=${metrics.hi4kRelDb.toFixed(1)}dB`,
    );
  }

  atomicWrite(CUES_OUT_PATH, `${JSON.stringify(cues, null, 2)}\n`);
  console.log(`Wrote ${path.relative(VIDEO_ROOT, CUES_OUT_PATH)} (8 audio assets verified)`);
}

main();
