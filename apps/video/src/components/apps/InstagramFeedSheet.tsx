import type React from "react";
import { interpolate, useCurrentFrame } from "remotion";
import { STORY } from "../../data/story";
import type { AspectRatio } from "../../lib/timeline";
import { DAYLIGHT_THEME, MONO_FONT_FAMILY, easings } from "../../theme";
import { ShopifyIcon } from "./AppIcons";
import { IgCommentsSheet } from "./IgCommentsSheet";
import { IgPostCard } from "./IgPostCard";

export type InstagramFeedSheetProps = {
  readonly aspect: AspectRatio;
  readonly mode: "rush" | "reply";
  readonly sheetProgress: number;
  readonly commentCountReveal: number;
  readonly commentLiveCount?: number;
  readonly replyProgress?: number;
  readonly pillPressed?: boolean;
  readonly orderToastProgress?: number;
};

export const InstagramFeedSheet: React.FC<InstagramFeedSheetProps> = ({
  aspect,
  mode,
  sheetProgress,
  commentCountReveal,
  commentLiveCount: commentLiveCountProp,
  replyProgress = 0,
  pillPressed = false,
  orderToastProgress = 0,
}) => {
  const frame = useCurrentFrame();
  const phoneW = aspect === "16x9" ? 456 : 580;
  const phoneH = aspect === "16x9" ? 776 : 980;
  const toastY = interpolate(orderToastProgress, [0, 1], [-120, 0], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
    easing: easings.outQuint,
  });
  const commentLiveCount =
    commentLiveCountProp ??
    (mode === "rush"
      ? Math.round(interpolate(sheetProgress, [0, 1], [128, 400], { extrapolateRight: "clamp" }))
      : 400);

  return (
    <div
      style={{
        position: "relative",
        width: phoneW,
        height: phoneH,
        borderRadius: 50,
        backgroundColor: "#FFFFFF",
        border: "8px solid #16181D",
        boxShadow: DAYLIGHT_THEME.shadowWindow,
        overflow: "hidden",
        display: "flex",
        flexDirection: "column",
        boxSizing: "border-box",
      }}
    >
      <IgPostCard aspect={aspect} commentLiveCount={commentLiveCount} />
      <IgCommentsSheet
        aspect={aspect}
        mode={mode}
        sheetProgress={sheetProgress}
        commentLiveCount={commentLiveCount}
        commentCountReveal={commentCountReveal}
        replyProgress={replyProgress}
        pillPressed={pillPressed}
      />

      {mode === "reply" && orderToastProgress > 0.02 ? (
        <div
          style={{
            position: "absolute",
            top: 52,
            left: 16,
            right: 16,
            borderRadius: 18,
            padding: "12px 14px",
            backgroundColor: "rgba(255, 255, 255, 0.97)",
            border: "1px solid #A7F3D0",
            boxShadow: DAYLIGHT_THEME.shadowFloat,
            display: "flex",
            alignItems: "center",
            justifyContent: "space-between",
            transform: `translate3d(0, ${toastY.toFixed(1)}px, 0)`,
            opacity: Math.min(1, orderToastProgress * 1.4),
            zIndex: 10,
          }}
        >
          <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
            <ShopifyIcon size={28} />
            <div>
              <div style={{ fontSize: 13.5, fontWeight: 800, color: DAYLIGHT_THEME.ink }}>
                New order {STORY.store.orderNumber}
              </div>
              <div style={{ fontSize: 12, color: DAYLIGHT_THEME.inkMuted }}>
                Size L · {STORY.store.product}
              </div>
            </div>
          </div>
          <div style={{ textAlign: "right", fontVariantNumeric: "tabular-nums" }}>
            <div style={{ fontSize: 15, fontWeight: 800, color: DAYLIGHT_THEME.accentText }}>
              {STORY.store.price}
            </div>
            <div style={{ fontSize: 11, fontFamily: MONO_FONT_FAMILY, color: DAYLIGHT_THEME.inkSubtle }}>
              {Math.max(1, Math.floor(frame / 30))}s ago
            </div>
          </div>
        </div>
      ) : null}
    </div>
  );
};
