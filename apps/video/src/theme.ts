import type React from "react";
import { Easing } from "remotion";
import type { AspectRatio } from "./lib/timeline";

export const DAYLIGHT_THEME = {
  bg: "#FFFFFF",
  paper: "#FAF8F4",
  surface: "#FFFFFF",
  surfaceSubtle: "#F3F0E9",
  stone: "#EAE5DB",
  line: "#E4E0D6",
  lineStrong: "#D1CCC0",
  ink: "#111318",
  inkMuted: "#555B66",
  inkSubtle: "#6E7480",
  accent: "#059669",
  accentText: "#047857",
  accentSoft: "#ECFDF5",
  warn: "#B45309",
  warnSoft: "#FEF3C7",
  danger: "#B91C1C",
  dangerSoft: "#FEE2E2",
  shadowWindow:
    "0 30px 70px rgba(17, 19, 24, 0.14), 0 8px 20px rgba(17, 19, 24, 0.06), 0 0 0 1px rgba(17, 19, 24, 0.06)",
  shadowCard:
    "0 12px 32px rgba(17, 19, 24, 0.08), 0 2px 6px rgba(17, 19, 24, 0.04)",
  shadowFloat: "0 20px 44px rgba(17, 19, 24, 0.16)",
} as const;

export const BEAT_PALETTES = {
  coral: { bg: "#FFF1F2", ink: "#111318", accent: "#E11D48", accentText: "#BE123C" },
  sand: { bg: "#F5F4EF", ink: "#111318", accent: "#D97757", accentText: "#B45032" },
  mint: { bg: "#ECFDF5", ink: "#111318", accent: "#008060", accentText: "#00684E" },
  sky: { bg: "#EFF6FF", ink: "#111318", accent: "#2563EB", accentText: "#1D4ED8" },
  iris: { bg: "#F5F3FF", ink: "#111318", accent: "#4F46E5", accentText: "#4338CA" },
  white: { bg: "#FFFFFF", ink: "#111318", accent: "#059669", accentText: "#047857" },
} as const;

export const APP_COLORS = {
  shopifyNav: "#1A1A1A",
  shopifyBg: "#F6F6F7",
  shopifyGreen: "#008060",
  slackPurple: "#4A154B",
  slackGreen: "#007A5A",
  claudeTerracotta: "#D97757",
  claudeBg: "#FAF9F5",
  claudeSidebar: "#F0EFEA",
  gorgiasBlue: "#1F5EFF",
  gorgiasNote: "#FEF9C3",
  gorgiasNoteLine: "#FDE047",
  igHeart: "#FF3040",
} as const;

export const FONT_FAMILY =
  '"Plus Jakarta Sans", -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif';

export const MONO_FONT_FAMILY =
  '"SFMono-Regular", ui-monospace, "Cascadia Mono", Menlo, Consolas, monospace';

export const SAFE_ZONE_16X9 = {
  x: [120, 1800] as const,
  y: [96, 984] as const,
};

export const SAFE_ZONE_9X16 = {
  x: [72, 936] as const,
  y: [220, 1470] as const,
};

export function getSafeZoneBounds(aspect: AspectRatio): {
  readonly left: number;
  readonly top: number;
  readonly width: number;
  readonly height: number;
} {
  const zone = aspect === "16x9" ? SAFE_ZONE_16X9 : SAFE_ZONE_9X16;
  return {
    left: zone.x[0],
    top: zone.y[0],
    width: zone.x[1] - zone.x[0],
    height: zone.y[1] - zone.y[0],
  };
}

export function getSafeZoneStyle(aspect: AspectRatio): React.CSSProperties {
  const box = getSafeZoneBounds(aspect);
  return {
    position: "absolute",
    left: box.left,
    top: box.top,
    width: box.width,
    height: box.height,
    boxSizing: "border-box",
  };
}

export const easings = {
  outExpo: Easing.bezier(0.16, 1, 0.3, 1),
  outQuint: Easing.bezier(0.23, 1, 0.32, 1),
  inOutCubic: Easing.bezier(0.65, 0, 0.35, 1),
  snappy: Easing.bezier(0.2, 0.9, 0.25, 1),
} as const;

export const settleSpringConfig = {
  damping: 26,
  stiffness: 220,
  mass: 0.9,
} as const;

export const crispSpringConfig = {
  damping: 30,
  stiffness: 320,
  mass: 0.85,
} as const;

function channelLuminance(hexPair: string): number {
  const srgb = Number.parseInt(hexPair, 16) / 255;
  return srgb <= 0.03928 ? srgb / 12.92 : ((srgb + 0.055) / 1.055) ** 2.4;
}

export function relativeLuminance(hex: string): number {
  const clean = hex.replace("#", "").trim();
  if (clean.length !== 6) {
    throw new Error(`Expected 6-digit hex color, received ${hex}`);
  }
  const r = channelLuminance(clean.slice(0, 2));
  const g = channelLuminance(clean.slice(2, 4));
  const b = channelLuminance(clean.slice(4, 6));
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}

export function contrastRatio(foregroundHex: string, backgroundHex: string): number {
  const lumA = relativeLuminance(foregroundHex);
  const lumB = relativeLuminance(backgroundHex);
  const lighter = Math.max(lumA, lumB);
  const darker = Math.min(lumA, lumB);
  return Number(((lighter + 0.05) / (darker + 0.05)).toFixed(2));
}
