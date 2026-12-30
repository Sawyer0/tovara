#!/usr/bin/env node
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const VIDEO_ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");

const REQUIRED_PNGS = [
  { rel: "public/brand/mascot/tovi-tailor.png", width: 1024, height: 1024 },
  { rel: "public/brand/mascot/tovi-alert.png", width: 1024, height: 1024 },
  { rel: "public/generated/atelier-drop-rack-16x9.png", width: 1344, height: 756 },
  { rel: "public/generated/atelier-drop-rack-9x16.png", width: 756, height: 1344 },
  { rel: "public/generated/sprite-vault-network-16x9.png", width: 1344, height: 756 },
];

const REQUIRED_FILES = [
  "public/brand/fonts/plus-jakarta-sans-latin.woff2",
  "public/audio/tovi-drop-pulse.wav",
  "public/audio/click.wav",
  "public/audio/pop.wav",
  "public/audio/whoosh.wav",
  "public/audio/switch.wav",
  "public/audio/page-turn.wav",
  "public/audio/calm-chime.wav",
  "public/audio/soft-swell.wav",
  "src/data/audio-cues.json",
];

function readPngDims(filePath) {
  const buf = fs.readFileSync(filePath);
  const sig = Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]);
  if (buf.length < 24 || !buf.subarray(0, 8).equals(sig)) {
    throw new Error(`${filePath}: invalid PNG signature`);
  }
  const width = buf.readUInt32BE(16);
  const height = buf.readUInt32BE(20);
  const colorType = buf.readUInt8(25);
  return { width, height, colorType, bytes: buf.length };
}

const issues = [];

for (const item of REQUIRED_PNGS) {
  const abs = path.join(VIDEO_ROOT, item.rel);
  if (!fs.existsSync(abs)) {
    issues.push(`missing PNG: ${item.rel}`);
    continue;
  }
  const info = readPngDims(abs);
  if (info.width !== item.width || info.height !== item.height) {
    issues.push(
      `${item.rel}: expected ${item.width}x${item.height}, got ${info.width}x${info.height}`,
    );
  }
  if (info.colorType !== 2 && info.colorType !== 6) {
    issues.push(`${item.rel}: expected RGB/RGBA PNG colorType (2 or 6), got ${info.colorType}`);
  }
}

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

console.log(
  `Verified ${REQUIRED_PNGS.length} PNG plates/mascots and ${REQUIRED_FILES.length} local font/audio assets.`,
);
