import crypto from "node:crypto";
import fs from "node:fs";
import { createRequire } from "node:module";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";

const SCRIPT_DIR = path.dirname(fileURLToPath(import.meta.url));
const VIDEO_ROOT = path.resolve(SCRIPT_DIR, "..");
const TIMELINE_TS_PATH = path.join(VIDEO_ROOT, "src/lib/timeline.ts");
const BEATS_JSON_PATH = path.join(VIDEO_ROOT, "src/data/beats.json");
const AUDIO_CUES_PATH = path.join(VIDEO_ROOT, "src/data/audio-cues.json");
const DUMP_OUT_PATH = path.join(VIDEO_ROOT, "out/timing-dump.json");

const SCENARIO_FILES = {
  DropDayFlagship: "src/compositions/s30/DropDayFlagship.tsx",
  TurnkeySlackAutopilot: "src/compositions/s30/TurnkeySlackAutopilot.tsx",
  ShortZeroSecretShield: "src/compositions/s15/ShortZeroSecretShield.tsx",
  ShortMarginXray: "src/compositions/s15/ShortMarginXray.tsx",
};

function sha256File(filePath) {
  return crypto.createHash("sha256").update(fs.readFileSync(filePath)).digest("hex");
}

function statSource(filePath) {
  const st = fs.statSync(filePath);
  return {
    sha256: sha256File(filePath),
    mtimeMs: st.mtimeMs,
    size: st.size,
  };
}

function loadTimelineModule() {
  const req = createRequire(import.meta.url);
  const ts = req("typescript");
  const sourceText = fs.readFileSync(TIMELINE_TS_PATH, "utf8");

  const pre = ts.preProcessFile(sourceText, true, true);
  const tmpDir = fs.mkdtempSync(path.join(os.tmpdir(), "tovara-timing-"));
  try {
    const tmpLibDir = path.join(tmpDir, "lib");
    fs.mkdirSync(tmpLibDir, { recursive: true });

    for (const imp of pre.importedFiles) {
      if (!imp.fileName.startsWith(".")) {
        throw new Error(`Unexpected non-relative import in timeline.ts: ${imp.fileName}`);
      }
      if (!imp.fileName.endsWith(".json")) {
        throw new Error(`Unexpected non-JSON relative import in timeline.ts: ${imp.fileName}`);
      }
      const srcJson = path.resolve(path.dirname(TIMELINE_TS_PATH), imp.fileName);
      const dstJson = path.resolve(tmpLibDir, imp.fileName);
      if (!fs.existsSync(srcJson)) {
        throw new Error(`Missing imported JSON file: ${srcJson}`);
      }
      fs.mkdirSync(path.dirname(dstJson), { recursive: true });
      fs.copyFileSync(srcJson, dstJson);
    }

    const transpiled = ts.transpileModule(sourceText, {
      fileName: "timeline.ts",
      reportDiagnostics: true,
      compilerOptions: {
        module: ts.ModuleKind.CommonJS,
        target: ts.ScriptTarget.ES2022,
        esModuleInterop: true,
        resolveJsonModule: true,
        strict: true,
      },
    });

    const diagErrors = (transpiled.diagnostics || []).filter(
      (d) => d.category === ts.DiagnosticCategory.Error,
    );
    if (diagErrors.length > 0) {
      const msg = diagErrors
        .map((d) => ts.flattenDiagnosticMessageText(d.messageText, "\n"))
        .join("; ");
      throw new Error(`TypeScript transpile error in timeline.ts: ${msg}`);
    }

    const outCjs = path.join(tmpLibDir, "timeline.cjs");
    fs.writeFileSync(outCjs, transpiled.outputText, "utf8");
    return req(outCjs);
  } finally {
    fs.rmSync(tmpDir, { recursive: true, force: true });
  }
}

function evaluateFrameExpr(ts, node, sceneStarts, context) {
  if (ts.isParenthesizedExpression(node)) {
    return evaluateFrameExpr(ts, node.expression, sceneStarts, context);
  }
  if (ts.isNumericLiteral(node)) {
    return Number(node.text);
  }
  if (ts.isPrefixUnaryExpression(node)) {
    const operand = evaluateFrameExpr(ts, node.operand, sceneStarts, context);
    if (node.operator === ts.SyntaxKind.MinusToken) return -operand;
    if (node.operator === ts.SyntaxKind.PlusToken) return operand;
  }
  if (ts.isBinaryExpression(node)) {
    const left = evaluateFrameExpr(ts, node.left, sceneStarts, context);
    const right = evaluateFrameExpr(ts, node.right, sceneStarts, context);
    if (node.operatorToken.kind === ts.SyntaxKind.PlusToken) return left + right;
    if (node.operatorToken.kind === ts.SyntaxKind.MinusToken) return left - right;
  }
  if (
    ts.isPropertyAccessExpression(node) &&
    ts.isIdentifier(node.expression) &&
    node.name.text === "masterStart" &&
    Object.hasOwn(sceneStarts, node.expression.text)
  ) {
    return sceneStarts[node.expression.text];
  }
  throw new Error(`${context}: unsupported atFrame AST node kind=${node.kind}`);
}

function getPropertyNameText(ts, nameNode) {
  if (ts.isIdentifier(nameNode) || ts.isStringLiteral(nameNode) || ts.isNumericLiteral(nameNode)) {
    return nameNode.text;
  }
  return null;
}

function extractScenarioSfxCues(scenarioId, filePath, built, timeline, audioAssets) {
  if (!audioAssets || typeof audioAssets !== "object") {
    throw new Error(`${scenarioId}: audio-cues.json is required to extract sfxCues`);
  }
  const req = createRequire(import.meta.url);
  const ts = req("typescript");
  const sourceText = fs.readFileSync(filePath, "utf8");
  const sourceFile = ts.createSourceFile(
    filePath,
    sourceText,
    ts.ScriptTarget.Latest,
    true,
    ts.ScriptKind.TSX,
  );

  let sfxArray = null;
  for (const stmt of sourceFile.statements) {
    if (!ts.isVariableStatement(stmt)) continue;
    for (const decl of stmt.declarationList.declarations) {
      if (
        ts.isIdentifier(decl.name) &&
        (decl.name.text.endsWith("_SFX") || decl.name.text === "AUDIO_EVENTS") &&
        decl.initializer &&
        ts.isArrayLiteralExpression(decl.initializer)
      ) {
        sfxArray = decl.initializer;
        break;
      }
    }
    if (sfxArray) break;
  }
  if (!sfxArray) {
    throw new Error(`${scenarioId}: no top-level *_SFX or AUDIO_EVENTS array found in ${filePath}`);
  }

  const sceneStarts = {};
  for (const sc of built.scenes) {
    sceneStarts[`S${sc.index}`] = sc.masterStart;
  }

  const sfxCues = [];
  for (let i = 0; i < sfxArray.elements.length; i += 1) {
    const elem = sfxArray.elements[i];
    if (!ts.isObjectLiteralExpression(elem)) {
      throw new Error(`${scenarioId}: *_SFX[${i}] must be an object literal`);
    }
    let cue;
    let atFrame;
    let volume;
    let name;
    for (const prop of elem.properties) {
      if (!ts.isPropertyAssignment(prop)) continue;
      const key = getPropertyNameText(ts, prop.name);
      if (key === "cue" && ts.isStringLiteralLike(prop.initializer)) {
        cue = prop.initializer.text;
      } else if (key === "atFrame") {
        atFrame = evaluateFrameExpr(
          ts,
          prop.initializer,
          sceneStarts,
          `${scenarioId}.SFX[${i}].atFrame`,
        );
      } else if (key === "volume") {
        volume = evaluateFrameExpr(
          ts,
          prop.initializer,
          sceneStarts,
          `${scenarioId}.SFX[${i}].volume`,
        );
      } else if (key === "name" && ts.isStringLiteralLike(prop.initializer)) {
        name = prop.initializer.text;
      }
    }
    if (typeof cue !== "string" || !Object.hasOwn(audioAssets, cue)) {
      throw new Error(`${scenarioId}: *_SFX[${i}] invalid or unknown cue '${String(cue)}'`);
    }
    if (!Number.isInteger(atFrame) || atFrame < 0 || atFrame >= built.totalFrames) {
      throw new Error(
        `${scenarioId}: *_SFX[${i}] atFrame=${String(atFrame)} out of [0, ${built.totalFrames})`,
      );
    }
    const meta = audioAssets[cue];
    const { startFrame, trimBeforeFrames } = timeline.getCueStartFrame(atFrame, meta.leadFrames30);
    const entry = {
      cue,
      file: meta.file,
      atFrame,
      startFrame,
      trimBeforeFrames,
    };
    if (volume !== undefined) entry.volume = volume;
    if (name) entry.name = name;
    sfxCues.push(entry);
  }
  if (sfxCues.length === 0) {
    throw new Error(`${scenarioId}: extracted sfxCues array is empty`);
  }
  return sfxCues;
}

function buildDumpObject() {
  const beatsRaw = JSON.parse(fs.readFileSync(BEATS_JSON_PATH, "utf8"));
  const timeline = loadTimelineModule();

  const sources = {
    "src/data/beats.json": statSource(BEATS_JSON_PATH),
    "src/lib/timeline.ts": statSource(TIMELINE_TS_PATH),
    "scripts/dump-timing.mjs": statSource(fileURLToPath(import.meta.url)),
  };

  const audioAssets = JSON.parse(fs.readFileSync(AUDIO_CUES_PATH, "utf8"));
  sources["src/data/audio-cues.json"] = statSource(AUDIO_CUES_PATH);

  const scenarios = {};
  const compositions = [];

  for (const scenarioId of timeline.SCENARIO_IDS) {
    const built = timeline.buildTimeline(scenarioId);
    const transitionKinds = timeline.getTransitionKinds(scenarioId);
    const sumSeqDur = built.scenes.reduce((acc, s) => acc + s.seqDur, 0);
    const sumTransitions = built.transitions.reduce((acc, t) => acc + t, 0);
    const durationSec = built.totalFrames / built.fps;
    const relScenarioFile = SCENARIO_FILES[scenarioId];
    if (!relScenarioFile) {
      throw new Error(`Missing scenario source path mapping for ${scenarioId}`);
    }
    const absScenarioFile = path.join(VIDEO_ROOT, relScenarioFile);
    sources[relScenarioFile] = statSource(absScenarioFile);
    const sfxCues = extractScenarioSfxCues(
      scenarioId,
      absScenarioFile,
      built,
      timeline,
      audioAssets,
    );

    scenarios[scenarioId] = {
      totalFrames: built.totalFrames,
      durationSec,
      fps: built.fps,
      beats: built.beats,
      transitions: built.transitions,
      transitionKinds,
      sumSeqDur,
      sumTransitions,
      scenes: built.scenes,
      sfxCues,
    };

    for (const aspectRatio of timeline.ASPECT_RATIOS) {
      const id = `${scenarioId}-${aspectRatio}`;
      if (id.includes("_")) {
        throw new Error(`Composition ID must use hyphens only: ${id}`);
      }
      const dims = timeline.ASPECT_DIMENSIONS[aspectRatio];
      compositions.push({
        id,
        scenarioId,
        aspectRatio,
        width: dims.width,
        height: dims.height,
        fps: built.fps,
        totalFrames: built.totalFrames,
        durationSec,
        beats: built.beats,
        transitions: built.transitions,
        transitionKinds,
        scenes: built.scenes,
        sfxCues,
      });
    }
  }

  return {
    schemaVersion: 1,
    bpm: beatsRaw.bpm,
    subdivisionBpm: beatsRaw.subdivisionBpm,
    fps: timeline.FPS,
    beatFrames: timeline.BEAT_FRAMES,
    halfBeatFrames: timeline.HALF_BEAT_FRAMES,
    sources,
    scenarios,
    compositions,
    audioAssets,
  };
}

function main() {
  const checkMode = process.argv.slice(2).includes("--check");
  const dump = buildDumpObject();
  if (checkMode) {
    if (!fs.existsSync(DUMP_OUT_PATH)) {
      console.error("STALE: missing out/timing-dump.json");
      process.exit(2);
    }
    const existing = JSON.parse(fs.readFileSync(DUMP_OUT_PATH, "utf8"));
    const dumpKeys = Object.keys(dump.sources);
    const existingKeys = Object.keys(existing.sources || {});
    const sourcesFresh =
      dumpKeys.length === existingKeys.length &&
      dumpKeys.every((k) => existing.sources?.[k]?.sha256 === dump.sources[k].sha256);
    if (
      !sourcesFresh ||
      JSON.stringify(existing.scenarios) !== JSON.stringify(dump.scenarios) ||
      JSON.stringify(existing.compositions) !== JSON.stringify(dump.compositions)
    ) {
      console.error("STALE: out/timing-dump.json differs from recomputed timeline");
      process.exit(2);
    }
    console.log(`timing-dump.json is fresh (${dump.compositions.length} compositions verified)`);
    return;
  }
  fs.mkdirSync(path.dirname(DUMP_OUT_PATH), { recursive: true });
  fs.writeFileSync(DUMP_OUT_PATH, `${JSON.stringify(dump, null, 2)}\n`, "utf8");
  console.log(
    `Wrote ${path.relative(VIDEO_ROOT, DUMP_OUT_PATH)} (${dump.compositions.length} compositions, ${Object.keys(dump.scenarios).length} scenarios)`,
  );
}

main();
