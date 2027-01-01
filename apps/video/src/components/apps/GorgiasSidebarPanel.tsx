import type React from "react";
import { STORY } from "../../data/story";
import { DAYLIGHT_THEME, MONO_FONT_FAMILY } from "../../theme";
import { LoopIcon, ShopifyIcon } from "./AppIcons";

export const GorgiasSidebarPanel: React.FC<{ readonly stacked: boolean }> = ({ stacked }) => (
  <div
    style={{
      width: stacked ? "100%" : 292,
      backgroundColor: "#FAFBFD",
      borderLeft: stacked ? "none" : `1px solid ${DAYLIGHT_THEME.line}`,
      borderTop: stacked ? `1px solid ${DAYLIGHT_THEME.line}` : "none",
      padding: stacked ? "18px 22px" : "22px 20px",
      display: "flex",
      flexDirection: stacked ? "row" : "column",
      gap: 14,
      flexShrink: 0,
      boxSizing: "border-box",
    }}
  >
    <div
      style={{
        flex: stacked ? 1 : "initial",
        borderRadius: 14,
        backgroundColor: "#FFFFFF",
        border: `1px solid ${DAYLIGHT_THEME.line}`,
        padding: 14,
        display: "flex",
        flexDirection: "column",
        gap: 10,
      }}
    >
      <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between" }}>
        <div style={{ display: "flex", alignItems: "center", gap: 7 }}>
          <ShopifyIcon size={18} />
          <span style={{ fontSize: 13.5, fontWeight: 800, color: DAYLIGHT_THEME.ink }}>
            Order {STORY.store.orderNumber}
          </span>
        </div>
        <span style={{ fontSize: 13.5, fontWeight: 800, color: DAYLIGHT_THEME.ink, fontVariantNumeric: "tabular-nums" }}>
          {STORY.gorgias.orderTotal}
        </span>
      </div>
      <div style={{ fontSize: 12.5, color: DAYLIGHT_THEME.inkMuted }}>
        {STORY.store.product} · Size L
      </div>
      <div style={{ display: "flex", gap: 6, fontSize: 11.5, fontWeight: 700, fontFamily: MONO_FONT_FAMILY }}>
        {["Edit", "Refund", "Cancel"].map((action) => (
          <span
            key={action}
            style={{
              padding: "4px 8px",
              borderRadius: 7,
              backgroundColor: DAYLIGHT_THEME.paper,
              border: `1px solid ${DAYLIGHT_THEME.line}`,
              color: DAYLIGHT_THEME.inkMuted,
            }}
          >
            {action}
          </span>
        ))}
      </div>
    </div>

    <div
      style={{
        flex: stacked ? 0.9 : "initial",
        borderRadius: 14,
        backgroundColor: "#FFFFFF",
        border: `1px solid ${DAYLIGHT_THEME.line}`,
        padding: 14,
        display: "flex",
        flexDirection: "column",
        gap: 7,
      }}
    >
      <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
        <LoopIcon size={18} />
        <span style={{ fontSize: 13.5, fontWeight: 800, color: DAYLIGHT_THEME.ink }}>Loop Returns</span>
      </div>
      <div style={{ fontSize: 12.5, fontWeight: 700, color: "#047857" }}>{STORY.gorgias.loopStatus}</div>
      <div style={{ fontSize: 12, color: DAYLIGHT_THEME.inkSubtle }}>Swap L → XL ready in stock</div>
    </div>
  </div>
);
