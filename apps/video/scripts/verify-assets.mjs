#!/usr/bin/env node
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const VIDEO_ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");

const REQUIRED_FILES = [
  "public/brand/fonts/plus-jakarta-sans-latin.woff2",
  "public/audio/tovara-bright-pop.wav",
  "public/audio/pop.wav",
  "public/audio/click.wav",
  "public/audio/approve-chime.wav",
  "public/audio/order-ding.wav",
  "public/audio/whoosh.wav",
  "public/audio/soft-step.wav",
  "src/data/audio-cues.json",
];

const issues = [];
for (const rel of REQUIRED_FILES) {
  const abs = path.join(VIDEO_ROOT, rel);
  if (!fs.existsSync(abs) || fs.statSync(abs).size <= 0) {
    issues.push(`missing or empty asset: ${rel}`);
  }
}

if (issues.length > 0) {
  console.error("Asset verification FAILED:");
  for (const issue of issues) {
    console.error(`  - ${issue}`);
  }
  process.exit(1);
}

console.log(`Verified ${REQUIRED_FILES.length} local font, audio, and cue assets.`);
