import type React from "react";
import { AbsoluteFill, interpolate, spring, useCurrentFrame, useVideoConfig } from "remotion";
import { ShopifyProductAdmin, SlackApproveCard } from "../components/apps";
import { Cursor, type CursorWaypoint, Stage } from "../components/motion";
import { STORY } from "../data/story";
import type { AspectRatio } from "../lib/timeline";
import { APP_COLORS, BEAT_PALETTES, DAYLIGHT_THEME, crispSpringConfig, easings, getSafeZoneStyle } from "../theme";

export type Beat3ShopifySlackProps = {
  readonly aspect: AspectRatio;
  readonly durationInFrames: number;
  readonly tIn: number;
  readonly debugClicks?: boolean;
};

export const Beat3ShopifySlack: React.FC<Beat3ShopifySlackProps> = ({
  aspect,
  durationInFrames,
  tIn,
  debugClicks = false,
}) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const isWide = aspect === "16x9";

  const chartRevealProgress = interpolate(frame, [8 + tIn, 55 + tIn], [0, 1], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
    easing: easings.outQuint,
  });
  const slackSlide = interpolate(frame, [90 + tIn, 102 + tIn], [0, 1], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
    easing: easings.outQuint,
  });
  const shopifyShift = spring({
    frame: Math.max(0, frame - (90 + tIn)),
    fps,
    config: crispSpringConfig,
  });
  const clickFrame = 136 + tIn;
  const buttonPressed = frame >= clickFrame - 2 && frame <= clickFrame + 6;
  const approvedProgress = interpolate(frame, [clickFrame, clickFrame + 10], [0, 1], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
  });

  const waypoints: readonly CursorWaypoint[] = isWide
    ? [
        { frame: 112 + tIn, x: 1160, y: 740 },
        { frame: clickFrame, x: 1388, y: 924 },
        { frame: durationInFrames - 8, x: 1404, y: 932 },
      ]
    : [
        { frame: 112 + tIn, x: 520, y: 1180 },
        { frame: clickFrame, x: 232, y: 1418 },
        { frame: durationInFrames - 8, x: 248, y: 1424 },
      ];

  return (
    <Stage durationInFrames={durationInFrames} bg={BEAT_PALETTES.mint.bg} scaleFrom={1.0} scaleTo={1.028}>
      <AbsoluteFill
        style={{
          ...getSafeZoneStyle(aspect),
          display: "flex",
          flexDirection: "column",
          alignItems: "center",
          justifyContent: "flex-start",
          gap: isWide ? 24 : 26,
          paddingTop: isWide ? 18 : 28,
        }}
      >
        <div
          style={{
            display: "flex",
            alignItems: "center",
            justifyContent: "center",
            padding: "10px 22px",
            borderRadius: 999,
            backgroundColor: "#FFFFFF",
            border: `1px solid ${DAYLIGHT_THEME.line}`,
            boxShadow: DAYLIGHT_THEME.shadowCard,
            fontSize: isWide ? 24 : 24,
            fontWeight: 800,
            letterSpacing: "-0.02em",
            color: DAYLIGHT_THEME.ink,
            textAlign: "center",
          }}
        >
          {STORY.captions.beat3Bar}
        </div>

        <div
          style={{
            position: "relative",
            width: "100%",
            flex: 1,
            display: "flex",
            alignItems: isWide ? "center" : "flex-start",
            justifyContent: "center",
          }}
        >
          <div
            style={{
              transform: isWide
                ? `translate3d(${(-shopifyShift * 140).toFixed(1)}px, 0, 0) scale(${(1 - shopifyShift * 0.05).toFixed(4)})`
                : `translate3d(0, ${(-shopifyShift * 24).toFixed(1)}px, 0)`,
              transformOrigin: "center center",
            }}
          >
            <ShopifyProductAdmin aspect={aspect} chartRevealProgress={chartRevealProgress} />
          </div>

          {slackSlide > 0.01 ? (
            <div
              style={{
                position: "absolute",
                right: isWide ? 28 : "auto",
                left: isWide ? "auto" : "50%",
                bottom: isWide ? 22 : 12,
                transform: isWide
                  ? `translate3d(${((1 - slackSlide) * 140).toFixed(1)}px, 0, 0)`
                  : `translate3d(-50%, ${((1 - slackSlide) * 160).toFixed(1)}px, 0)`,
                opacity: Math.min(1, slackSlide * 1.25),
              }}
            >
              <SlackApproveCard
                aspect={aspect}
                approvedProgress={approvedProgress}
                buttonPressed={buttonPressed}
              />
            </div>
          ) : null}
        </div>
      </AbsoluteFill>

      <Cursor
        waypoints={waypoints}
        clickFrames={[clickFrame]}
        debugClicks={debugClicks}
        accentColor={APP_COLORS.slackGreen}
      />
    </Stage>
  );
};
