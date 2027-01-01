import type React from "react";
import { interpolate, spring, useVideoConfig } from "remotion";
import { STORY } from "../../data/story";
import type { AspectRatio } from "../../lib/timeline";
import { DAYLIGHT_THEME, crispSpringConfig, easings } from "../../theme";
import { ShopifyIcon } from "./AppIcons";
import { HeartIcon, VerifiedBadge } from "./ChromeIcons";

export type IgCommentsSheetProps = {
  readonly aspect: AspectRatio;
  readonly mode: "rush" | "reply";
  readonly sheetProgress: number;
  readonly commentLiveCount: number;
  readonly commentCountReveal: number;
  readonly replyProgress: number;
  readonly pillPressed: boolean;
};

export const IgCommentsSheet: React.FC<IgCommentsSheetProps> = ({
  aspect,
  mode,
  sheetProgress,
  commentLiveCount,
  commentCountReveal,
  replyProgress,
  pillPressed,
}) => {
  const { fps } = useVideoConfig();
  const sheetY = interpolate(sheetProgress, [0, 1], [100, 0], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
    easing: easings.outQuint,
  });
  const replyLift = interpolate(replyProgress, [0, 1], [28, 0]);
  const sheetHeight =
    mode === "reply" ? (aspect === "16x9" ? 404 : 432) : aspect === "16x9" ? 318 : 430;

  return (
    <div
      style={{
        position: "absolute",
        left: 0,
        right: 0,
        bottom: 0,
        height: sheetHeight,
        borderRadius: "28px 28px 0 0",
        backgroundColor: "#FFFFFF",
        borderTop: `1px solid ${DAYLIGHT_THEME.line}`,
        boxShadow: "0 -14px 40px rgba(17, 19, 24, 0.14)",
        transform: `translate3d(0, ${sheetY.toFixed(1)}%, 0)`,
        display: "flex",
        flexDirection: "column",
        padding: "10px 20px 18px",
        boxSizing: "border-box",
      }}
    >
      <div
        style={{
          width: 42,
          height: 4.5,
          borderRadius: 999,
          backgroundColor: "#D1CCC0",
          alignSelf: "center",
          marginBottom: 12,
        }}
      />
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 12 }}>
        <span style={{ fontSize: 16, fontWeight: 800, color: DAYLIGHT_THEME.ink }}>Comments</span>
        <span style={{ fontSize: 13, fontWeight: 700, color: "#BE123C", fontVariantNumeric: "tabular-nums" }}>
          {commentLiveCount}
        </span>
      </div>

      <div style={{ display: "flex", flexDirection: "column", gap: 13, flex: 1 }}>
        {STORY.igComments.map((c, idx) => {
          const visible = Math.max(0, Math.min(1, commentCountReveal - idx));
          const s = spring({ frame: Math.round(visible * 14), fps, config: crispSpringConfig });
          if (visible <= 0.02) return null;
          return (
            <div
              key={c.handle}
              style={{
                display: "flex",
                justifyContent: "space-between",
                alignItems: "flex-start",
                gap: 10,
                opacity: s,
                transform: `translate3d(0, ${((1 - s) * 16).toFixed(1)}px, 0)`,
              }}
            >
              <div style={{ display: "flex", gap: 10, alignItems: "flex-start" }}>
                <div
                  style={{
                    width: 30,
                    height: 30,
                    borderRadius: "50%",
                    backgroundColor: idx === 0 ? "#FEE2E2" : idx === 1 ? "#E0E7FF" : "#DCFCE7",
                    display: "flex",
                    alignItems: "center",
                    justifyContent: "center",
                    fontSize: 12,
                    fontWeight: 800,
                    color: DAYLIGHT_THEME.ink,
                    flexShrink: 0,
                  }}
                >
                  {c.handle.slice(1, 2).toUpperCase()}
                </div>
                <div>
                  <div style={{ fontSize: 13, fontWeight: 700, color: DAYLIGHT_THEME.ink }}>
                    {c.handle}
                    <span style={{ fontWeight: 500, color: DAYLIGHT_THEME.inkSubtle, marginLeft: 6 }}>{c.time}</span>
                  </div>
                  <div style={{ fontSize: 14, color: DAYLIGHT_THEME.ink, lineHeight: 1.32, marginTop: 2 }}>
                    {c.text}
                  </div>
                </div>
              </div>
              <HeartIcon size={15} color="#9CA3AF" />
            </div>
          );
        })}

        {mode === "reply" && replyProgress > 0.02 ? (
          <div
            style={{
              marginLeft: 28,
              padding: "12px 14px",
              borderRadius: 16,
              backgroundColor: "#ECFDF5",
              border: "1px solid #A7F3D0",
              opacity: replyProgress,
              transform: `translate3d(0, ${replyLift.toFixed(1)}px, 0)`,
              boxShadow: "0 8px 20px rgba(5, 150, 105, 0.12)",
            }}
          >
            <div style={{ display: "flex", alignItems: "center", gap: 5, fontSize: 13, fontWeight: 700 }}>
              <span>{STORY.igReply.handle}</span>
              <VerifiedBadge size={14} />
              <span style={{ fontWeight: 500, color: DAYLIGHT_THEME.accentText }}>{STORY.igReply.time}</span>
            </div>
            <div style={{ fontSize: 13.5, color: DAYLIGHT_THEME.ink, lineHeight: 1.35, marginTop: 4 }}>
              {STORY.igReply.text}
            </div>
            <div
              style={{
                marginTop: 10,
                display: "inline-flex",
                alignItems: "center",
                gap: 8,
                padding: "8px 14px",
                borderRadius: 999,
                backgroundColor: pillPressed ? "#047857" : "#059669",
                color: "#FFFFFF",
                fontSize: 13,
                fontWeight: 700,
                transform: `scale(${pillPressed ? 0.94 : 1})`,
                fontVariantNumeric: "tabular-nums",
              }}
            >
              <ShopifyIcon size={16} />
              <span>{STORY.igReply.pill}</span>
            </div>
          </div>
        ) : null}
      </div>

      <div
        style={{
          marginTop: 10,
          padding: "10px 14px",
          borderRadius: 999,
          border: `1px solid ${DAYLIGHT_THEME.line}`,
          backgroundColor: DAYLIGHT_THEME.paper,
          fontSize: 13,
          color: DAYLIGHT_THEME.inkSubtle,
        }}
      >
        Add a comment for {STORY.store.handle}...
      </div>
    </div>
  );
};
