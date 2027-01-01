import type React from "react";
import { STORY } from "../../data/story";
import type { AspectRatio } from "../../lib/timeline";
import { APP_COLORS, DAYLIGHT_THEME } from "../../theme";
import {
  BookmarkIcon,
  CommentIcon,
  HeartIcon,
  HoodieVectorGraphic,
  IosStatusIcons,
  ShareIcon,
  VerifiedBadge,
} from "./ChromeIcons";

export const IgPostCard: React.FC<{
  readonly aspect: AspectRatio;
  readonly commentLiveCount: number;
}> = ({ aspect, commentLiveCount }) => (
  <>
    <div
      style={{
        height: 54,
        paddingInline: 28,
        display: "flex",
        alignItems: "center",
        justifyContent: "space-between",
        position: "relative",
        flexShrink: 0,
      }}
    >
      <span style={{ fontSize: 16, fontWeight: 700, fontVariantNumeric: "tabular-nums" }}>10:01</span>
      <div
        style={{
          position: "absolute",
          left: "50%",
          transform: "translateX(-50%)",
          width: 118,
          height: 30,
          borderRadius: 999,
          backgroundColor: "#111318",
        }}
      />
      <IosStatusIcons />
    </div>

    <div
      style={{
        display: "flex",
        alignItems: "center",
        justifyContent: "space-between",
        padding: "8px 20px 12px",
        flexShrink: 0,
      }}
    >
      <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
        <div
          style={{
            width: 36,
            height: 36,
            borderRadius: "50%",
            background: "linear-gradient(135deg, #F58529, #DD2A7B, #8134AF)",
            padding: 2.5,
            boxSizing: "border-box",
          }}
        >
          <div
            style={{
              width: "100%",
              height: "100%",
              borderRadius: "50%",
              backgroundColor: "#111318",
              color: "#FFFFFF",
              display: "flex",
              alignItems: "center",
              justifyContent: "center",
              fontSize: 13,
              fontWeight: 800,
            }}
          >
            NL
          </div>
        </div>
        <div style={{ display: "flex", flexDirection: "column" }}>
          <div style={{ display: "flex", alignItems: "center", gap: 5 }}>
            <span style={{ fontSize: 15, fontWeight: 700, color: DAYLIGHT_THEME.ink }}>
              {STORY.store.handle}
            </span>
            <VerifiedBadge size={15} />
          </div>
          <span style={{ fontSize: 12, color: DAYLIGHT_THEME.inkMuted }}>
            Los Angeles · {STORY.igPost.timeAgo}
          </span>
        </div>
      </div>
      <span style={{ fontSize: 18, fontWeight: 700, color: DAYLIGHT_THEME.ink }}>···</span>
    </div>

    <div
      style={{
        marginInline: 14,
        borderRadius: 20,
        backgroundColor: DAYLIGHT_THEME.stone,
        border: `1px solid ${DAYLIGHT_THEME.line}`,
        height: aspect === "16x9" ? 324 : 410,
        position: "relative",
        display: "flex",
        flexDirection: "column",
        alignItems: "center",
        justifyContent: "center",
        flexShrink: 0,
      }}
    >
      <div
        style={{
          position: "absolute",
          top: 14,
          left: 14,
          padding: "5px 10px",
          borderRadius: 999,
          backgroundColor: "#111318",
          color: "#FFFFFF",
          fontSize: 11,
          fontWeight: 700,
          letterSpacing: "0.06em",
        }}
      >
        {STORY.store.dropLabel}
      </div>
      <div
        style={{
          position: "absolute",
          top: 14,
          right: 14,
          padding: "5px 10px",
          borderRadius: 999,
          backgroundColor: "#FFFFFF",
          color: DAYLIGHT_THEME.ink,
          fontSize: 13,
          fontWeight: 800,
          fontVariantNumeric: "tabular-nums",
          boxShadow: DAYLIGHT_THEME.shadowCard,
        }}
      >
        {STORY.store.price}
      </div>
      <div style={{ marginBottom: aspect === "16x9" ? 26 : 16 }}>
        <HoodieVectorGraphic
          width={aspect === "16x9" ? 248 : 340}
          height={aspect === "16x9" ? 198 : 272}
        />
      </div>
      <div style={{ position: "absolute", bottom: aspect === "16x9" ? 20 : 16, textAlign: "center" }}>
        <div style={{ fontSize: 15, fontWeight: 800, color: DAYLIGHT_THEME.ink }}>
          {STORY.store.product}
        </div>
        <div style={{ fontSize: 12, fontWeight: 600, color: DAYLIGHT_THEME.inkMuted }}>
          {STORY.store.fabric} · {STORY.store.colorway}
        </div>
      </div>
    </div>

    <div
      style={{
        display: "flex",
        alignItems: "center",
        justifyContent: "space-between",
        padding: "12px 20px 6px",
      }}
    >
      <div style={{ display: "flex", alignItems: "center", gap: 16 }}>
        <HeartIcon size={24} color={APP_COLORS.igHeart} filled />
        <CommentIcon size={24} />
        <ShareIcon size={22} />
      </div>
      <BookmarkIcon size={22} />
    </div>
    <div style={{ paddingInline: 20, fontSize: 14, fontWeight: 700, fontVariantNumeric: "tabular-nums" }}>
      {STORY.igPost.likes} likes · {commentLiveCount} comments
    </div>
  </>
);
