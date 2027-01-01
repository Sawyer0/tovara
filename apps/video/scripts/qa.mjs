#!/usr/bin/env node
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { runFfmpeg, runFfprobe } from "./ffmpeg-bin.mjs";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const out = path.join(root, "out");
const qa = path.join(out, "qa");
const timing = JSON.parse(fs.readFileSync(path.join(out, "timing-dump.json"), "utf8"));
const beats = JSON.parse(fs.readFileSync(path.join(root, "src/data/beats.json"), "utf8"));

const SCENARIOS = Object.keys(timing.scenarios);
const NEUTRAL = SCENARIOS.flatMap((s) =>
  ["16x9", "9x16"].map((a) => ({ id: `${s}-${a}`, scenario: s, aspect: a })),
);
const SILENT = SCENARIOS.flatMap((s) =>
  (beats.scenarios[s]?.silentTwins ?? []).map((compId) => {
    const aspect = compId.endsWith("-9x16") ? "9x16" : "16x9";
    return { id: `${compId}-silent`, scenario: s, aspect, silent: true };
  }),
);
const mp4Of = (e) =>
  e.silent ? path.join(out, "silent", `${e.id}.mp4`) : path.join(out, `${e.id}.mp4`);

const [cmd = "all", ...rest] = process.argv.slice(2);
const onlyArg = rest.find((a) => a.startsWith("--only="));
const only = onlyArg ? new Set(onlyArg.slice(7).split(",")) : null;
const pick = (list) => list.filter((e) => (!only || only.has(e.id)) && fs.existsSync(mp4Of(e)));

const ffmpeg = (args, o = {}) =>
  runFfmpeg(["-hide_banner", "-nostdin", "-y", ...args], {
    allowNonZero: Boolean(o.allowFail),
    encoding: o.encoding,
    maxBuffer: o.maxBuffer,
  });
const mkdir = (d) => fs.mkdirSync(d, { recursive: true });

function extractFrames(mp4, frames, scaleW) {
  const tmp = fs.mkdtempSync(path.join(qa, ".tmp-"));
  const sel = frames.map((f) => `eq(n\\,${f})`).join("+");
  const vf = `select='${sel}'${scaleW ? `,scale=${scaleW}:-2:flags=lanczos` : ""}`;
  ffmpeg(["-i", mp4, "-vf", vf, "-fps_mode", "passthrough", path.join(tmp, "f%04d.png")]);
  const files = fs
    .readdirSync(tmp)
    .filter((f) => f.endsWith(".png"))
    .sort()
    .map((f) => path.join(tmp, f));
  return { tmp, files };
}

function tileImages(files, cols, outPng) {
  const n = files.length;
  const rows = Math.ceil(n / cols);
  const inputs = files.flatMap((f) => ["-i", f]);
  const pads = [];
  for (let i = n; i < rows * cols; i++) pads.push(i);
  const all = [...files.map((_, i) => `[${i}:v]`), ...pads.map(() => `[${n - 1}:v]`)];
  const layout = [];
  for (let i = 0; i < rows * cols; i++) {
    const c = i % cols;
    const r = Math.floor(i / cols);
    layout.push(
      `${c === 0 ? "0" : Array.from({ length: c }, () => "w0").join("+")}_${r === 0 ? "0" : Array.from({ length: r }, () => "h0").join("+")}`,
    );
  }
  if (rows * cols === 1) {
    fs.copyFileSync(files[0], outPng);
    return;
  }
  const filter = `${all.join("")}xstack=inputs=${rows * cols}:layout=${layout.join("|")}:fill=black[o]`;
  ffmpeg([...inputs, "-filter_complex", filter, "-map", "[o]", "-frames:v", "1", outPng]);
}

function settleFrames(s) {
  const sc = timing.scenarios[s];
  const frames = new Set();
  for (const scene of sc.scenes) {
    frames.add(Math.min(sc.totalFrames - 1, Math.round(scene.masterStart + (scene.masterEnd - scene.masterStart) * 0.6)));
  }
  frames.add(sc.totalFrames - 1);
  return [...frames].sort((x, y) => x - y);
}

function cmdStatic() {
  const dir = path.join(qa, "static");
  mkdir(dir);
  for (const e of pick(NEUTRAL)) {
    const frames = settleFrames(e.scenario);
    const { tmp, files } = extractFrames(mp4Of(e), frames);
    files.forEach((f, i) =>
      fs.renameSync(f, path.join(dir, `${e.id}-f${String(frames[i]).padStart(4, "0")}.png`)),
    );
    fs.rmSync(tmp, { recursive: true, force: true });
    console.log(`static ${e.id}: ${files.length} frames`);
  }
}

function cmdSheets() {
  const dir = path.join(qa, "sheets");
  mkdir(dir);
  for (const e of pick(NEUTRAL)) {
    const total = timing.scenarios[e.scenario].totalFrames;
    const step = total >= 900 ? 30 : 15;
    const frames = [];
    for (let f = 0; f < total; f += step) frames.push(f);
    const { tmp, files } = extractFrames(mp4Of(e), frames, e.aspect === "16x9" ? 320 : 180);
    tileImages(files, 8, path.join(dir, `${e.id}-sheet.png`));
    fs.rmSync(tmp, { recursive: true, force: true });
    console.log(`sheet ${e.id}: ${files.length} cells`);
  }
}

function cmdCuts() {
  const dir = path.join(qa, "cuts");
  mkdir(dir);
  for (const e of pick(NEUTRAL)) {
    const sc = timing.scenarios[e.scenario];
    const cuts = sc.beats.slice(1, -1);
    const frames = [];
    cuts.forEach((b, i) => {
      const t = sc.transitions[i] ?? 12;
      const start = b - t;
      for (const k of [-3, 0, 0.33, 0.66, 1, 1.25]) {
        frames.push(Math.max(0, Math.min(sc.totalFrames - 1, Math.round(start + k * t))));
      }
    });
    const uniq = [...new Set(frames)].sort((a, b) => a - b);
    const { tmp, files } = extractFrames(mp4Of(e), uniq, e.aspect === "16x9" ? 320 : 180);
    tileImages(files, 6, path.join(dir, `${e.id}-cuts.png`));
    fs.rmSync(tmp, { recursive: true, force: true });
    console.log(`cuts ${e.id}: ${cuts.length} cuts, ${files.length} cells`);
  }
}

function lumaDiffs(mp4) {
  const r = ffmpeg(["-i", mp4, "-vf", "scale=192:108:flags=area,format=gray", "-f", "rawvideo", "-"], {
    encoding: null,
    maxBuffer: 1 << 29,
  });
  const buf = r.stdout;
  const sz = 192 * 108;
  const n = Math.floor(buf.length / sz);
  const diffs = [0];
  for (let i = 1; i < n; i++) {
    let s = 0;
    const a = (i - 1) * sz;
    const b = i * sz;
    for (let p = 0; p < sz; p++) s += Math.abs(buf[b + p] - buf[a + p]);
    diffs.push(s / sz);
  }
  return diffs;
}

function cmdMotion() {
  const dir = path.join(qa, "motion");
  mkdir(dir);
  const summary = [];
  for (const e of pick(NEUTRAL)) {
    const sc = timing.scenarios[e.scenario];
    const diffs = lumaDiffs(mp4Of(e));
    const windows = sc.beats.slice(1, -1).map((b, i) => [b - (sc.transitions[i] ?? 12) - 2, b + 4]);
    const inWindow = (f) => windows.some(([a, b]) => f >= a && f <= b);
    const spikes = [];
    for (let f = 1; f < diffs.length; f++) {
      if (diffs[f] >= 18 && !inWindow(f)) {
        spikes.push({ frame: f, diff: Number(diffs[f].toFixed(2)) });
      }
    }
    let flat = 0;
    let maxFlat = 0;
    const holdStart = sc.totalFrames - 75;
    for (let f = 1; f < Math.min(diffs.length, holdStart); f++) {
      flat = diffs[f] < 0.05 ? flat + 1 : 0;
      maxFlat = Math.max(maxFlat, flat);
    }
    const rec = {
      id: e.id,
      frames: diffs.length,
      meanDiff: Number((diffs.reduce((a, b) => a + b, 0) / diffs.length).toFixed(3)),
      maxDiff: Number(Math.max(...diffs).toFixed(2)),
      midSceneSpikes: spikes,
      longestFlatRunBeforeEndHold: maxFlat,
      ok: spikes.length === 0 && maxFlat <= 45,
    };
    summary.push(rec);
    console.log(
      `motion ${e.id}: mean=${rec.meanDiff} max=${rec.maxDiff} spikes=${spikes.length} flat=${maxFlat} ${rec.ok ? "OK" : "FAIL"}`,
    );
  }
  const ok = summary.length > 0 && summary.every((r) => r.ok);
  fs.writeFileSync(
    path.join(dir, "motion-report.json"),
    JSON.stringify({ generatedAt: new Date().toISOString(), ok, results: summary }, null, 2),
  );
  if (!ok) process.exitCode = 1;
  return { ok, results: summary };
}

function probe(mp4) {
  const r = runFfprobe(["-v", "error", "-print_format", "json", "-show_streams", "-show_format", "-count_frames", mp4]);
  return JSON.parse(r.stdout);
}

function audit1(e, motionMap) {
  const mp4 = mp4Of(e);
  const sc = timing.scenarios[e.scenario];
  const [W, H] = e.aspect === "16x9" ? [1920, 1080] : [1080, 1920];
  const p = probe(mp4);
  const v = p.streams.find((s) => s.codec_type === "video");
  const auds = p.streams.filter((s) => s.codec_type === "audio");
  const issues = [];
  if (v.codec_name !== "h264") issues.push(`codec=${v.codec_name}`);
  if (v.pix_fmt !== "yuv420p") issues.push(`pix_fmt=${v.pix_fmt}`);
  if (v.width !== W || v.height !== H) issues.push(`dims=${v.width}x${v.height}`);
  if (v.r_frame_rate !== "30/1") issues.push(`fps=${v.r_frame_rate}`);
  if (Number(v.nb_read_frames) !== sc.totalFrames) issues.push(`frames=${v.nb_read_frames}`);
  if (v.color_primaries !== "bt709") issues.push(`primaries=${v.color_primaries}`);
  const rec = {
    id: e.id,
    file: path.relative(root, mp4),
    video: {
      codec: v.codec_name,
      pixFmt: v.pix_fmt,
      width: v.width,
      height: v.height,
      fps: v.r_frame_rate,
      frames: Number(v.nb_read_frames),
      colorPrimaries: v.color_primaries,
    },
    audioStreams: auds.length,
  };
  if (e.silent) {
    if (auds.length !== 0) issues.push(`silent_has_audio(${auds.length})`);
  } else {
    if (auds.length !== 1) issues.push(`audio_streams=${auds.length}`);
    else {
      const a = auds[0];
      if (a.codec_name !== "aac" || a.sample_rate !== "48000") {
        issues.push(`audio=${a.codec_name}@${a.sample_rate}`);
      }
      const r = ffmpeg(["-i", mp4, "-vn", "-af", "ebur128=peak=true", "-f", "null", "-"], { allowFail: true });
      const tail = r.stderr.slice(r.stderr.lastIndexOf("Summary:"));
      const I = Number(/I:\s+(-?[\d.]+) LUFS/.exec(tail)?.[1]);
      const TP = Number(/Peak:\s+(-?[\d.]+) dBFS/.exec(tail)?.[1]);
      rec.loudness = { integratedLufs: I, truePeakDbtp: TP };
      if (!(I >= -19 && I <= -13)) issues.push(`lufs=${I}`);
      if (!(TP < -1.0)) issues.push(`truePeak=${TP}`);
    }
    const motionRec = motionMap.get(e.id);
    if (motionRec) {
      rec.motion = motionRec;
      if (!motionRec.ok) {
        if (motionRec.midSceneSpikes.length > 0) issues.push(`mid_scene_spikes=${motionRec.midSceneSpikes.length}`);
        if (motionRec.longestFlatRunBeforeEndHold > 45) issues.push(`flat_run=${motionRec.longestFlatRunBeforeEndHold}`);
      }
    }
  }
  const bd = ffmpeg(["-i", mp4, "-an", "-vf", "blackdetect=d=0.01:pix_th=0.05", "-f", "null", "-"], { allowFail: true });
  const blacks = (bd.stderr.match(/black_start/g) || []).length;
  rec.blackFlashes = blacks;
  if (blacks) issues.push(`black_flashes=${blacks}`);
  const fd = ffmpeg(["-i", mp4, "-an", "-vf", "freezedetect=n=-60dB:d=2.0", "-f", "null", "-"], { allowFail: true });
  const holdStartSec = (sc.totalFrames - 75) / 30;
  const freezes = [...fd.stderr.matchAll(/freeze_start: ([\d.]+)/g)].map((m) => Number(m[1]));
  const badFreezes = freezes.filter((t) => t < holdStartSec - 0.05);
  rec.freezes = freezes;
  if (badFreezes.length) issues.push(`freeze_before_end_hold@${badFreezes.join(",")}`);
  rec.issues = issues;
  rec.status = issues.length ? "FAIL" : "PASS";
  return rec;
}

function cmdAudit(motionSummary) {
  mkdir(qa);
  let motionObj = motionSummary;
  const motionReportPath = path.join(qa, "motion", "motion-report.json");
  if (!motionObj && fs.existsSync(motionReportPath)) {
    motionObj = JSON.parse(fs.readFileSync(motionReportPath, "utf8"));
  }
  const motionMap = new Map((motionObj?.results ?? []).map((r) => [r.id, r]));
  const exportsList = [...NEUTRAL, ...SILENT];
  const results = [];
  for (const e of exportsList) {
    if (!fs.existsSync(mp4Of(e))) {
      results.push({ id: e.id, status: "MISSING", issues: ["mp4_missing"] });
      console.log(`audit ${e.id}: MISSING`);
      continue;
    }
    const rec = audit1(e, motionMap);
    results.push(rec);
    console.log(
      `audit ${e.id}: ${rec.status} ${rec.loudness ? `I=${rec.loudness.integratedLufs} TP=${rec.loudness.truePeakDbtp}` : ""} ${rec.issues.join(" ")}`,
    );
  }
  const motionOk = motionObj ? Boolean(motionObj.ok) : true;
  const ok = motionOk && results.every((r) => r.status === "PASS");
  fs.writeFileSync(
    path.join(qa, "audit-report.json"),
    JSON.stringify(
      { generatedAt: new Date().toISOString(), status: ok ? "PASS" : "FAIL", ok, motionOk, exports: results },
      null,
      2,
    ),
  );
  console.log(`audit overall: ${ok ? "PASS" : "FAIL"}`);
  if (!ok) process.exitCode = 1;
}

const cmds = { static: cmdStatic, sheets: cmdSheets, cuts: cmdCuts, motion: cmdMotion, audit: cmdAudit };
if (cmd === "all") {
  cmdStatic();
  cmdSheets();
  cmdCuts();
  const motionObj = cmdMotion();
  cmdAudit(motionObj);
} else if (cmds[cmd]) {
  cmds[cmd]();
} else {
  console.error(`Unknown command ${cmd}`);
  process.exit(2);
}
for (const d of fs.existsSync(qa) ? fs.readdirSync(qa) : []) {
  if (d.startsWith(".tmp-")) fs.rmSync(path.join(qa, d), { recursive: true, force: true });
}
