import { spawnSync } from "node:child_process";
import fs from "node:fs";
import { createRequire } from "node:module";
import path from "node:path";
import { fileURLToPath } from "node:url";

const SCRIPT_DIR = path.dirname(fileURLToPath(import.meta.url));
const VIDEO_ROOT = path.resolve(SCRIPT_DIR, "..");

export const REQUIRED_FILTERS = [
  "ebur128",
  "loudnorm",
  "blackdetect",
  "freezedetect",
  "silencedetect",
  "signalstats",
];

const OPTIONAL_FILTERS = ["tblend", "tile"];

let cachedFfmpeg = null;
let cachedFfprobe = null;

function resolveRemotionCliJs() {
  try {
    const req = createRequire(import.meta.url);
    const pkgPath = req.resolve("@remotion/cli/package.json", { paths: [VIDEO_ROOT] });
    const pkgDir = path.dirname(pkgPath);
    const pkg = JSON.parse(fs.readFileSync(pkgPath, "utf8"));
    const binEntry =
      typeof pkg.bin === "string"
        ? pkg.bin
        : pkg.bin && typeof pkg.bin.remotion === "string"
          ? pkg.bin.remotion
          : null;
    if (!binEntry) return null;
    const resolved = path.resolve(pkgDir, binEntry);
    return fs.existsSync(resolved) ? resolved : null;
  } catch {
    return null;
  }
}

function parseVersionFirstLine(cmd, prefixArgs) {
  const res = spawnSync(cmd, [...prefixArgs, "-version"], {
    cwd: VIDEO_ROOT,
    encoding: "utf8",
    shell: false,
    timeout: 10000,
  });
  if (res.error || res.status !== 0) return null;
  const text = `${res.stdout || ""}\n${res.stderr || ""}`.trim();
  const firstLine = text.split(/\r?\n/)[0];
  return firstLine ? firstLine.trim() : null;
}

function parseFilters(outputText) {
  const found = new Set();
  const re = /^\s*[A-Z.]{2,4}\s+([A-Za-z0-9_]+)\s+[A-Z|]+->[A-Z|]+/gm;
  let match = re.exec(outputText);
  while (match !== null) {
    found.add(match[1]);
    match = re.exec(outputText);
  }
  return found;
}

function probeFfmpegCandidate(candidate) {
  const res = spawnSync(candidate.cmd, [...candidate.prefixArgs, "-hide_banner", "-filters"], {
    cwd: VIDEO_ROOT,
    encoding: "utf8",
    shell: false,
    timeout: 15000,
    maxBuffer: 16 * 1024 * 1024,
  });
  if (res.error || res.status !== 0) {
    return null;
  }
  const text = `${res.stdout || ""}\n${res.stderr || ""}`;
  const found = parseFilters(text);
  const missingFilters = REQUIRED_FILTERS.filter((f) => !found.has(f));
  const optionalPresent = OPTIONAL_FILTERS.filter((f) => found.has(f));
  return {
    cmd: candidate.cmd,
    prefixArgs: candidate.prefixArgs,
    source: candidate.source,
    version: parseVersionFirstLine(candidate.cmd, candidate.prefixArgs),
    filtersVerified: missingFilters.length === 0,
    missingFilters,
    optionalFilters: optionalPresent,
  };
}

function buildCandidates(toolName) {
  const candidates = [{ cmd: toolName, prefixArgs: [], source: "system" }];
  const remotionCliJs = resolveRemotionCliJs();
  if (remotionCliJs) {
    candidates.push({
      cmd: process.execPath,
      prefixArgs: [remotionCliJs, toolName],
      source: "remotion-cli",
    });
  }
  candidates.push({
    cmd: "npx",
    prefixArgs: ["--no-install", "remotion", toolName],
    source: "remotion-npx",
  });
  return candidates;
}

export function getFfmpegBin(opts = {}) {
  if (cachedFfmpeg && !opts.refresh) return cachedFfmpeg;
  let best = null;
  for (const candidate of buildCandidates("ffmpeg")) {
    const probed = probeFfmpegCandidate(candidate);
    if (!probed) continue;
    if (probed.missingFilters.length === 0) {
      cachedFfmpeg = probed;
      return probed;
    }
    if (!best || probed.missingFilters.length < best.missingFilters.length) {
      best = probed;
    }
  }
  if (!best) {
    throw new Error("No working ffmpeg binary found.");
  }
  cachedFfmpeg = best;
  return best;
}

export function getFfprobeBin(opts = {}) {
  if (cachedFfprobe && !opts.refresh) return cachedFfprobe;
  for (const candidate of buildCandidates("ffprobe")) {
    const version = parseVersionFirstLine(candidate.cmd, candidate.prefixArgs);
    if (version !== null) {
      const resolved = {
        cmd: candidate.cmd,
        prefixArgs: candidate.prefixArgs,
        source: candidate.source,
        version,
      };
      cachedFfprobe = resolved;
      return resolved;
    }
  }
  throw new Error("No working ffprobe binary found.");
}

function executeTool(bin, args, opts = {}) {
  const encoding = opts.encoding === undefined ? "utf8" : opts.encoding;
  const result = spawnSync(bin.cmd, [...bin.prefixArgs, ...args], {
    cwd: opts.cwd ?? VIDEO_ROOT,
    encoding,
    maxBuffer: opts.maxBuffer ?? 64 * 1024 * 1024,
    input: opts.input,
    timeout: opts.timeout,
    shell: false,
  });

  const shouldThrow = opts.throwOnError !== false && opts.allowNonZero !== true;
  if (shouldThrow && (result.error || result.status !== 0)) {
    const rawErr = result.stderr;
    const stderrText = Buffer.isBuffer(rawErr)
      ? rawErr.toString("utf8")
      : typeof rawErr === "string"
        ? rawErr
        : "";
    const tail = stderrText.slice(-2000);
    const reason = result.error
      ? result.error.message
      : `exit=${result.status} signal=${result.signal}`;
    throw new Error(`[${bin.source}] ${bin.cmd} failed (${reason})\n${tail}`);
  }
  return result;
}

export function runFfmpeg(args, opts = {}) {
  const bin = getFfmpegBin({ refresh: opts.refresh });
  if (opts.requireAllFilters && bin.missingFilters.length > 0) {
    throw new Error(`ffmpeg (${bin.source}) missing filters: ${bin.missingFilters.join(", ")}`);
  }
  return executeTool(bin, args, opts);
}

export function runFfprobe(args, opts = {}) {
  const bin = getFfprobeBin({ refresh: opts.refresh });
  return executeTool(bin, args, opts);
}
