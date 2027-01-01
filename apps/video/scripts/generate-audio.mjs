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
const BLOCK_ALIGN = CHANNELS * (BITS_PER_SAMPLE / 8);
const BYTE_RATE = SAMPLE_RATE * BLOCK_ALIGN;
const BED_DURATION_SEC = 40;
const BED_FRAMES = BED_DURATION_SEC * SAMPLE_RATE;

const clamp = (x, lo, hi) => (x < lo ? lo : x > hi ? hi : x);
const clamp01 = (x) => (x < 0 ? 0 : x > 1 ? 1 : x);
const midiToHz = (m) => 440 * Math.pow(2, (m - 69) / 12);
const raisedCosine = (t) => 0.5 - 0.5 * Math.cos(Math.PI * clamp01(t));
const softLimit = (x) => (Math.abs(x) <= 0.85 ? x : Math.tanh(x));
const roundTo = (v, d) => Math.round(v * 10 ** d) / 10 ** d;
const dbFromLin = (x) => (x <= 1e-6 ? -120 : 20 * Math.log10(x));

function panGains(pan) {
  const th = ((clamp(pan, -1, 1) + 1) * Math.PI) / 4;
  return [Math.cos(th), Math.sin(th)];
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

function makeNoise(len, seed) {
  const rng = mulberry32(seed);
  const out = new Float64Array(len);
  for (let i = 0; i < len; i += 1) out[i] = rng() * 2 - 1;
  return out;
}

function createBiquad(type, fc, q) {
  const safeFc = clamp(fc, 20, SAMPLE_RATE * 0.45);
  const w0 = (2 * Math.PI * safeFc) / SAMPLE_RATE;
  const c = Math.cos(w0);
  const alpha = Math.sin(w0) / (2 * q);
  let b0 = 0;
  let b1 = 0;
  let b2 = 0;
  if (type === "lowpass") {
    b0 = (1 - c) / 2;
    b1 = 1 - c;
    b2 = b0;
  } else if (type === "highpass") {
    b0 = (1 + c) / 2;
    b1 = -(1 + c);
    b2 = b0;
  } else {
    b0 = alpha;
    b1 = 0;
    b2 = -alpha;
  }
  const a0 = 1 + alpha;
  const nb0 = b0 / a0;
  const nb1 = b1 / a0;
  const nb2 = b2 / a0;
  const na1 = (-2 * c) / a0;
  const na2 = (1 - alpha) / a0;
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

function applyEdgeFades(L, R, inSec, outSec) {
  const n = L.length;
  const inF = Math.min(Math.round(inSec * SAMPLE_RATE), n);
  const outF = Math.min(Math.round(outSec * SAMPLE_RATE), n);
  for (let i = 0; i < inF; i += 1) {
    const g = raisedCosine(i / Math.max(1, inF - 1));
    L[i] *= g;
    R[i] *= g;
  }
  for (let i = 0; i < outF; i += 1) {
    const idx = n - 1 - i;
    const g = raisedCosine(i / Math.max(1, outF - 1));
    L[idx] *= g;
    R[idx] *= g;
  }
}

function normalizeToPeakDb(L, R, targetDbFs) {
  let maxAbs = 0;
  for (let i = 0; i < L.length; i += 1) {
    maxAbs = Math.max(maxAbs, Math.abs(L[i]), Math.abs(R[i]));
  }
  const gain = Math.pow(10, targetDbFs / 20) / Math.max(1e-9, maxAbs);
  for (let i = 0; i < L.length; i += 1) {
    L[i] *= gain;
    R[i] *= gain;
  }
}

function zeroEndpoints(L, R) {
  L[0] = 0;
  R[0] = 0;
  L[L.length - 1] = 0;
  R[R.length - 1] = 0;
}

function addPluck(L, R, t0, midi, amp, durSec, pan) {
  const s0 = Math.round(t0 * SAMPLE_RATE);
  const cnt = Math.min(Math.round(durSec * SAMPLE_RATE), L.length - s0);
  if (cnt <= 0) return;
  const f = midiToHz(midi);
  const [gl, gr] = panGains(pan);
  for (let i = 0; i < cnt; i += 1) {
    const t = i / SAMPLE_RATE;
    const env = (1 - Math.exp(-t * 190)) * Math.exp(-t * (6.2 / durSec));
    const sig =
      Math.sin(2 * Math.PI * f * t) +
      0.34 * Math.sin(4 * Math.PI * f * t) * Math.exp(-t * 14) +
      0.12 * Math.sin(6 * Math.PI * f * t) * Math.exp(-t * 24);
    L[s0 + i] += sig * env * amp * gl;
    R[s0 + i] += sig * env * amp * gr;
  }
}

function addBass(L, R, t0, midi, amp, durSec) {
  const s0 = Math.round(t0 * SAMPLE_RATE);
  const cnt = Math.min(Math.round(durSec * SAMPLE_RATE), L.length - s0);
  if (cnt <= 0) return;
  const f = midiToHz(midi);
  for (let i = 0; i < cnt; i += 1) {
    const t = i / SAMPLE_RATE;
    const env = (1 - Math.exp(-t * 160)) * Math.exp(-t * (3.1 / durSec));
    const s = Math.sin(2 * Math.PI * f * t) + 0.25 * Math.sin(4 * Math.PI * f * t) * Math.exp(-t * 9);
    const v = s * env * amp;
    L[s0 + i] += v;
    R[s0 + i] += v;
  }
}

function addKick(L, R, t0, amp) {
  const s0 = Math.round(t0 * SAMPLE_RATE);
  const cnt = Math.min(Math.round(0.18 * SAMPLE_RATE), L.length - s0);
  if (cnt <= 0) return;
  let ph = 0;
  for (let i = 0; i < cnt; i += 1) {
    const t = i / SAMPLE_RATE;
    const f = 54 + 122 * Math.exp(-t * 36);
    ph += (2 * Math.PI * f) / SAMPLE_RATE;
    const env = (1 - Math.exp(-t * 500)) * Math.exp(-t * 18);
    const v = Math.sin(ph) * env * amp;
    L[s0 + i] += v;
    R[s0 + i] += v;
  }
}

function addSnap(L, R, t0, amp, noise) {
  const s0 = Math.round(t0 * SAMPLE_RATE);
  const cnt = Math.min(Math.round(0.095 * SAMPLE_RATE), L.length - s0);
  if (cnt <= 0) return;
  const bp = createBiquad("bandpass", 2100, 1.4);
  for (let i = 0; i < cnt; i += 1) {
    const t = i / SAMPLE_RATE;
    const env = (1 - Math.exp(-t * 900)) * Math.exp(-t * 48);
    const v = (bp(noise[i % noise.length]) * 0.8 + Math.sin(2 * Math.PI * 195 * t) * 0.25) * env * amp;
    L[s0 + i] += v * 0.96;
    R[s0 + i] += v * 1.04;
  }
}

function addHat(L, R, t0, amp, noise, pan) {
  const s0 = Math.round(t0 * SAMPLE_RATE);
  const cnt = Math.min(Math.round(0.045 * SAMPLE_RATE), L.length - s0);
  if (cnt <= 0) return;
  const hp = createBiquad("highpass", 7200, 0.9);
  const [gl, gr] = panGains(pan);
  for (let i = 0; i < cnt; i += 1) {
    const t = i / SAMPLE_RATE;
    const env = Math.exp(-t * 115);
    const s = hp(noise[(i + s0) % noise.length]) * env * amp;
    L[s0 + i] += s * gl;
    R[s0 + i] += s * gr;
  }
}

function addPad(L, R, t0, t1, midis, amp, detuneHz) {
  const s0 = Math.max(0, Math.round(t0 * SAMPLE_RATE));
  const s1 = Math.min(L.length, Math.round(t1 * SAMPLE_RATE));
  const dur = (s1 - s0) / SAMPLE_RATE;
  const fade = Math.min(0.42, dur * 0.28);
  const vAmp = amp / Math.sqrt(midis.length);
  for (let v = 0; v < midis.length; v += 1) {
    const f = midiToHz(midis[v]);
    const ph = v * 0.77;
    for (let i = s0; i < s1; i += 1) {
      const t = (i - s0) / SAMPLE_RATE;
      const eIn = t < fade ? raisedCosine(t / fade) : 1;
      const eOut = dur - t < fade ? raisedCosine((dur - t) / fade) : 1;
      const env = eIn * eOut;
      const core = Math.sin(2 * Math.PI * f * t + ph);
      L[i] += (0.86 * core + 0.14 * Math.sin(2 * Math.PI * (f - detuneHz) * t + ph)) * env * vAmp;
      R[i] += (0.86 * core + 0.14 * Math.sin(2 * Math.PI * (f + detuneHz) * t + ph)) * env * vAmp;
    }
  }
}

function synthBrightPopBed() {
  const L = new Float64Array(BED_FRAMES);
  const R = new Float64Array(BED_FRAMES);
  const noise = makeNoise(SAMPLE_RATE, 0x705a2027);
  const beat = 0.5;
  const prog = [
    { bass: 48, chord: [60, 64, 67, 74], arp: [72, 76, 79, 86, 79, 76, 74, 79] },
    { bass: 43, chord: [59, 62, 67, 71], arp: [71, 74, 79, 83, 79, 74, 71, 74] },
    { bass: 45, chord: [60, 64, 69, 72], arp: [72, 76, 81, 84, 81, 76, 72, 76] },
    { bass: 41, chord: [60, 65, 69, 72], arp: [69, 72, 77, 81, 77, 72, 74, 76] },
  ];

  for (let bar = 0; bar < 19; bar += 1) {
    const tBar = bar * 2.0;
    const h = prog[bar % prog.length];
    const isIntro = bar < 2;
    const isBuild = bar >= 17;
    const padGain = isBuild ? 0.18 : 0.13;
    addPad(L, R, tBar, tBar + 2.08, h.chord, padGain, 0.35);

    for (let s = 0; s < 8; s += 1) {
      const ts = tBar + s * 0.25;
      const note = h.arp[s] + (bar >= 14 && s % 2 === 1 ? 12 : 0);
      const pGain = isIntro ? 0.14 : isBuild ? 0.19 : 0.16;
      addPluck(L, R, ts, note, pGain * (s % 2 === 0 ? 1 : 0.72), 0.38, s % 2 === 0 ? -0.18 : 0.18);
      if (s % 2 === 1) addHat(L, R, ts, isIntro ? 0.08 : 0.12, noise, 0.15);
    }

    for (let b = 0; b < 4; b += 1) {
      const tb = tBar + b * beat;
      if (!isIntro || b % 2 === 0) addKick(L, R, tb, isIntro ? 0.34 : 0.42);
      if (b === 1 || b === 3) addSnap(L, R, tb, isIntro ? 0.14 : 0.24, noise);
      if (!isIntro && b % 2 === 0) addBass(L, R, tb, h.bass, 0.27, 0.44);
      if (!isIntro && b === 3) addBass(L, R, tb + 0.25, h.bass + 7, 0.16, 0.22);
    }
  }

  addPad(L, R, 37.96, 39.96, [48, 60, 64, 67, 71, 74], 0.28, 0.3);
  addPluck(L, R, 38.0, 72, 0.24, 1.85, -0.12);
  addPluck(L, R, 38.04, 76, 0.22, 1.8, 0.0);
  addPluck(L, R, 38.08, 79, 0.24, 1.75, 0.14);
  addPluck(L, R, 38.12, 84, 0.22, 1.7, 0.05);
  addBass(L, R, 38.0, 48, 0.32, 1.75);

  const lpfL = createBiquad("lowpass", 9200, 0.707);
  const lpfR = createBiquad("lowpass", 9200, 0.707);
  for (let i = 0; i < BED_FRAMES; i += 1) {
    L[i] = Math.tanh(lpfL(L[i]) * 2.1);
    R[i] = Math.tanh(lpfR(R[i]) * 2.1);
  }
  applyEdgeFades(L, R, 0.015, 0.22);
  normalizeToPeakDb(L, R, -4.5);
  zeroEndpoints(L, R);
  return { file: "tovara-bright-pop.wav", leadMode: "bed", L, R };
}

function synthPop() {
  const n = Math.round(0.11 * SAMPLE_RATE);
  const L = new Float64Array(n);
  const R = new Float64Array(n);
  let ph = 0;
  for (let i = 0; i < n; i += 1) {
    const t = i / SAMPLE_RATE;
    ph += (2 * Math.PI * (420 + 560 * Math.exp(-t * 36))) / SAMPLE_RATE;
    const env = (1 - Math.exp(-t * 600)) * Math.exp(-t * 38);
    const v = (Math.sin(ph) + 0.2 * Math.sin(ph * 2)) * env;
    L[i] = v;
    R[i] = v;
  }
  applyEdgeFades(L, R, 0.002, 0.015);
  normalizeToPeakDb(L, R, -5.0);
  zeroEndpoints(L, R);
  return { file: "pop.wav", leadMode: "percussive", L, R };
}

function synthClick() {
  const n = Math.round(0.055 * SAMPLE_RATE);
  const L = new Float64Array(n);
  const R = new Float64Array(n);
  const noise = makeNoise(n, 0xc11c2027);
  const bp = createBiquad("bandpass", 2600, 1.8);
  for (let i = 0; i < n; i += 1) {
    const t = i / SAMPLE_RATE;
    const env = (1 - Math.exp(-t * 1400)) * Math.exp(-t * 92);
    const v = (bp(noise[i]) * 0.7 + Math.sin(2 * Math.PI * 1750 * t) * 0.35) * env;
    L[i] = v;
    R[i] = v;
  }
  applyEdgeFades(L, R, 0.001, 0.008);
  normalizeToPeakDb(L, R, -5.5);
  zeroEndpoints(L, R);
  return { file: "click.wav", leadMode: "percussive", L, R };
}

function synthApproveChime() {
  const n = Math.round(0.56 * SAMPLE_RATE);
  const L = new Float64Array(n);
  const R = new Float64Array(n);
  addPluck(L, R, 0.0, 76, 0.5, 0.5, -0.1);
  addPluck(L, R, 0.08, 83, 0.48, 0.44, 0.0);
  addPluck(L, R, 0.16, 88, 0.45, 0.38, 0.12);
  applyEdgeFades(L, R, 0.004, 0.06);
  normalizeToPeakDb(L, R, -4.5);
  zeroEndpoints(L, R);
  return { file: "approve-chime.wav", leadMode: "percussive", L, R };
}

function synthOrderDing() {
  const n = Math.round(0.72 * SAMPLE_RATE);
  const L = new Float64Array(n);
  const R = new Float64Array(n);
  addPluck(L, R, 0.0, 84, 0.48, 0.65, -0.08);
  addPluck(L, R, 0.075, 91, 0.52, 0.6, 0.1);
  addPluck(L, R, 0.075, 96, 0.18, 0.48, 0.0);
  applyEdgeFades(L, R, 0.004, 0.09);
  normalizeToPeakDb(L, R, -4.2);
  zeroEndpoints(L, R);
  return { file: "order-ding.wav", leadMode: "percussive", L, R };
}

function synthWhoosh() {
  const n = Math.round(0.28 * SAMPLE_RATE);
  const L = new Float64Array(n);
  const R = new Float64Array(n);
  const noise = makeNoise(n, 0x05102027);
  const bpC = createBiquad("bandpass", 740, 1.15);
  const bpAir = createBiquad("bandpass", 1320, 1.3);
  for (let i = 0; i < n; i += 1) {
    const p = i / (n - 1);
    const env = Math.sin(Math.PI * p) ** 1.6;
    const core = bpC(noise[i]) * env;
    const air = bpAir(noise[i]) * env * 0.16;
    L[i] = core - air * 0.35;
    R[i] = core + air * 0.35;
  }
  applyEdgeFades(L, R, 0.01, 0.025);
  normalizeToPeakDb(L, R, -6.5);
  zeroEndpoints(L, R);
  return { file: "whoosh.wav", leadMode: "envelope-crest", L, R };
}

function synthSoftStep() {
  const n = Math.round(0.22 * SAMPLE_RATE);
  const L = new Float64Array(n);
  const R = new Float64Array(n);
  addPluck(L, R, 0.0, 69, 0.46, 0.14, -0.06);
  addPluck(L, R, 0.07, 64, 0.42, 0.14, 0.06);
  applyEdgeFades(L, R, 0.004, 0.03);
  normalizeToPeakDb(L, R, -6.0);
  zeroEndpoints(L, R);
  return { file: "soft-step.wav", leadMode: "percussive", L, R };
}

function encodeWav(L, R) {
  const dataSize = L.length * BLOCK_ALIGN;
  const buf = Buffer.alloc(44 + dataSize);
  buf.write("RIFF", 0, 4, "ascii");
  buf.writeUInt32LE(36 + dataSize, 4);
  buf.write("WAVE", 8, 4, "ascii");
  buf.write("fmt ", 12, 4, "ascii");
  buf.writeUInt32LE(16, 16);
  buf.writeUInt16LE(1, 20);
  buf.writeUInt16LE(CHANNELS, 22);
  buf.writeUInt32LE(SAMPLE_RATE, 24);
  buf.writeUInt32LE(BYTE_RATE, 28);
  buf.writeUInt16LE(BLOCK_ALIGN, 32);
  buf.writeUInt16LE(BITS_PER_SAMPLE, 34);
  buf.write("data", 36, 4, "ascii");
  buf.writeUInt32LE(dataSize, 40);
  let off = 44;
  for (let i = 0; i < L.length; i += 1) {
    buf.writeInt16LE(Math.round(clamp(softLimit(L[i]), -1, 1) * 32767), off);
    buf.writeInt16LE(Math.round(clamp(softLimit(R[i]), -1, 1) * 32767), off + 2);
    off += 4;
  }
  return buf;
}

function measureWav(buf, fileName, leadMode) {
  const frames = buf.readUInt32LE(40) / BLOCK_ALIGN;
  let peakAbs = 0;
  let sumSq = 0;
  let sumMono = 0;
  let sumL2 = 0;
  let sumR2 = 0;
  let sumLR = 0;
  const normL = new Float64Array(frames);
  const normR = new Float64Array(frames);
  let startSampleMax = 0;
  let endSampleMax = 0;

  for (let i = 0; i < frames; i += 1) {
    const off = 44 + i * 4;
    const iL = buf.readInt16LE(off);
    const iR = buf.readInt16LE(off + 2);
    peakAbs = Math.max(peakAbs, Math.abs(iL), Math.abs(iR));
    if (i === 0) startSampleMax = Math.max(Math.abs(iL), Math.abs(iR));
    if (i === frames - 1) endSampleMax = Math.max(Math.abs(iL), Math.abs(iR));
    const sL = iL / 32768;
    const sR = iR / 32768;
    normL[i] = sL;
    normR[i] = sR;
    sumSq += 0.5 * (sL * sL + sR * sR);
    const m = 0.5 * (sL + sR);
    sumMono += m * m;
    sumL2 += sL * sL;
    sumR2 += sR * sR;
    sumLR += sL * sR;
  }

  let leadSec = 0;
  if (leadMode === "percussive") {
    const thr = peakAbs * 0.1;
    for (let i = 0; i < frames; i += 1) {
      if (Math.max(Math.abs(normL[i]), Math.abs(normR[i])) * 32768 >= thr) {
        leadSec = roundTo(i / SAMPLE_RATE, 4);
        break;
      }
    }
  } else if (leadMode === "envelope-crest") {
    const win = Math.round(0.008 * SAMPLE_RATE);
    let acc = 0;
    let best = -1;
    let bestCenter = 0;
    for (let i = 0; i < frames; i += 1) {
      acc += 0.5 * (normL[i] * normL[i] + normR[i] * normR[i]);
      if (i >= win) acc -= 0.5 * (normL[i - win] * normL[i - win] + normR[i - win] * normR[i - win]);
      if (i >= win - 1 && acc > best) {
        best = acc;
        bestCenter = i - (win - 1) / 2;
      }
    }
    leadSec = roundTo(bestCenter / SAMPLE_RATE, 4);
  }

  const rmsDbFs = roundTo(dbFromLin(Math.sqrt(sumSq / frames)), 2);
  const monoLossDb = roundTo(dbFromLin(Math.sqrt(sumMono / frames)) - rmsDbFs, 2);
  const stereoCorr = sumL2 > 0 && sumR2 > 0 ? roundTo(sumLR / Math.sqrt(sumL2 * sumR2), 3) : 1;
  const metrics = {
    file: `audio/${fileName}`,
    durationSec: roundTo(frames / SAMPLE_RATE, 4),
    peakDbFs: roundTo(dbFromLin(peakAbs / 32768), 2),
    leadSec,
    leadFrames30: Math.round(leadSec * 30),
    rmsDbFs,
    sampleRate: SAMPLE_RATE,
    channels: CHANNELS,
    bitsPerSample: BITS_PER_SAMPLE,
    frames,
    leadMode,
    startSampleMax,
    endSampleMax,
    monoLossDb,
    stereoCorr,
    sha256: crypto.createHash("sha256").update(buf).digest("hex"),
  };

  if (leadMode === "bed") {
    const thr = Math.pow(10, -50 / 20);
    const spans = [];
    let runStart = -1;
    for (let i = 0; i < frames; i += 1) {
      if (Math.max(Math.abs(normL[i]), Math.abs(normR[i])) < thr) {
        if (runStart < 0) runStart = i;
      } else if (runStart >= 0) {
        const durSec = (i - runStart) / SAMPLE_RATE;
        if (durSec >= 0.05) {
          spans.push({ startSec: roundTo(runStart / SAMPLE_RATE, 3), endSec: roundTo(i / SAMPLE_RATE, 3), durSec: roundTo(durSec, 3) });
        }
        runStart = -1;
      }
    }
    if (runStart >= 0) {
      const durSec = (frames - runStart) / SAMPLE_RATE;
      if (durSec >= 0.05) {
        spans.push({ startSec: roundTo(runStart / SAMPLE_RATE, 3), endSec: roundTo(frames / SAMPLE_RATE, 3), durSec: roundTo(durSec, 3) });
      }
    }
    metrics.silenceSpansBelow50dB = spans;
  }
  return metrics;
}

function assertMetrics(m, fileName) {
  const fail = (msg) => {
    throw new Error(`[audio self-assert] ${fileName}: ${msg}`);
  };
  if (m.startSampleMax !== 0) fail(`startSampleMax=${m.startSampleMax}`);
  if (m.endSampleMax !== 0) fail(`endSampleMax=${m.endSampleMax}`);
  if (m.monoLossDb < -1.0) fail(`monoLossDb=${m.monoLossDb}`);
  if (m.stereoCorr < 0.7) fail(`stereoCorr=${m.stereoCorr}`);
  if (m.leadMode === "bed") {
    if (m.frames !== BED_FRAMES) fail(`expected ${BED_FRAMES} frames, got ${m.frames}`);
    if (m.peakDbFs < -6.0 || m.peakDbFs > -4.0) fail(`bed peakDbFs=${m.peakDbFs}`);
    for (const span of m.silenceSpansBelow50dB) {
      if (span.durSec >= 0.55) fail(`silence span ${span.startSec}..${span.endSec} (${span.durSec}s)`);
    }
  } else if (m.peakDbFs >= -3.0) {
    fail(`SFX peakDbFs=${m.peakDbFs}`);
  }
}

function main() {
  fs.mkdirSync(AUDIO_OUT_DIR, { recursive: true });
  const cues = {};
  const gens = [
    synthBrightPopBed,
    synthPop,
    synthClick,
    synthApproveChime,
    synthOrderDing,
    synthWhoosh,
    synthSoftStep,
  ];
  for (const gen of gens) {
    const { file, leadMode, L, R } = gen();
    const outPath = path.join(AUDIO_OUT_DIR, file);
    fs.writeFileSync(outPath, encodeWav(L, R));
    const m = measureWav(fs.readFileSync(outPath), file, leadMode);
    assertMetrics(m, file);
    cues[file] = m;
    console.log(
      `OK ${file.padEnd(22)} frames=${String(m.frames).padStart(7)} peak=${m.peakDbFs.toFixed(2)}dBFS rms=${m.rmsDbFs.toFixed(2)}dBFS lead=${m.leadFrames30}f corr=${m.stereoCorr}`,
    );
  }
  fs.writeFileSync(CUES_OUT_PATH, `${JSON.stringify(cues, null, 2)}\n`);
  console.log(`Wrote ${path.relative(VIDEO_ROOT, CUES_OUT_PATH)} (7 audio assets verified)`);
}

main();
