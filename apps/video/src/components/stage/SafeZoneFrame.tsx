import type React from "react";
import type { AspectRatio } from "../../lib/timeline";
import { MONO_FONT_FAMILY, getSafeZoneStyle, getTheme, type ThemeMode } from "../../theme";

export type SafeZoneFrameProps = {
  readonly aspect: AspectRatio;
  readonly themeMode: ThemeMode;
  readonly tag: string;
  readonly stepLabel: string;
  readonly children: React.ReactNode;
};

export const SafeZoneFrame: React.FC<SafeZoneFrameProps> = ({
  aspect,
  themeMode,
  tag,
  stepLabel,
  children,
}) => {
  const theme = getTheme(themeMode);
  return (
    <div
      style={{
        ...getSafeZoneStyle(aspect),
        padding: aspect === "16x9" ? "22px 36px" : "30px 24px",
        display: "flex",
        flexDirection: "column",
        justifyContent: "space-between",
      }}
    >
      <div
        style={{
          display: "flex",
          alignItems: "center",
          justifyContent: "space-between",
          height: 38,
          borderBottom: `1px solid ${theme.line}`,
          paddingBottom: 10,
          marginBottom: aspect === "16x9" ? 18 : 16,
          flexShrink: 0,
        }}
      >
        <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
          <span
            style={{
              width: 9,
              height: 9,
              borderRadius: "50%",
              backgroundColor: theme.accent,
              boxShadow: `0 0 12px ${theme.accent}`,
            }}
          />
          <span
            style={{
              fontWeight: 800,
              fontSize: 15,
              letterSpacing: "0.12em",
              color: theme.ink,
            }}
          >
            TOVARA
          </span>
          <span
            style={{
              fontFamily: MONO_FONT_FAMILY,
              fontSize: 12,
              color: theme.inkMuted,
              padding: "3px 8px",
              borderRadius: 6,
              backgroundColor: theme.surfaceSubtle,
              border: `1px solid ${theme.line}`,
            }}
          >
            {tag}
          </span>
        </div>
        <span
          style={{
            fontFamily: MONO_FONT_FAMILY,
            fontSize: 12,
            letterSpacing: "0.08em",
            color: theme.inkMuted,
          }}
        >
          {stepLabel}
        </span>
      </div>
      <div style={{ flex: 1, minHeight: 0, display: "flex", flexDirection: "column" }}>
        {children}
      </div>
    </div>
  );
};
