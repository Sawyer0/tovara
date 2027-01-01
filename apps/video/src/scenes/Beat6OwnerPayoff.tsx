import type React from "react";
import { AbsoluteFill, interpolate, spring, useCurrentFrame, useVideoConfig } from "remotion";
import { ClaudeMarginDigest } from "../components/apps/ClaudeMarginDigest";
import { Stage } from "../components/motion";
import { STORY } from "../data/story";
import type { AspectRatio } from "../lib/timeline";
import { BEAT_PALETTES, DAYLIGHT_THEME, crispSpringConfig, easings, getSafeZoneStyle } from "../theme";

export type Beat6OwnerPayoffProps = {
  readonly aspect: AspectRatio;
  readonly durationInFrames: number;
  readonly tIn: number;
};

export const Beat6OwnerPayoff: React.FC<Beat6OwnerPayoffProps> = ({
  aspect,
  durationInFrames,
  tIn,
}) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const isWide = aspect === "16x9";

  const enter = spring({ frame: Math.max(0, frame - tIn), fps, config: crispSpringConfig });
  const tileCountProgress = interpolate(frame, [15 + tIn, 75 + tIn], [0, 4], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
  });
  const netBarProgress = interpolate(frame, [110 + tIn, 148 + tIn], [0, 1], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
    easing: easings.outQuint,
  });

  return (
    <Stage durationInFrames={durationInFrames} bg={BEAT_PALETTES.iris.bg} scaleFrom={1.0} scaleTo={1.028}>
      <AbsoluteFill
        style={{
          ...getSafeZoneStyle(aspect),
          display: "flex",
          flexDirection: "column",
          alignItems: "center",
          justifyContent: "center",
          gap: isWide ? 24 : 26,
        }}
      >
        <div
          style={{
            padding: "10px 22px",
            borderRadius: 999,
            backgroundColor: "#FFFFFF",
            border: `1px solid ${DAYLIGHT_THEME.line}`,
            boxShadow: DAYLIGHT_THEME.shadowCard,
            fontSize: isWide ? 24 : 22,
            fontWeight: 800,
            letterSpacing: "-0.02em",
            color: DAYLIGHT_THEME.ink,
            textAlign: "center",
            maxWidth: isWide ? 1180 : 828,
          }}
        >
          {STORY.captions.beat6Bar}
        </div>

        <div
          style={{
            transform: `perspective(1400px) rotateY(${interpolate(enter, [0, 1], [5, isWide ? 1.5 : 0]).toFixed(2)}deg) scale(${(0.95 + enter * 0.05).toFixed(4)})`,
          }}
        >
          <ClaudeMarginDigest
            aspect={aspect}
            tileCountProgress={tileCountProgress}
            netBarProgress={netBarProgress}
          />
        </div>
      </AbsoluteFill>
    </Stage>
  );
};
