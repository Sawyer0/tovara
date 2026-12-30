#!/usr/bin/env node
// Render all 8 Tovara compositions + 2 silent twins via the pinned Remotion CLI.
import { spawnSync } from "node:child_process";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const here = path.dirname(fileURLToPath(import.meta.url));
const root = path.resolve(here, "..");
const outDir = path.join(root, "out");
const silentDir = path.join(outDir, "silent");
fs.mkdirSync(silentDir, { recursive: true });

const args = process.argv.slice(2);
const flag = (n) => args.includes(`--${n}`);
const onlyArg = args.find((a) => a.startsWith("--only="));
const only = onlyArg ? new Set(onlyArg.slice(7).split(",")) : null;

const SCENARIOS = [
  "DropDayFlagship",
  "TurnkeySlackAutopilot",
  "ShortZeroSecretShield",
  "ShortMarginXray",
];
const IDS = SCENARIOS.flatMap((s) => [`${s}-16x9`, `${s}-9x16`]);
const SILENT = ["DropDayFlagship-16x9", "ShortZeroSecretShield-9x16"];

const remotionBin = path.join(root, "node_modules", ".bin", "remotion");
const common = [
  "--codec=h264",
  "--crf=18",
  "--pixel-format=yuv420p",
  "--color-space=bt709",
  "--audio-codec=aac",
  "--audio-bitrate=192k",
  "--concurrency=2",
  "--log=warn",
];

function render(id, outFile, extra = []) {
  if (flag("skip-existing") && fs.existsSync(outFile) && fs.statSync(outFile).size > 0) {
    console.log(`skip ${id} -> ${path.relative(root, outFile)}`);
    return;
  }
  const t0 = Date.now();
  console.log(`render ${id} -> ${path.relative(root, outFile)}`);
  const r = spawnSync(remotionBin, ["render", id, outFile, ...common, ...extra], {
    cwd: root,
    stdio: "inherit",
  });
  if (r.status !== 0) {
    console.error(`FAILED ${id} (exit ${r.status})`);
    process.exit(r.status ?? 1);
  }
  console.log(`done ${id} in ${((Date.now() - t0) / 1000).toFixed(1)}s`);
}

for (const id of IDS) {
  if (only && !only.has(id)) continue;
  render(id, path.join(outDir, `${id}.mp4`));
}

if (!flag("no-silent")) {
  for (const id of SILENT) {
    if (only && !only.has(id)) continue;
    render(id, path.join(silentDir, `${id}-silent.mp4`), [
      "--muted",
      `--props=${JSON.stringify({ soundEnabled: false })}`,
    ]);
  }
}
