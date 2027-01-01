import type React from "react";
import { AbsoluteFill, interpolate, spring, useCurrentFrame, useVideoConfig } from "remotion";
import { InstagramFeedSheet } from "../components/apps/InstagramFeedSheet";
import { CheckCircleIcon } from "../components/apps/ChromeIcons";
import { Cursor, type CursorWaypoint, Stage } from "../components/motion";
import { STORY } from "../data/story";
import type { AspectRatio } from "../lib/timeline";
import { BEAT_PALETTES, DAYLIGHT_THEME, crispSpringConfig, easings, getSafeZoneStyle } from "../theme";

export type Beat4LiveReplySaleProps = {
  readonly aspect: AspectRatio;
  readonly durationInFrames: number;
  readonly tIn: number;
  readonly debugClicks?: boolean;
};

const PROOF_ROWS = [
  "Size L: 61 cm chest",
  "7 left in live stock",
  "Direct checkout link",
] as const;

export const Beat4LiveReplySale: React.FC<Beat4LiveReplySaleProps> = ({
  aspect,
  durationInFrames,
  tIn,
  debugClicks = false,
}) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const isWide = aspect === "16x9";

  const replyProgress = spring({
    frame: Math.max(0, frame - (18 + tIn)),
    fps,
    config: crispSpringConfig,
  });
  const clickFrame = 105 + tIn;
  const pillPressed = frame >= clickFrame - 2 && frame <= clickFrame + 6;
  const orderToastProgress = interpolate(frame, [112 + tIn, 128 + tIn], [0, 1], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
    easing: easings.outQuint,
  });
  const tiltY = interpolate(replyProgress, [0, 1], [6, isWide ? -3 : 0]);

  const waypoints: readonly CursorWaypoint[] = isWide
    ? [
        { frame: 74 + tIn, x: 1180, y: 740 },
        { frame: clickFrame, x: 1434, y: 866 },
        { frame: durationInFrames - 8, x: 1448, y: 874 },
      ]
    : [
        { frame: 74 + tIn, x: 460, y: 1090 },
        { frame: clickFrame, x: 364, y: 1244 },
        { frame: durationInFrames - 8, x: 378, y: 1252 },
      ];

  return (
    <Stage durationInFrames={durationInFrames} bg={BEAT_PALETTES.mint.bg} scaleFrom={1.0} scaleTo={1.028}>
      <AbsoluteFill
        style={{
          ...getSafeZoneStyle(aspect),
          display: "flex",
          flexDirection: "column",
          alignItems: "center",
          gap: isWide ? 22 : 24,
          paddingTop: isWide ? 16 : 24,
        }}
      >
        <div
          style={{
            padding: "10px 22px",
            borderRadius: 999,
            backgroundColor: "#FFFFFF",
            border: `1px solid ${DAYLIGHT_THEME.line}`,
            boxShadow: DAYLIGHT_THEME.shadowCard,
            fontSize: 24,
            fontWeight: 800,
            letterSpacing: "-0.02em",
            color: DAYLIGHT_THEME.ink,
            textAlign: "center",
          }}
        >
          {STORY.captions.beat4Bar}
        </div>

        <div
          style={{
            flex: 1,
            width: "100%",
            display: "flex",
            flexDirection: isWide ? "row" : "column",
            alignItems: "center",
            justifyContent: isWide ? "space-between" : "center",
            paddingInline: isWide ? 72 : 0,
            boxSizing: "border-box",
          }}
        >
          {isWide ? (
            <div style={{ maxWidth: 560, display: "flex", flexDirection: "column", gap: 22 }}>
              <div style={{ fontSize: 58, fontWeight: 800, lineHeight: 1.02, letterSpacing: "-0.035em", color: DAYLIGHT_THEME.ink }}>
                Answered in 2 seconds.
                <br />
                Paid in one tap.
              </div>
              <div style={{ display: "flex", flexDirection: "column", gap: 14 }}>
                {PROOF_ROWS.map((row) => (
                  <div
                    key={row}
                    style={{
                      display: "flex",
                      alignItems: "center",
                      gap: 12,
                      padding: "14px 18px",
                      borderRadius: 14,
                      backgroundColor: "#FFFFFF",
                      border: `1px solid ${DAYLIGHT_THEME.line}`,
                      fontSize: 21,
                      fontWeight: 700,
                      color: DAYLIGHT_THEME.ink,
                      boxShadow: DAYLIGHT_THEME.shadowCard,
                    }}
                  >
                    <CheckCircleIcon size={22} color="#059669" />
                    <span>{row}</span>
                  </div>
                ))}
              </div>
              {orderToastProgress > 0.2 ? (
                <div
                  style={{
                    fontSize: 26,
                    fontWeight: 800,
                    color: "#047857",
                    fontVariantNumeric: "tabular-nums",
                    opacity: orderToastProgress,
                  }}
                >
                  Order {STORY.store.orderNumber} paid · {STORY.store.price}
                </div>
              ) : null}
            </div>
          ) : null}

          <div style={{ transform: `perspective(1400px) rotateY(${tiltY.toFixed(2)}deg)` }}>
            <InstagramFeedSheet
              aspect={aspect}
              mode="reply"
              sheetProgress={1}
              commentCountReveal={3}
              commentLiveCount={400}
              replyProgress={replyProgress}
              pillPressed={pillPressed}
              orderToastProgress={orderToastProgress}
            />
          </div>
        </div>
      </AbsoluteFill>

      <Cursor
        waypoints={waypoints}
        clickFrames={[clickFrame]}
        debugClicks={debugClicks}
        accentColor="#059669"
      />
    </Stage>
  );
};
