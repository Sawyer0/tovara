import type React from "react";
import { AbsoluteFill, interpolate, spring, useCurrentFrame, useVideoConfig } from "remotion";
import { GorgiasTicketView } from "../components/apps/GorgiasTicketView";
import { KineticCard, Stage } from "../components/motion";
import { STORY } from "../data/story";
import type { AspectRatio } from "../lib/timeline";
import { BEAT_PALETTES, DAYLIGHT_THEME, crispSpringConfig, easings, getSafeZoneStyle } from "../theme";

export type Beat5SupportHandoffProps = {
  readonly aspect: AspectRatio;
  readonly durationInFrames: number;
  readonly tIn: number;
};

export const Beat5SupportHandoff: React.FC<Beat5SupportHandoffProps> = ({
  aspect,
  durationInFrames,
  tIn,
}) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const isWide = aspect === "16x9";
  const exitAt = 30 + tIn;

  const uiEnter = spring({
    frame: Math.max(0, frame - exitAt + 2),
    fps,
    config: crispSpringConfig,
  });
  const stepBackProgress = interpolate(frame, [78 + tIn, 92 + tIn], [0, 1], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
    easing: easings.outQuint,
  });
  const mayaReplyProgress = interpolate(frame, [96 + tIn, 114 + tIn], [0, 1], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
    easing: easings.outQuint,
  });

  return (
    <Stage durationInFrames={durationInFrames} bg={BEAT_PALETTES.sky.bg} scaleFrom={1.0} scaleTo={1.028}>
      <AbsoluteFill
        style={{
          ...getSafeZoneStyle(aspect),
          display: "flex",
          flexDirection: "column",
          alignItems: "center",
          justifyContent: "center",
          gap: isWide ? 24 : 28,
        }}
      >
        <div
          style={{
            display: "flex",
            alignItems: "center",
            justifyContent: "space-between",
            width: isWide ? 1240 : 828,
            paddingInline: 4,
          }}
        >
          <span style={{ fontSize: isWide ? 28 : 26, fontWeight: 800, letterSpacing: "-0.025em", color: DAYLIGHT_THEME.ink }}>
            {stepBackProgress > 0.35 ? "Maya takes over. Zero double replies." : "Gorgias inbox synced live"}
          </span>
          <span style={{ fontSize: 15, fontWeight: 700, color: BEAT_PALETTES.sky.accentText }}>
            {stepBackProgress > 0.35 ? "Stepped back" : "Watching"}
          </span>
        </div>

        <div
          style={{
            transform: `perspective(1400px) rotateY(${interpolate(uiEnter, [0, 1], [-5, isWide ? -1.5 : 0]).toFixed(2)}deg) scale(${(0.95 + uiEnter * 0.05).toFixed(4)})`,
            opacity: 0.25 + uiEnter * 0.75,
          }}
        >
          <GorgiasTicketView
            aspect={aspect}
            stepBackProgress={stepBackProgress}
            mayaReplyProgress={mayaReplyProgress}
          />
        </div>
      </AbsoluteFill>

      <KineticCard
        aspect={aspect}
        bg={BEAT_PALETTES.sky.bg}
        ink={BEAT_PALETTES.sky.ink}
        accent={BEAT_PALETTES.sky.accent}
        headline={STORY.captions.beat5Headline}
        subline={STORY.captions.beat5Subline}
        exitStartFrame={exitAt}
        exitDurationFrames={12}
      />
    </Stage>
  );
};
