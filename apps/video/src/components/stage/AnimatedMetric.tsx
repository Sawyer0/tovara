import type React from "react";
import { interpolate, useCurrentFrame } from "remotion";
import { FONT_FAMILY, MONO_FONT_FAMILY, easings, getTheme, type ThemeMode } from "../../theme";

export type AnimatedMetricProps = {
  readonly label: string;
  readonly sublabel?: string;
  readonly fromValue?: number;
  readonly toValue: number;
  readonly prefix?: string;
  readonly suffix?: string;
  readonly decimals?: number;
  readonly tone?: "emerald" | "amber" | "danger" | "neutral";
  readonly themeMode: ThemeMode;
  readonly startFrame?: number;
  readonly durationFrames?: number;
  readonly compact?: boolean;
};

function formatNumber(val: number, decimals: number): string {
  const fixed = val.toFixed(decimals);
  const [intPart = "0", decPart] = fixed.split(".");
  const withCommas = intPart.replace(/\B(?=(\d{3})+(?!\d))/g, ",");
  return decPart !== undefined ? `${withCommas}.${decPart}` : withCommas;
}

export const AnimatedMetric: React.FC<AnimatedMetricProps> = ({
  label,
  sublabel,
  fromValue = 0,
  toValue,
  prefix = "",
  suffix = "",
  decimals = 0,
  tone = "emerald",
  themeMode,
  startFrame = 4,
  durationFrames = 26,
  compact = false,
}) => {
  const frame = useCurrentFrame();
  const theme = getTheme(themeMode);

  const progress = interpolate(
    frame,
    [startFrame, startFrame + Math.max(4, durationFrames)],
    [0, 1],
    {
      extrapolateLeft: "clamp",
      extrapolateRight: "clamp",
      easing: easings.outExpo,
    },
  );
  const current = fromValue + (toValue - fromValue) * progress;

  const accentColor =
    tone === "danger"
      ? theme.statusDanger
      : tone === "amber"
        ? theme.statusWarn
        : tone === "emerald"
          ? theme.accent
          : theme.ink;

  return (
    <div
      style={{
        fontFamily: FONT_FAMILY,
        backgroundColor: theme.surfaceSubtle,
        border: `1px solid ${theme.line}`,
        borderRadius: 14,
        padding: compact ? "12px 15px" : "15px 18px",
        display: "flex",
        flexDirection: "column",
        gap: 5,
      }}
    >
      <div
        style={{
          fontFamily: MONO_FONT_FAMILY,
          fontSize: 11,
          fontWeight: 700,
          letterSpacing: "0.1em",
          textTransform: "uppercase",
          color: theme.inkMuted,
        }}
      >
        {label}
      </div>
      <div
        style={{
          fontSize: compact ? 28 : 34,
          fontWeight: 800,
          letterSpacing: "-0.03em",
          color: accentColor,
          lineHeight: 1.08,
        }}
      >
        {prefix}
        {formatNumber(current, decimals)}
        {suffix}
      </div>
      {sublabel ? (
        <div style={{ fontSize: 13, color: theme.inkMuted, lineHeight: 1.3 }}>
          {sublabel}
        </div>
      ) : null}
      <div
        style={{
          height: 3,
          borderRadius: 99,
          backgroundColor: theme.line,
          overflow: "hidden",
          marginTop: 3,
        }}
      >
        <div
          style={{
            height: "100%",
            width: `${Math.max(8, Math.round(progress * 100))}%`,
            backgroundColor: accentColor,
          }}
        />
      </div>
    </div>
  );
};
