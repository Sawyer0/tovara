import type React from "react";
import { AbsoluteFill, interpolate, spring, useCurrentFrame, useVideoConfig } from "remotion";
import { ToolLogoByName } from "../components/apps/AppIcons";
import { ModelLogosStrip } from "../components/apps/ModelLogosStrip";
import { Stage, ThreeResolveAccent } from "../components/motion";
import { STORY } from "../data/story";
import type { AspectRatio } from "../lib/timeline";
import type { VideoProps } from "../schema";
import { BEAT_PALETTES, DAYLIGHT_THEME, MONO_FONT_FAMILY, crispSpringConfig, easings } from "../theme";

export type Beat7EndCardProps = {
  readonly aspect: AspectRatio;
  readonly durationInFrames: number;
  readonly tIn: number;
  readonly props: VideoProps;
};

export const Beat7EndCard: React.FC<Beat7EndCardProps> = ({
  aspect,
  durationInFrames,
  tIn,
  props,
}) => {
  const frame = useCurrentFrame();
  const { fps, width, height } = useVideoConfig();
  const isWide = aspect === "16x9";
  const settleFrame = 90 + tIn;

  const chipPull = interpolate(frame, [tIn, 48 + tIn], [0, 1], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
    easing: easings.outQuint,
  });
  const chipOpacity = interpolate(frame, [0, 12 + tIn, 34 + tIn, 50 + tIn], [0, 1, 0.9, 0], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
  });
  const brandEnter = spring({
    frame: Math.max(0, frame - (38 + tIn)),
    fps,
    config: crispSpringConfig,
  });
  const subEnter = spring({
    frame: Math.max(0, frame - (54 + tIn)),
    fps,
    config: crispSpringConfig,
  });

  const radiusX = isWide ? 470 : 310;
  const radiusY = isWide ? 245 : 320;

  return (
    <Stage
      durationInFrames={settleFrame}
      bg={BEAT_PALETTES.white.bg}
      scaleFrom={1.0}
      scaleTo={1.02}
    >
      <ThreeResolveAccent width={width} height={height} durationInFrames={settleFrame} />

      <AbsoluteFill style={{ alignItems: "center", justifyContent: "center" }}>
        {chipOpacity > 0.01
          ? STORY.tools.map((tool, i) => {
              const angle = (i / STORY.tools.length) * Math.PI * 2 - Math.PI / 2;
              const dist = 1 - chipPull * 0.42;
              const x = Math.cos(angle) * radiusX * dist;
              const y = Math.sin(angle) * radiusY * dist;
              return (
                <div
                  key={tool}
                  style={{
                    position: "absolute",
                    transform: `translate3d(${x.toFixed(1)}px, ${y.toFixed(1)}px, 0) scale(${(1 - chipPull * 0.35).toFixed(3)})`,
                    opacity: chipOpacity,
                    display: "flex",
                    alignItems: "center",
                    gap: 8,
                    padding: "10px 16px",
                    borderRadius: 999,
                    backgroundColor: "#FFFFFF",
                    border: `1px solid ${DAYLIGHT_THEME.line}`,
                    boxShadow: DAYLIGHT_THEME.shadowCard,
                    fontSize: 16,
                    fontWeight: 700,
                    color: DAYLIGHT_THEME.ink,
                  }}
                >
                  <ToolLogoByName name={tool} size={20} />
                  <span>{tool}</span>
                </div>
              );
            })
          : null}

        <div
          style={{
            display: "flex",
            flexDirection: "column",
            alignItems: "center",
            textAlign: "center",
            gap: isWide ? 22 : 24,
            paddingInline: 48,
            maxWidth: isWide ? 1160 : 820,
            zIndex: 4,
          }}
        >
          <div
            style={{
              fontSize: isWide ? 132 : 108,
              fontWeight: 800,
              lineHeight: 0.95,
              letterSpacing: "-0.05em",
              color: DAYLIGHT_THEME.ink,
              opacity: brandEnter,
              transform: `scale(${(0.9 + brandEnter * 0.1).toFixed(4)})`,
            }}
          >
            tovara<span style={{ color: DAYLIGHT_THEME.accent }}>.</span>
          </div>

          <div
            style={{
              fontSize: isWide ? 34 : 30,
              fontWeight: 700,
              lineHeight: 1.2,
              letterSpacing: "-0.025em",
              color: DAYLIGHT_THEME.inkMuted,
              opacity: brandEnter,
              transform: `translate3d(0, ${((1 - brandEnter) * 18).toFixed(1)}px, 0)`,
            }}
          >
            {STORY.brand.tagline}
          </div>

          <div
            style={{
              display: "flex",
              alignItems: "center",
              justifyContent: "center",
              flexWrap: "wrap",
              gap: 18,
              opacity: subEnter,
              transform: `translate3d(0, ${((1 - subEnter) * 16).toFixed(1)}px, 0)`,
              marginTop: 6,
            }}
          >
            <div
              style={{
                padding: "16px 34px",
                borderRadius: 999,
                backgroundColor: DAYLIGHT_THEME.accent,
                color: "#FFFFFF",
                fontSize: isWide ? 24 : 25,
                fontWeight: 800,
                boxShadow: "0 14px 32px rgba(5, 150, 105, 0.28)",
              }}
            >
              {props.ctaLabel}
            </div>
            <div
              style={{
                fontFamily: MONO_FONT_FAMILY,
                fontSize: isWide ? 24 : 24,
                fontWeight: 700,
                color: DAYLIGHT_THEME.ink,
              }}
            >
              {props.ctaUrl}
            </div>
          </div>

          <div
            style={{
              opacity: subEnter,
              transform: `translate3d(0, ${((1 - subEnter) * 14).toFixed(1)}px, 0)`,
              marginTop: 6,
            }}
          >
            <ModelLogosStrip subCopy={props.subCopy} trialCopy={props.trialCopy} />
          </div>
        </div>
      </AbsoluteFill>
    </Stage>
  );
};
