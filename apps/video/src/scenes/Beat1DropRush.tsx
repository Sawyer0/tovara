import type React from "react";
import { AbsoluteFill, interpolate, spring, useCurrentFrame, useVideoConfig } from "remotion";
import { InstagramFeedSheet } from "../components/apps/InstagramFeedSheet";
import { KineticCard, Stage, ThreeBurstAccent } from "../components/motion";
import { STORY } from "../data/story";
import type { AspectRatio } from "../lib/timeline";
import { BEAT_PALETTES, DAYLIGHT_THEME, crispSpringConfig, easings, getSafeZoneStyle } from "../theme";

export type Beat1DropRushProps = {
  readonly aspect: AspectRatio;
  readonly durationInFrames: number;
};

export const Beat1DropRush: React.FC<Beat1DropRushProps> = ({ aspect, durationInFrames }) => {
  const frame = useCurrentFrame();
  const { fps, width, height } = useVideoConfig();
  const isWide = aspect === "16x9";

  const uiEnter = spring({
    frame: Math.max(0, frame - 28),
    fps,
    config: crispSpringConfig,
  });
  const sheetProgress = interpolate(frame, [46, 68], [0, 1], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
    easing: easings.outQuint,
  });
  const commentCountReveal = interpolate(frame, [62, 118], [0, 3], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
  });
  const tiltY = interpolate(uiEnter, [0, 1], [-10, isWide ? -4 : 0]);
  const tiltX = interpolate(uiEnter, [0, 1], [6, 1]);
  const liveCommentNum = Math.round(
    interpolate(frame, [46, 136], [128, 400], { extrapolateLeft: "clamp", extrapolateRight: "clamp" }),
  );

  return (
    <Stage durationInFrames={durationInFrames} bg={DAYLIGHT_THEME.paper} scaleFrom={1.0} scaleTo={1.03}>
      <AbsoluteFill
        style={{
          ...getSafeZoneStyle(aspect),
          display: "flex",
          flexDirection: isWide ? "row" : "column",
          alignItems: "center",
          justifyContent: isWide ? "space-between" : "center",
          gap: isWide ? 60 : 28,
          paddingInline: isWide ? 56 : 0,
        }}
      >
        {isWide ? (
          <div style={{ maxWidth: 640, display: "flex", flexDirection: "column", gap: 20 }}>
            <div style={{ display: "inline-flex", alignSelf: "flex-start", padding: "7px 14px", borderRadius: 999, backgroundColor: BEAT_PALETTES.coral.bg, color: BEAT_PALETTES.coral.accentText, fontSize: 16, fontWeight: 800 }}>
              10:00 AM · {STORY.store.dropLabel}
            </div>
            <div style={{ fontSize: 112, fontWeight: 800, lineHeight: 0.94, letterSpacing: "-0.045em", color: DAYLIGHT_THEME.ink, fontVariantNumeric: "tabular-nums" }}>
              {liveCommentNum}
            </div>
            <div style={{ fontSize: 44, fontWeight: 800, lineHeight: 1.06, letterSpacing: "-0.03em", color: DAYLIGHT_THEME.ink }}>
              sizing comments in 60 seconds.
            </div>
            <div style={{ fontSize: 24, fontWeight: 600, color: DAYLIGHT_THEME.inkMuted }}>
              {STORY.captions.beat1Subline}
            </div>
          </div>
        ) : (
          <div style={{ textAlign: "center", display: "flex", flexDirection: "column", gap: 6 }}>
            <div style={{ fontSize: 38, fontWeight: 800, letterSpacing: "-0.03em", color: DAYLIGHT_THEME.ink, fontVariantNumeric: "tabular-nums" }}>
              {liveCommentNum} sizing comments
            </div>
            <div style={{ fontSize: 22, fontWeight: 600, color: BEAT_PALETTES.coral.accentText }}>
              {STORY.captions.beat1Subline}
            </div>
          </div>
        )}

        <div
          style={{
            transform: `perspective(1400px) rotateY(${tiltY.toFixed(2)}deg) rotateX(${tiltX.toFixed(2)}deg) translate3d(0, ${((1 - uiEnter) * 44).toFixed(1)}px, 0)`,
            transformOrigin: "center center",
          }}
        >
          <InstagramFeedSheet
            aspect={aspect}
            mode="rush"
            sheetProgress={sheetProgress}
            commentCountReveal={commentCountReveal}
            commentLiveCount={liveCommentNum}
          />
        </div>
      </AbsoluteFill>

      <KineticCard
        aspect={aspect}
        bg={BEAT_PALETTES.coral.bg}
        ink={BEAT_PALETTES.coral.ink}
        accent={BEAT_PALETTES.coral.accentText}
        headline={STORY.captions.beat1Headline}
        subline={STORY.captions.beat1Subline}
        exitStartFrame={30}
        exitDurationFrames={12}
        bgOverlay={<ThreeBurstAccent width={width} height={height} durationInFrames={42} />}
      />
    </Stage>
  );
};
