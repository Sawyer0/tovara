import type React from "react";
import { interpolate, useCurrentFrame } from "remotion";
import { FONT_FAMILY, MONO_FONT_FAMILY, getTheme, type ThemeMode } from "../../theme";

export type BadgeTone = "emerald" | "amber" | "danger" | "neutral";

export type StatusBadgeProps = {
  readonly label: string;
  readonly tone?: BadgeTone;
  readonly themeMode: ThemeMode;
  readonly mono?: boolean;
  readonly pulseDot?: boolean;
};

export const StatusBadge: React.FC<StatusBadgeProps> = ({
  label,
  tone = "emerald",
  themeMode,
  mono = true,
  pulseDot = false,
}) => {
  const frame = useCurrentFrame();
  const theme = getTheme(themeMode);

  const colors =
    tone === "emerald"
      ? { fg: theme.accent, bg: theme.accentSoft, border: theme.accent }
      : tone === "amber"
        ? { fg: theme.statusWarn, bg: theme.statusWarnSoft, border: theme.statusWarn }
        : tone === "danger"
          ? { fg: theme.statusDanger, bg: theme.statusDangerSoft, border: theme.statusDanger }
          : { fg: theme.inkMuted, bg: theme.surfaceSubtle, border: theme.line };

  const phase = frame % 30;
  const dotOpacity = pulseDot
    ? interpolate(phase, [0, 15, 30], [0.5, 1, 0.5], {
        extrapolateLeft: "clamp",
        extrapolateRight: "clamp",
      })
    : 1;

  return (
    <span
      style={{
        display: "inline-flex",
        alignItems: "center",
        gap: 7,
        padding: "5px 11px",
        borderRadius: 999,
        backgroundColor: colors.bg,
        border: `1px solid ${colors.border}`,
        color: colors.fg,
        fontFamily: mono ? MONO_FONT_FAMILY : FONT_FAMILY,
        fontSize: 12,
        fontWeight: 700,
        letterSpacing: mono ? "0.04em" : "0.01em",
        whiteSpace: "nowrap",
      }}
    >
      {pulseDot ? (
        <span
          style={{
            width: 7,
            height: 7,
            borderRadius: "50%",
            backgroundColor: colors.fg,
            opacity: dotOpacity,
          }}
        />
      ) : null}
      {label}
    </span>
  );
};
