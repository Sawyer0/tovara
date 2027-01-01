import type React from "react";
import { interpolate, spring, useVideoConfig } from "remotion";
import { STORY } from "../../data/story";
import type { AspectRatio } from "../../lib/timeline";
import { APP_COLORS, DAYLIGHT_THEME, crispSpringConfig, easings } from "../../theme";
import { ClaudeIcon, ToolLogoByName } from "./AppIcons";

export type ClaudeMarginDigestProps = {
  readonly aspect: AspectRatio;
  readonly tileCountProgress: number;
  readonly netBarProgress: number;
};

const TONE_MAP = {
  warn: { bg: "#FEF3C7", fg: "#92400E" },
  accent: { bg: "#ECFDF5", fg: "#047857" },
  danger: { bg: "#FFE4E6", fg: "#BE123C" },
  iris: { bg: "#EEF2FF", fg: "#4338CA" },
} as const;

export const ClaudeMarginDigest: React.FC<ClaudeMarginDigestProps> = ({
  aspect,
  tileCountProgress,
  netBarProgress,
}) => {
  const { fps } = useVideoConfig();
  const isWide = aspect === "16x9";
  const netFill = interpolate(netBarProgress, [0, 1], [0, STORY.xray.grossShare * 100], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
    easing: easings.outQuint,
  });
  const retFill = interpolate(netBarProgress, [0.25, 1], [0, (1 - STORY.xray.grossShare) * 100], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
    easing: easings.outQuint,
  });

  return (
    <div
      style={{
        width: isWide ? 1180 : 828,
        borderRadius: 24,
        backgroundColor: APP_COLORS.claudeBg,
        border: `1px solid ${DAYLIGHT_THEME.line}`,
        boxShadow: DAYLIGHT_THEME.shadowWindow,
        overflow: "hidden",
        display: "flex",
        flexDirection: "column",
      }}
    >
      <div
        style={{
          padding: "20px 28px",
          backgroundColor: APP_COLORS.claudeSidebar,
          borderBottom: `1px solid ${DAYLIGHT_THEME.line}`,
          display: "flex",
          alignItems: "center",
          justifyContent: "space-between",
          gap: 12,
        }}
      >
        <div style={{ display: "flex", alignItems: "center", gap: 12 }}>
          <ClaudeIcon size={26} />
          <div>
            <div style={{ fontSize: 20, fontWeight: 800, color: DAYLIGHT_THEME.ink }}>
              {STORY.xray.title}
            </div>
            <div style={{ fontSize: 13.5, color: DAYLIGHT_THEME.inkMuted }}>
              {STORY.xray.subtitle}
            </div>
          </div>
        </div>
        <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
          {["Shopify", "Klaviyo", "Loop"].map((t) => (
            <div
              key={t}
              style={{
                padding: "5px 10px",
                borderRadius: 999,
                backgroundColor: "#FFFFFF",
                border: `1px solid ${DAYLIGHT_THEME.line}`,
                display: "flex",
                alignItems: "center",
                gap: 5,
                fontSize: 12,
                fontWeight: 700,
              }}
            >
              <ToolLogoByName name={t} size={14} />
              {isWide ? <span>{t}</span> : null}
            </div>
          ))}
        </div>
      </div>

      <div style={{ padding: isWide ? "26px 28px" : "22px 24px", display: "flex", flexDirection: "column", gap: 20 }}>
        <div
          style={{
            display: "grid",
            gridTemplateColumns: isWide ? "repeat(2, 1fr)" : "1fr",
            gap: isWide ? 16 : 12,
          }}
        >
          {STORY.xray.tiles.map((tile, idx) => {
            const p = Math.max(0, Math.min(1, tileCountProgress - idx));
            const s = spring({ frame: Math.round(p * 14), fps, config: crispSpringConfig });
            const tone = TONE_MAP[tile.tone];
            return (
              <div
                key={tile.title}
                style={{
                  borderRadius: 18,
                  backgroundColor: "#FFFFFF",
                  border: `1px solid ${DAYLIGHT_THEME.line}`,
                  boxShadow: DAYLIGHT_THEME.shadowCard,
                  padding: isWide ? "20px 22px" : "16px 20px",
                  display: "flex",
                  flexDirection: "column",
                  gap: 8,
                  opacity: 0.14 + s * 0.86,
                  transform: `translate3d(0, ${((1 - s) * 18).toFixed(1)}px, 0) scale(${(0.96 + s * 0.04).toFixed(4)})`,
                }}
              >
                <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between" }}>
                  <span style={{ fontSize: 14, fontWeight: 700, color: DAYLIGHT_THEME.inkMuted }}>
                    {tile.title}
                  </span>
                  <span
                    style={{
                      display: "inline-flex",
                      alignItems: "center",
                      gap: 5,
                      padding: "3px 9px",
                      borderRadius: 999,
                      backgroundColor: tone.bg,
                      color: tone.fg,
                      fontSize: 12,
                      fontWeight: 700,
                    }}
                  >
                    <ToolLogoByName name={tile.source} size={13} />
                    {tile.source}
                  </span>
                </div>
                <div style={{ fontSize: isWide ? 36 : 30, fontWeight: 800, color: DAYLIGHT_THEME.ink, letterSpacing: "-0.03em", fontVariantNumeric: "tabular-nums" }}>
                  {tile.metric}
                </div>
                <div style={{ fontSize: 14, color: DAYLIGHT_THEME.inkMuted }}>{tile.detail}</div>
              </div>
            );
          })}
        </div>

        <div
          style={{
            borderRadius: 18,
            backgroundColor: "#FFFFFF",
            border: `1px solid ${netBarProgress > 0.6 ? "#A7F3D0" : DAYLIGHT_THEME.line}`,
            padding: "18px 22px",
            display: "flex",
            flexDirection: "column",
            gap: 12,
          }}
        >
          <div style={{ display: "flex", alignItems: "baseline", justifyContent: "space-between", flexWrap: "wrap", gap: 8 }}>
            <span style={{ fontSize: 14, fontWeight: 800, color: DAYLIGHT_THEME.ink }}>
              {STORY.xray.netWindow}
            </span>
            <span style={{ fontSize: isWide ? 22 : 18, fontWeight: 800, color: DAYLIGHT_THEME.ink, fontVariantNumeric: "tabular-nums" }}>
              {STORY.xray.grossValue} gross − $45 return ={" "}
              <span style={{ color: "#047857" }}>{STORY.xray.netValue} net</span>
            </span>
          </div>
          <div style={{ height: 22, borderRadius: 999, backgroundColor: "#F3F0E9", overflow: "hidden", display: "flex" }}>
            <div style={{ width: `${netFill.toFixed(1)}%`, backgroundColor: "#059669" }} />
            <div style={{ width: `${retFill.toFixed(1)}%`, backgroundColor: "#FB7185" }} />
          </div>
        </div>
      </div>
    </div>
  );
};
