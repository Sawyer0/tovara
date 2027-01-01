import type React from "react";
import { AbsoluteFill, interpolate, spring, useCurrentFrame, useVideoConfig } from "remotion";
import type { AspectRatio } from "../../lib/timeline";
import { crispSpringConfig, easings, getSafeZoneStyle } from "../../theme";

export type KineticCardProps = {
  readonly aspect: AspectRatio;
  readonly bg: string;
  readonly ink: string;
  readonly accent: string;
  readonly headline: string;
  readonly subline?: string;
  readonly exitStartFrame: number;
  readonly exitDurationFrames?: number;
  readonly zIndex?: number;
  readonly bgOverlay?: React.ReactNode;
  readonly children?: React.ReactNode;
};

export const KineticCard: React.FC<KineticCardProps> = ({
  aspect,
  bg,
  ink,
  accent,
  headline,
  subline,
  exitStartFrame,
  exitDurationFrames = 18,
  zIndex = 20,
  bgOverlay,
  children,
}) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();

  const exitProgress = interpolate(
    frame,
    [exitStartFrame, exitStartFrame + exitDurationFrames],
    [0, 1],
    {
      extrapolateLeft: "clamp",
      extrapolateRight: "clamp",
      easing: easings.inOutCubic,
    },
  );

  if (exitProgress >= 1) {
    return null;
  }

  const headEnter = spring({
    frame,
    fps,
    config: crispSpringConfig,
  });
  const subEnter = spring({
    frame: Math.max(0, frame - 4),
    fps,
    config: crispSpringConfig,
  });

  const headSize = aspect === "16x9" ? 96 : 74;
  const subSize = aspect === "16x9" ? 36 : 30;
  const headOpacity = 0.78 + headEnter * 0.22;
  const subOpacity = 0.65 + subEnter * 0.35;
  const barWidth = interpolate(headEnter, [0, 1], [aspect === "16x9" ? 56 : 42, aspect === "16x9" ? 112 : 84]);
  const slideY = interpolate(exitProgress, [0, 1], [0, -58]);
  const cardOpacity = interpolate(exitProgress, [0.1, 0.92], [1, 0], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
  });

  return (
    <AbsoluteFill
      style={{
        backgroundColor: bg,
        zIndex,
        opacity: cardOpacity,
        transform: `translate3d(0, ${slideY.toFixed(2)}%, 0)`,
        boxShadow: "0 24px 64px rgba(17, 19, 24, 0.10)",
      }}
    >
      {bgOverlay}
      <div
        style={{
          ...getSafeZoneStyle(aspect),
          display: "flex",
          flexDirection: "column",
          justifyContent: "center",
          alignItems: "center",
          textAlign: "center",
          gap: aspect === "16x9" ? 28 : 22,
          paddingInline: aspect === "16x9" ? 80 : 28,
        }}
      >
        <div
          style={{
            width: barWidth,
            height: 8,
            borderRadius: 999,
            backgroundColor: accent,
            opacity: headOpacity,
          }}
        />
        <h1
          style={{
            margin: 0,
            maxWidth: aspect === "16x9" ? 1320 : 800,
            fontSize: headSize,
            fontWeight: 800,
            lineHeight: 1.02,
            letterSpacing: "-0.04em",
            color: ink,
            transform: `translate3d(0, ${((1 - headEnter) * 14).toFixed(1)}px, 0) scale(${(0.97 + headEnter * 0.03).toFixed(4)})`,
            opacity: headOpacity,
          }}
        >
          {headline}
        </h1>
        {subline ? (
          <p
            style={{
              margin: 0,
              maxWidth: aspect === "16x9" ? 980 : 720,
              fontSize: subSize,
              fontWeight: 600,
              lineHeight: 1.24,
              letterSpacing: "-0.02em",
              color: accent,
              transform: `translate3d(0, ${((1 - subEnter) * 14).toFixed(1)}px, 0)`,
              opacity: subOpacity,
            }}
          >
            {subline}
          </p>
        ) : null}
        {children}
      </div>
    </AbsoluteFill>
  );
};
