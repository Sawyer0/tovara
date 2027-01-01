import type React from "react";
import { interpolate } from "remotion";
import { STORY } from "../../data/story";
import type { AspectRatio } from "../../lib/timeline";
import { APP_COLORS, DAYLIGHT_THEME, MONO_FONT_FAMILY, easings } from "../../theme";
import { SparkleIcon } from "./ChromeIcons";
import { ShopifySidebar } from "./ShopifySidebar";

export type ShopifyProductAdminProps = {
  readonly aspect: AspectRatio;
  readonly chartRevealProgress: number;
};

export const ShopifyProductAdmin: React.FC<ShopifyProductAdminProps> = ({
  aspect,
  chartRevealProgress,
}) => {
  const isWide = aspect === "16x9";
  const revealY = interpolate(chartRevealProgress, [0, 1], [16, 0], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
    easing: easings.outQuint,
  });

  return (
    <div
      style={{
        width: isWide ? 1140 : 828,
        height: isWide ? 660 : 720,
        borderRadius: 22,
        backgroundColor: APP_COLORS.shopifyBg,
        border: `1px solid ${DAYLIGHT_THEME.line}`,
        boxShadow: DAYLIGHT_THEME.shadowWindow,
        overflow: "hidden",
        display: "flex",
        position: "relative",
      }}
    >
      <ShopifySidebar isWide={isWide} />

      <div
        style={{
          flex: 1,
          padding: isWide ? "26px 32px 86px" : "22px 22px 82px",
          display: "flex",
          flexDirection: "column",
          gap: 16,
          position: "relative",
          boxSizing: "border-box",
        }}
      >
        <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: 12 }}>
          <div>
            <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
              <span style={{ fontSize: isWide ? 24 : 21, fontWeight: 800, color: DAYLIGHT_THEME.ink, letterSpacing: "-0.025em" }}>
                {STORY.store.product}
              </span>
              <span style={{ padding: "4px 10px", borderRadius: 999, backgroundColor: "#DCFCE7", color: "#166534", fontSize: 12, fontWeight: 700 }}>
                Active
              </span>
            </div>
            <div style={{ fontSize: 13.5, color: DAYLIGHT_THEME.inkMuted, marginTop: 3 }}>
              {STORY.store.dropLabel} · {STORY.store.fabric} · {STORY.store.price}
            </div>
          </div>
          <span style={{ fontSize: 12.5, fontWeight: 700, color: APP_COLORS.shopifyGreen, padding: "6px 12px", borderRadius: 999, backgroundColor: "#E3F5EE", flexShrink: 0 }}>
            Live inventory
          </span>
        </div>

        <div style={{ borderRadius: 16, backgroundColor: "#FFFFFF", border: `1px solid ${DAYLIGHT_THEME.line}`, overflow: "hidden" }}>
          <div
            style={{
              padding: "12px 18px",
              borderBottom: `1px solid ${DAYLIGHT_THEME.line}`,
              display: "grid",
              gridTemplateColumns: "1.1fr 1fr 0.9fr 1.1fr",
              fontSize: 12,
              fontWeight: 700,
              color: DAYLIGHT_THEME.inkSubtle,
              textTransform: "uppercase",
              letterSpacing: "0.04em",
            }}
          >
            <span>Size</span>
            <span>Chest</span>
            <span>Available</span>
            <span>Status</span>
          </div>
          {STORY.variants.map((v, idx) => {
            const soldOut = v.stock === 0;
            const rowVis = Math.max(0, Math.min(1, chartRevealProgress * 1.4 - idx * 0.16));
            return (
              <div
                key={v.sku}
                style={{
                  padding: isWide ? "16px 18px" : "15px 16px",
                  borderBottom: idx < STORY.variants.length - 1 ? `1px solid ${DAYLIGHT_THEME.line}` : "none",
                  display: "grid",
                  gridTemplateColumns: "1.1fr 1fr 0.9fr 1.1fr",
                  alignItems: "center",
                  fontVariantNumeric: "tabular-nums",
                  backgroundColor: v.size === "L" ? "#F0FDF4" : "#FFFFFF",
                }}
              >
                <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
                  <span style={{ fontSize: 17, fontWeight: 800, color: DAYLIGHT_THEME.ink }}>{v.size}</span>
                  {isWide ? (
                    <span style={{ fontFamily: MONO_FONT_FAMILY, fontSize: 12, color: DAYLIGHT_THEME.inkSubtle }}>
                      {v.sku}
                    </span>
                  ) : null}
                </div>
                <span style={{ fontSize: 16, fontWeight: 700, color: DAYLIGHT_THEME.ink, opacity: 0.35 + rowVis * 0.65 }}>
                  {v.chestCm}
                </span>
                <span style={{ fontSize: 18, fontWeight: 800, color: soldOut ? "#BE123C" : DAYLIGHT_THEME.ink }}>
                  {v.stock}
                </span>
                <div>
                  <span
                    style={{
                      display: "inline-block",
                      padding: "4px 10px",
                      borderRadius: 999,
                      fontSize: 12,
                      fontWeight: 700,
                      backgroundColor: soldOut ? "#FEE2E2" : "#DCFCE7",
                      color: soldOut ? "#B91C1C" : "#166534",
                    }}
                  >
                    {v.status}
                  </span>
                </div>
              </div>
            );
          })}
        </div>

        <div
          style={{
            borderRadius: 16,
            backgroundColor: "#FFFFFF",
            border: `1px solid ${DAYLIGHT_THEME.line}`,
            padding: "16px 18px",
            transform: `translate3d(0, ${revealY.toFixed(1)}px, 0)`,
            opacity: 0.4 + chartRevealProgress * 0.6,
          }}
        >
          <div style={{ fontSize: 13, fontWeight: 800, color: DAYLIGHT_THEME.ink, marginBottom: 6 }}>
            Size guide read from product notes
          </div>
          <div style={{ fontSize: 14, color: DAYLIGHT_THEME.inkMuted, fontVariantNumeric: "tabular-nums" }}>
            Boxy cropped fit · Chest flat: S 55 cm · M 58 cm · L 61 cm
          </div>
        </div>

        <div
          style={{
            position: "absolute",
            left: isWide ? 32 : 22,
            right: isWide ? 32 : 22,
            bottom: 20,
            borderRadius: 16,
            backgroundColor: "#FFFFFF",
            border: `1px solid ${DAYLIGHT_THEME.lineStrong}`,
            boxShadow: DAYLIGHT_THEME.shadowCard,
            padding: "12px 16px",
            display: "flex",
            alignItems: "center",
            justifyContent: "space-between",
          }}
        >
          <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
            <SparkleIcon size={18} color="#6D28D9" />
            <span style={{ fontSize: 14, fontWeight: 600, color: DAYLIGHT_THEME.inkMuted }}>
              Ask Sidekick anything about {STORY.store.dropLabel}...
            </span>
          </div>
          <span style={{ fontSize: 12, fontWeight: 700, padding: "4px 10px", borderRadius: 8, backgroundColor: "#F3F0E9", color: DAYLIGHT_THEME.inkMuted }}>
            Sidekick
          </span>
        </div>
      </div>
    </div>
  );
};
