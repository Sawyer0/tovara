import type React from "react";
import { STORY } from "../../data/story";
import { APP_COLORS, DAYLIGHT_THEME } from "../../theme";
import { ClaudeIcon } from "./AppIcons";

export const ClaudeSidebar: React.FC<{
  readonly isWide: boolean;
  readonly isConnected: boolean;
}> = ({ isWide, isConnected }) => {
  if (!isWide) {
    return (
      <div
        style={{
          padding: "20px 26px",
          backgroundColor: APP_COLORS.claudeSidebar,
          borderBottom: `1px solid ${DAYLIGHT_THEME.line}`,
          display: "flex",
          alignItems: "center",
          justifyContent: "space-between",
        }}
      >
        <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
          <ClaudeIcon size={24} />
          <span style={{ fontSize: 19, fontWeight: 800, color: DAYLIGHT_THEME.ink }}>Customize</span>
          <span style={{ color: DAYLIGHT_THEME.inkSubtle }}>/</span>
          <span style={{ fontSize: 19, fontWeight: 700, color: DAYLIGHT_THEME.inkMuted }}>
            Connectors
          </span>
        </div>
      </div>
    );
  }

  return (
    <aside
      style={{
        width: 264,
        backgroundColor: APP_COLORS.claudeSidebar,
        borderRight: `1px solid ${DAYLIGHT_THEME.line}`,
        padding: "24px 18px",
        display: "flex",
        flexDirection: "column",
        justifyContent: "space-between",
        flexShrink: 0,
        boxSizing: "border-box",
      }}
    >
      <div style={{ display: "flex", flexDirection: "column", gap: 22 }}>
        <div style={{ display: "flex", alignItems: "center", gap: 10, paddingInline: 8 }}>
          <ClaudeIcon size={26} />
          <span
            style={{
              fontSize: 22,
              fontWeight: 800,
              letterSpacing: "-0.02em",
              color: DAYLIGHT_THEME.ink,
            }}
          >
            Claude
          </span>
        </div>

        <div style={{ display: "flex", flexDirection: "column", gap: 6, fontSize: 15, fontWeight: 600 }}>
          {["New chat", "Chats", "Projects"].map((item) => (
            <div key={item} style={{ padding: "10px 12px", borderRadius: 10, color: DAYLIGHT_THEME.inkMuted }}>
              {item}
            </div>
          ))}
          <div style={{ padding: "10px 12px", borderRadius: 10, color: DAYLIGHT_THEME.ink, fontWeight: 700 }}>
            Customize
          </div>
          <div
            style={{
              marginLeft: 18,
              padding: "9px 12px",
              borderRadius: 10,
              backgroundColor: "#FFFFFF",
              border: `1px solid ${DAYLIGHT_THEME.line}`,
              color: DAYLIGHT_THEME.ink,
              fontWeight: 700,
              display: "flex",
              justifyContent: "space-between",
              alignItems: "center",
              boxShadow: "0 2px 6px rgba(17,19,24,0.05)",
            }}
          >
            <span>Connectors</span>
            <span
              style={{
                width: 8,
                height: 8,
                borderRadius: "50%",
                backgroundColor: isConnected ? "#059669" : APP_COLORS.claudeTerracotta,
              }}
            />
          </div>
        </div>
      </div>

      <div
        style={{
          display: "flex",
          alignItems: "center",
          gap: 10,
          padding: "10px 8px",
          borderTop: `1px solid ${DAYLIGHT_THEME.line}`,
        }}
      >
        <div
          style={{
            width: 32,
            height: 32,
            borderRadius: "50%",
            backgroundColor: "#111318",
            color: "#FFFFFF",
            fontSize: 12,
            fontWeight: 800,
            display: "flex",
            alignItems: "center",
            justifyContent: "center",
          }}
        >
          NS
        </div>
        <div>
          <div style={{ fontSize: 13.5, fontWeight: 700, color: DAYLIGHT_THEME.ink }}>
            {STORY.store.name}
          </div>
          <div style={{ fontSize: 12, color: DAYLIGHT_THEME.inkSubtle }}>Pro plan</div>
        </div>
      </div>
    </aside>
  );
};
