import type React from "react";
import { AbsoluteFill, interpolate, spring, useCurrentFrame, useVideoConfig } from "remotion";
import { ClaudeConnectorsModal } from "../components/apps/ClaudeConnectorsModal";
import { Cursor, type CursorWaypoint, KineticCard, Stage } from "../components/motion";
import { STORY } from "../data/story";
import type { AspectRatio } from "../lib/timeline";
import { APP_COLORS, BEAT_PALETTES, DAYLIGHT_THEME, crispSpringConfig, getSafeZoneStyle } from "../theme";

export type Beat2ConnectAiProps = {
  readonly aspect: AspectRatio;
  readonly durationInFrames: number;
  readonly tIn: number;
  readonly debugClicks?: boolean;
};

export const Beat2ConnectAi: React.FC<Beat2ConnectAiProps> = ({
  aspect,
  durationInFrames,
  tIn,
  debugClicks = false,
}) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const isWide = aspect === "16x9";
  const exitAt = 30 + tIn;

  const modalEnter = spring({
    frame: Math.max(0, frame - exitAt + 2),
    fps,
    config: crispSpringConfig,
  });
  const typedChars = interpolate(frame, [exitAt + 22, exitAt + 68], [0, STORY.store.mcpUrl.length], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
  });
  const addClickFrame = exitAt + 88;
  const buttonPressed = frame >= addClickFrame - 2 && frame <= addClickFrame + 6;
  const connectedProgress = interpolate(frame, [addClickFrame, addClickFrame + 10], [0, 1], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
  });

  const waypoints: readonly CursorWaypoint[] = isWide
    ? [
        { frame: exitAt + 14, x: 1180, y: 420 },
        { frame: exitAt + 24, x: 960, y: 590 },
        { frame: exitAt + 74, x: 1250, y: 650 },
        { frame: addClickFrame, x: 1442, y: 688 },
        { frame: durationInFrames - 10, x: 1456, y: 696 },
      ]
    : [
        { frame: exitAt + 14, x: 640, y: 680 },
        { frame: exitAt + 24, x: 480, y: 920 },
        { frame: exitAt + 74, x: 660, y: 1005 },
        { frame: addClickFrame, x: 814, y: 1030 },
        { frame: durationInFrames - 10, x: 826, y: 1038 },
      ];

  const tiltY = interpolate(modalEnter, [0, 1], [6, isWide ? 2 : 0]);
  const tiltX = interpolate(modalEnter, [0, 1], [4, 0]);

  return (
    <Stage durationInFrames={durationInFrames} bg={BEAT_PALETTES.sand.bg} scaleFrom={1.0} scaleTo={1.03}>
      <AbsoluteFill
        style={{
          ...getSafeZoneStyle(aspect),
          display: "flex",
          flexDirection: "column",
          alignItems: "center",
          justifyContent: "center",
          gap: isWide ? 24 : 30,
        }}
      >
        <div
          style={{
            display: "flex",
            alignItems: "center",
            justifyContent: "space-between",
            width: isWide ? 1180 : 816,
            paddingInline: 6,
          }}
        >
          <span style={{ fontSize: isWide ? 28 : 30, fontWeight: 800, letterSpacing: "-0.025em", color: DAYLIGHT_THEME.ink }}>
            {connectedProgress > 0.3 ? "Connected to Northline Studio" : "Paste one link into your AI"}
          </span>
          <span style={{ fontSize: 15, fontWeight: 700, color: connectedProgress > 0.3 ? "#047857" : BEAT_PALETTES.sand.accentText }}>
            {connectedProgress > 0.3 ? "Live" : "Zero setup"}
          </span>
        </div>

        <div
          style={{
            transform: `perspective(1400px) rotateY(${tiltY.toFixed(2)}deg) rotateX(${tiltX.toFixed(2)}deg) scale(${(0.95 + modalEnter * 0.05).toFixed(4)})`,
            opacity: 0.25 + modalEnter * 0.75,
          }}
        >
          <ClaudeConnectorsModal
            aspect={aspect}
            typedChars={typedChars}
            connectedProgress={connectedProgress}
            buttonPressed={buttonPressed}
          />
        </div>
      </AbsoluteFill>

      <Cursor
        waypoints={waypoints}
        clickFrames={[addClickFrame]}
        debugClicks={debugClicks}
        accentColor={APP_COLORS.claudeTerracotta}
      />

      <KineticCard
        aspect={aspect}
        bg={BEAT_PALETTES.sand.bg}
        ink={BEAT_PALETTES.sand.ink}
        accent={BEAT_PALETTES.sand.accent}
        headline={STORY.captions.beat2Headline}
        subline={STORY.captions.beat2Subline}
        exitStartFrame={exitAt}
        exitDurationFrames={12}
      />
    </Stage>
  );
};
