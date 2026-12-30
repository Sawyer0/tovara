import type React from "react";
import { interpolate, useCurrentFrame } from "remotion";
import { FONT_FAMILY, MONO_FONT_FAMILY, easings, getTheme, type ThemeMode } from "../../theme";

export type CardSurfaceProps = {
  readonly title?: string;
  readonly subtitle?: string;
  readonly rightSlot?: React.ReactNode;
  readonly tone?: "emerald" | "amber" | "danger" | "neutral";
  readonly themeMode: ThemeMode;
  readonly enterFrame?: number;
  readonly padding?: number;
  readonly style?: React.CSSProperties;
  readonly children: React.ReactNode;
};

export const CardSurface: React.FC<CardSurfaceProps> = ({
  title,
  subtitle,
  rightSlot,
  tone = "emerald",
  themeMode,
  enterFrame = 0,
  padding = 22,
  style,
  children,
}) => {
  const frame = useCurrentFrame();
  const theme = getTheme(themeMode);

  const topRule =
    tone === "danger"
      ? theme.statusDanger
      : tone === "amber"
        ? theme.statusWarn
        : tone === "emerald"
          ? theme.accent
          : theme.line;

  return (
    <div
      style={{
        position: "relative",
        fontFamily: FONT_FAMILY,
        backgroundColor: theme.surface,
        border: `1px solid ${theme.line}`,
        borderTop: `3px solid ${topRule}`,
        borderRadius: 18,
        padding,
        boxShadow: theme.shadow,
        boxSizing: "border-box",
        opacity: interpolate(frame, [0, enterFrame + 14], [0.86, 1], {
          extrapolateLeft: "clamp",
          extrapolateRight: "clamp",
          easing: easings.outExpo,
        }),
        translate: interpolate(
          frame,
          [0, enterFrame + 16],
          ["0px 12px", "0px 0px"],
          {
            extrapolateLeft: "clamp",
            extrapolateRight: "clamp",
            easing: easings.outExpo,
          },
        ),
        ...style,
      }}
    >
      {title || rightSlot ? (
        <div
          style={{
            display: "flex",
            alignItems: "center",
            justifyContent: "space-between",
            gap: 12,
            paddingBottom: 12,
            marginBottom: 14,
            borderBottom: `1px solid ${theme.line}`,
          }}
        >
          <div style={{ display: "flex", flexDirection: "column", gap: 3 }}>
            {title ? (
              <div
                style={{
                  fontSize: 17,
                  fontWeight: 700,
                  color: theme.ink,
                  letterSpacing: "-0.01em",
                }}
              >
                {title}
              </div>
            ) : null}
            {subtitle ? (
              <div
                style={{
                  fontFamily: MONO_FONT_FAMILY,
                  fontSize: 12,
                  color: theme.inkMuted,
                }}
              >
                {subtitle}
              </div>
            ) : null}
          </div>
          {rightSlot}
        </div>
      ) : null}
      {children}
    </div>
  );
};
