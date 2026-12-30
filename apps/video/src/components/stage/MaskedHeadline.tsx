import type React from "react";
import { interpolate, useCurrentFrame } from "remotion";
import type { AspectRatio } from "../../lib/timeline";
import { FONT_FAMILY, MONO_FONT_FAMILY, easings, getTheme, type ThemeMode } from "../../theme";

export type MaskedHeadlineProps = {
  readonly eyebrow: string;
  readonly title: string;
  readonly highlight?: string;
  readonly subtitle?: string;
  readonly aspect: AspectRatio;
  readonly themeMode: ThemeMode;
  readonly tone?: "emerald" | "amber" | "danger";
  readonly startFrame?: number;
  readonly compact?: boolean;
};

export const MaskedHeadline: React.FC<MaskedHeadlineProps> = ({
  eyebrow,
  title,
  highlight,
  subtitle,
  aspect,
  themeMode,
  tone = "emerald",
  startFrame = 0,
  compact = false,
}) => {
  const frame = useCurrentFrame();
  const theme = getTheme(themeMode);

  const toneColor =
    tone === "danger"
      ? theme.statusDanger
      : tone === "amber"
        ? theme.statusWarn
        : theme.accent;

  const isVertical = aspect === "9x16";
  const titleSize = compact
    ? isVertical
      ? 36
      : 42
    : isVertical
      ? 42
      : 50;
  const subSize = isVertical ? 18 : 20;

  return (
    <div style={{ fontFamily: FONT_FAMILY, display: "flex", flexDirection: "column", gap: 10 }}>
      <div style={{ overflow: "hidden" }}>
        <div
          style={{
            fontFamily: MONO_FONT_FAMILY,
            fontSize: 13,
            fontWeight: 700,
            letterSpacing: "0.14em",
            textTransform: "uppercase",
            color: toneColor,
            opacity: interpolate(frame, [startFrame, startFrame + 12], [0.85, 1], {
              extrapolateLeft: "clamp",
              extrapolateRight: "clamp",
              easing: easings.outExpo,
            }),
            translate: interpolate(
              frame,
              [startFrame, startFrame + 14],
              ["0px 8px", "0px 0px"],
              {
                extrapolateLeft: "clamp",
                extrapolateRight: "clamp",
                easing: easings.outExpo,
              },
            ),
          }}
        >
          {eyebrow}
        </div>
      </div>

      <div style={{ overflow: "hidden", paddingBottom: 4 }}>
        <div
          style={{
            fontSize: titleSize,
            fontWeight: 800,
            lineHeight: 1.1,
            letterSpacing: "-0.03em",
            color: theme.ink,
            opacity: interpolate(frame, [startFrame, startFrame + 15], [0.88, 1], {
              extrapolateLeft: "clamp",
              extrapolateRight: "clamp",
              easing: easings.outExpo,
            }),
            translate: interpolate(
              frame,
              [startFrame, startFrame + 16],
              ["0px 14px", "0px 0px"],
              {
                extrapolateLeft: "clamp",
                extrapolateRight: "clamp",
                easing: easings.outExpo,
              },
            ),
          }}
        >
          {title}
          {highlight ? (
            <span style={{ color: toneColor, display: "block", marginTop: 4 }}>
              {highlight}
            </span>
          ) : null}
        </div>
      </div>

      {subtitle ? (
        <div
          style={{
            fontSize: subSize,
            fontWeight: 500,
            lineHeight: 1.42,
            color: theme.inkMuted,
            maxWidth: isVertical ? 840 : 600,
            opacity: interpolate(frame, [startFrame + 2, startFrame + 18], [0.82, 1], {
              extrapolateLeft: "clamp",
              extrapolateRight: "clamp",
              easing: easings.outExpo,
            }),
            translate: interpolate(
              frame,
              [startFrame + 2, startFrame + 18],
              ["0px 8px", "0px 0px"],
              {
                extrapolateLeft: "clamp",
                extrapolateRight: "clamp",
                easing: easings.outExpo,
              },
            ),
          }}
        >
          {subtitle}
        </div>
      ) : null}
    </div>
  );
};
