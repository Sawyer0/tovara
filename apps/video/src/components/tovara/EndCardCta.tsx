import type React from "react";
import { Img, interpolate, staticFile, useCurrentFrame, useVideoConfig } from "remotion";
import type { AspectRatio } from "../../lib/timeline";
import type { VideoProps } from "../../schema";
import { FONT_FAMILY, MONO_FONT_FAMILY, easings, getTheme } from "../../theme";
import { StatusBadge } from "../stage";

export type EndCardCtaProps = {
  readonly aspect: AspectRatio;
  readonly props: VideoProps;
};

export const EndCardCta: React.FC<EndCardCtaProps> = ({ aspect, props }) => {
  const frame = useCurrentFrame();
  const { durationInFrames } = useVideoConfig();
  const theme = getTheme(props.themeMode);
  const isVertical = aspect === "9x16";
  const maxF = Math.max(1, durationInFrames - 1);

  const haloScale = interpolate(frame, [0, maxF], [0.98, 1.06], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
    output: "perceptual-scale",
  });

  return (
    <div
      style={{
        flex: 1,
        display: "flex",
        flexDirection: "column",
        alignItems: "center",
        justifyContent: "center",
        textAlign: "center",
        fontFamily: FONT_FAMILY,
        gap: isVertical ? 22 : 18,
      }}
    >
      <div
        style={{
          position: "relative",
          width: isVertical ? 156 : 148,
          height: isVertical ? 156 : 148,
          borderRadius: "50%",
          padding: 4,
          background: `linear-gradient(135deg, ${theme.accent}, ${theme.statusWarn})`,
          boxShadow: `0 0 42px rgba(16, 185, 129, 0.34)`,
          scale: haloScale,
          opacity: interpolate(frame, [0, 14], [0.86, 1], {
            extrapolateLeft: "clamp",
            extrapolateRight: "clamp",
            easing: easings.outExpo,
          }),
        }}
      >
        <div
          style={{
            width: "100%",
            height: "100%",
            borderRadius: "50%",
            overflow: "hidden",
            backgroundColor: "#0D0F14",
          }}
        >
          <Img
            src={staticFile("brand/mascot/tovi-tailor.png")}
            style={{ width: "100%", height: "100%", objectFit: "cover" }}
          />
        </div>
      </div>

      <div style={{ display: "flex", gap: 10, flexWrap: "wrap", justifyContent: "center" }}>
        <StatusBadge label="FLY.IO SPRITES" pulseDot themeMode={props.themeMode} tone="emerald" />
        <StatusBadge label="SEP-3415 MCP EVENTS" themeMode={props.themeMode} tone="neutral" />
      </div>

      <div
        style={{
          fontSize: isVertical ? 44 : 52,
          fontWeight: 800,
          letterSpacing: "-0.03em",
          lineHeight: 1.08,
          color: theme.ink,
          maxWidth: isVertical ? 800 : 1080,
        }}
      >
        Recover Drop-Day Margin.
        <span style={{ color: theme.accent, display: "block", marginTop: 4 }}>
          Zero Secrets on the Sprite.
        </span>
      </div>

      <div
        style={{
          fontSize: isVertical ? 19 : 21,
          fontWeight: 500,
          color: theme.inkMuted,
          maxWidth: 760,
        }}
      >
        {props.subCopy}
      </div>

      <div
        style={{
          display: "flex",
          flexDirection: isVertical ? "column" : "row",
          alignItems: "center",
          gap: 14,
          marginTop: 4,
        }}
      >
        <div
          style={{
            backgroundColor: theme.accent,
            color: "#08130E",
            fontWeight: 800,
            fontSize: 20,
            padding: "15px 30px",
            borderRadius: 14,
            letterSpacing: "-0.01em",
            boxShadow: "0 12px 30px rgba(16, 185, 129, 0.32)",
          }}
        >
          {props.ctaLabel}
        </div>
        <div
          style={{
            fontFamily: MONO_FONT_FAMILY,
            fontSize: 17,
            fontWeight: 700,
            color: theme.ink,
            backgroundColor: theme.surface,
            border: `1px solid ${theme.line}`,
            padding: "14px 22px",
            borderRadius: 14,
          }}
        >
          {props.ctaUrl}
        </div>
      </div>

      <div style={{ display: "flex", gap: 10, flexWrap: "wrap", justifyContent: "center", marginTop: 4 }}>
        <StatusBadge label="0 API Keys in VM" themeMode={props.themeMode} tone="emerald" />
        <StatusBadge label="Read-Only Shopify 2026-10" themeMode={props.themeMode} tone="neutral" />
        <StatusBadge label="±0.2 cm Policy Gate" themeMode={props.themeMode} tone="emerald" />
      </div>
    </div>
  );
};
