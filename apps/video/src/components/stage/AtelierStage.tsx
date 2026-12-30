import type React from "react";
import { AbsoluteFill, Img, interpolate, staticFile, useCurrentFrame, useVideoConfig } from "remotion";
import type { AspectRatio } from "../../lib/timeline";
import { FONT_FAMILY, getTheme, type ThemeMode } from "../../theme";

export type ContinuityPlate = "drop-rack" | "sprite-vault" | "none";

export type AtelierStageProps = {
  readonly aspect: AspectRatio;
  readonly themeMode: ThemeMode;
  readonly plate?: ContinuityPlate;
  readonly plateOpacity?: number;
  readonly accentTone?: "emerald" | "amber" | "danger";
};

function resolvePlatePath(plate: ContinuityPlate, aspect: AspectRatio): string | null {
  if (plate === "none") {
    return null;
  }
  if (plate === "sprite-vault") {
    return "generated/sprite-vault-network-16x9.png";
  }
  return aspect === "16x9"
    ? "generated/atelier-drop-rack-16x9.png"
    : "generated/atelier-drop-rack-9x16.png";
}

export const AtelierStage: React.FC<AtelierStageProps> = ({
  aspect,
  themeMode,
  plate = "drop-rack",
  plateOpacity,
  accentTone = "emerald",
}) => {
  const frame = useCurrentFrame();
  const { durationInFrames, width, height } = useVideoConfig();
  const theme = getTheme(themeMode);
  const maxF = Math.max(1, durationInFrames - 1);

  const platePath = resolvePlatePath(plate, aspect);
  const defaultOpacity = themeMode === "dark" ? 0.28 : 0.12;
  const resolvedOpacity = plateOpacity ?? defaultOpacity;

  const orbX = interpolate(frame, [0, maxF], [18, 82], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
  });
  const orbY = interpolate(frame, [0, maxF], [20, 74], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
  });
  const scanY = ((frame * 7) % (height + 240)) - 120;

  const primaryGlow =
    accentTone === "danger"
      ? "rgba(239, 68, 68, 0.20)"
      : accentTone === "amber"
        ? "rgba(245, 158, 11, 0.20)"
        : "rgba(16, 185, 129, 0.22)";
  const secondaryGlow =
    themeMode === "dark" ? "rgba(245, 158, 11, 0.12)" : "rgba(13, 138, 99, 0.12)";

  const gridStroke =
    themeMode === "dark" ? "rgba(246, 243, 236, 0.045)" : "rgba(20, 23, 31, 0.055)";

  return (
    <AbsoluteFill
      style={{
        backgroundColor: theme.bg,
        fontFamily: FONT_FAMILY,
        overflow: "hidden",
      }}
    >
      {platePath !== null ? (
        <AbsoluteFill
          style={{
            opacity: resolvedOpacity,
            scale: interpolate(frame, [0, maxF], [1.04, 1.11], {
              extrapolateLeft: "clamp",
              extrapolateRight: "clamp",
              output: "perceptual-scale",
            }),
            translate: interpolate(frame, [0, maxF], ["-14px 8px", "14px -8px"], {
              extrapolateLeft: "clamp",
              extrapolateRight: "clamp",
            }),
          }}
        >
          <Img
            src={staticFile(platePath)}
            style={{
              width: "100%",
              height: "100%",
              objectFit: "cover",
            }}
          />
        </AbsoluteFill>
      ) : null}

      <AbsoluteFill
        style={{
          background:
            themeMode === "dark"
              ? `radial-gradient(circle at ${orbX.toFixed(1)}% ${orbY.toFixed(1)}%, ${primaryGlow} 0%, rgba(13, 15, 20, 0.78) 54%, #0D0F14 96%)`
              : `radial-gradient(circle at ${orbX.toFixed(1)}% ${orbY.toFixed(1)}%, ${primaryGlow} 0%, rgba(246, 243, 236, 0.86) 56%, #F6F3EC 96%)`,
        }}
      />

      <AbsoluteFill
        style={{
          background: `radial-gradient(circle at ${(100 - orbX).toFixed(1)}% ${(100 - orbY * 0.7).toFixed(1)}%, ${secondaryGlow} 0%, transparent 52%)`,
        }}
      />

      <AbsoluteFill
        style={{
          backgroundImage: `linear-gradient(to right, ${gridStroke} 1px, transparent 1px), linear-gradient(to bottom, ${gridStroke} 1px, transparent 1px)`,
          backgroundSize: "72px 72px",
        }}
      />

      <div
        style={{
          position: "absolute",
          left: 0,
          top: scanY,
          width,
          height: 160,
          background:
            themeMode === "dark"
              ? "linear-gradient(180deg, transparent 0%, rgba(16, 185, 129, 0.055) 50%, transparent 100%)"
              : "linear-gradient(180deg, transparent 0%, rgba(13, 138, 99, 0.05) 50%, transparent 100%)",
          pointerEvents: "none",
        }}
      />
    </AbsoluteFill>
  );
};
