import type React from "react";
import { Easing } from "remotion";
import type { AspectRatio } from "./lib/timeline";

export type ThemeMode = "dark" | "light";

export type AtelierPalette = {
  readonly mode: ThemeMode;
  readonly bg: string;
  readonly surface: string;
  readonly surfaceSubtle: string;
  readonly line: string;
  readonly ink: string;
  readonly inkMuted: string;
  readonly accent: string;
  readonly accentSoft: string;
  readonly statusWarn: string;
  readonly statusWarnSoft: string;
  readonly statusDanger: string;
  readonly statusDangerSoft: string;
  readonly codeBg: string;
  readonly shadow: string;
};

export const DARK_THEME: AtelierPalette = {
  mode: "dark",
  bg: "#0D0F14",
  surface: "#151922",
  surfaceSubtle: "#1E2431",
  line: "#2B3345",
  ink: "#F6F3EC",
  inkMuted: "#A3ACB9",
  accent: "#10B981",
  accentSoft: "#102A22",
  statusWarn: "#F59E0B",
  statusWarnSoft: "#2B1F0E",
  statusDanger: "#EF4444",
  statusDangerSoft: "#2C1418",
  codeBg: "#0A0C10",
  shadow: "0 22px 54px rgba(4, 6, 10, 0.56)",
};

export const LIGHT_THEME: AtelierPalette = {
  mode: "light",
  bg: "#F6F3EC",
  surface: "#FFFFFF",
  surfaceSubtle: "#ECE7DC",
  line: "#DDD6C7",
  ink: "#14171F",
  inkMuted: "#5A6272",
  accent: "#0D8A63",
  accentSoft: "#E3F5EE",
  statusWarn: "#B45309",
  statusWarnSoft: "#FEF3C7",
  statusDanger: "#B91C1C",
  statusDangerSoft: "#FEE2E2",
  codeBg: "#EFECE4",
  shadow: "0 18px 44px rgba(20, 23, 31, 0.12)",
};

export function getTheme(mode: ThemeMode): AtelierPalette {
  return mode === "light" ? LIGHT_THEME : DARK_THEME;
}

export const FONT_FAMILY =
  '"Plus Jakarta Sans", -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif';

export const MONO_FONT_FAMILY =
  '"JetBrains Mono", "SFMono-Regular", ui-monospace, Menlo, Consolas, monospace';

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
  editorial: Easing.bezier(0.33, 0, 0.2, 1),
  snappy: Easing.bezier(0.2, 0.9, 0.25, 1),
} as const;

export const settleSpringConfig = {
  damping: 200,
  stiffness: 160,
  mass: 1,
} as const;

function channelLuminance(hexPair: string): number {
  const srgb = Number.parseInt(hexPair, 16) / 255;
  return srgb <= 0.03928 ? srgb / 12.92 : ((srgb + 0.055) / 1.055) ** 2.4;
}

export function relativeLuminance(hex: string): number {
  const clean = hex.replace("#", "").trim();
  if (clean.length !== 6) {
    throw new ValueErrorHex(hex);
  }
  const r = channelLuminance(clean.slice(0, 2));
  const g = channelLuminance(clean.slice(2, 4));
  const b = channelLuminance(clean.slice(4, 6));
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}

class ValueErrorHex extends Error {
  constructor(hex: string) {
    super(`Expected 6-digit hex color, received ${hex}`);
  }
}

export function contrastRatio(foregroundHex: string, backgroundHex: string): number {
  const lumA = relativeLuminance(foregroundHex);
  const lumB = relativeLuminance(backgroundHex);
  const lighter = Math.max(lumA, lumB);
  const darker = Math.min(lumA, lumB);
  return Number(((lighter + 0.05) / (darker + 0.05)).toFixed(2));
}
