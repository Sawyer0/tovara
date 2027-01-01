import type React from "react";
import { useCurrentFrame } from "remotion";
import { STORY } from "../../data/story";
import type { AspectRatio } from "../../lib/timeline";
import { APP_COLORS, DAYLIGHT_THEME, MONO_FONT_FAMILY } from "../../theme";
import { CheckCircleIcon, PlusIcon } from "./ChromeIcons";
import { ClaudeSidebar } from "./ClaudeSidebar";
import { ModelLogosStrip } from "./ModelLogosStrip";

export type ClaudeConnectorsModalProps = {
  readonly aspect: AspectRatio;
  readonly typedChars: number;
  readonly connectedProgress: number;
  readonly buttonPressed?: boolean;
};

export const ClaudeConnectorsModal: React.FC<ClaudeConnectorsModalProps> = ({
  aspect,
  typedChars,
  connectedProgress,
  buttonPressed = false,
}) => {
  const frame = useCurrentFrame();
  const isWide = aspect === "16x9";
  const isConnected = connectedProgress > 0.35;
  const shownUrl = STORY.store.mcpUrl.slice(0, Math.max(0, Math.floor(typedChars)));
  const showCaret =
    !isConnected && Math.floor(frame / 8) % 2 === 0 && typedChars < STORY.store.mcpUrl.length + 12;

  return (
    <div
      style={{
        width: isWide ? 1180 : 816,
        height: isWide ? 660 : 860,
        borderRadius: 24,
        backgroundColor: APP_COLORS.claudeBg,
        border: `1px solid ${DAYLIGHT_THEME.line}`,
        boxShadow: DAYLIGHT_THEME.shadowWindow,
        overflow: "hidden",
        display: "flex",
        flexDirection: isWide ? "row" : "column",
        position: "relative",
      }}
    >
      <ClaudeSidebar isWide={isWide} isConnected={isConnected} />

      <div
        style={{
          flex: 1,
          padding: isWide ? "34px 44px" : "34px 32px",
          display: "flex",
          flexDirection: "column",
          justifyContent: "space-between",
          boxSizing: "border-box",
        }}
      >
        <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between" }}>
          <div>
            <div style={{ fontSize: isWide ? 24 : 26, fontWeight: 800, color: DAYLIGHT_THEME.ink, letterSpacing: "-0.025em" }}>
              Connectors
            </div>
            <div style={{ fontSize: 14, color: DAYLIGHT_THEME.inkMuted, marginTop: 4 }}>
              Connect your tools to Claude in one step
            </div>
          </div>
          <div style={{ display: "inline-flex", alignItems: "center", gap: 6, padding: "9px 16px", borderRadius: 10, backgroundColor: "#111318", color: "#FFFFFF", fontSize: 14, fontWeight: 700 }}>
            <PlusIcon size={15} />
            <span>Add</span>
          </div>
        </div>

        <div
          style={{
            borderRadius: 20,
            backgroundColor: "#FFFFFF",
            border: `1px solid ${isConnected ? "#A7F3D0" : DAYLIGHT_THEME.line}`,
            boxShadow: DAYLIGHT_THEME.shadowCard,
            padding: isWide ? "26px 28px" : "30px 28px",
            display: "flex",
            flexDirection: "column",
            gap: 18,
          }}
        >
          <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between" }}>
            <div style={{ fontSize: 19, fontWeight: 800, color: DAYLIGHT_THEME.ink }}>
              Add custom connector
            </div>
            <span
              style={{
                padding: "4px 10px",
                borderRadius: 999,
                backgroundColor: isConnected ? "#ECFDF5" : "#F3F0E9",
                color: isConnected ? "#047857" : DAYLIGHT_THEME.inkMuted,
                fontSize: 12,
                fontWeight: 700,
                display: "inline-flex",
                alignItems: "center",
                gap: 5,
              }}
            >
              {isConnected ? <CheckCircleIcon size={14} /> : null}
              {isConnected ? "Connected" : "Custom"}
            </span>
          </div>

          <div style={{ display: "flex", flexDirection: "column", gap: 6 }}>
            <label style={{ fontSize: 13, fontWeight: 700, color: DAYLIGHT_THEME.inkMuted }}>Name</label>
            <div style={{ padding: "12px 14px", borderRadius: 12, border: `1px solid ${DAYLIGHT_THEME.line}`, backgroundColor: DAYLIGHT_THEME.paper, fontSize: 16, fontWeight: 700, color: DAYLIGHT_THEME.ink }}>
              {STORY.store.connectorName}
            </div>
          </div>

          <div style={{ display: "flex", flexDirection: "column", gap: 6 }}>
            <label style={{ fontSize: 13, fontWeight: 700, color: DAYLIGHT_THEME.inkMuted }}>
              Remote MCP server URL
            </label>
            <div
              style={{
                padding: "13px 14px",
                borderRadius: 12,
                border: `2px solid ${isConnected ? "#059669" : APP_COLORS.claudeTerracotta}`,
                backgroundColor: "#FFFFFF",
                fontFamily: MONO_FONT_FAMILY,
                fontSize: isWide ? 16 : 17,
                fontWeight: 600,
                color: DAYLIGHT_THEME.ink,
                minHeight: 24,
                display: "flex",
                alignItems: "center",
              }}
            >
              <span>https://{shownUrl}</span>
              {showCaret ? (
                <span style={{ display: "inline-block", width: 2, height: 20, marginLeft: 2, backgroundColor: APP_COLORS.claudeTerracotta }} />
              ) : null}
            </div>
          </div>

          <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", paddingTop: 4 }}>
            <span style={{ fontSize: 13.5, fontWeight: 600, color: DAYLIGHT_THEME.inkSubtle }}>
              ▸ Advanced settings (optional)
            </span>
            <div
              style={{
                padding: "11px 24px",
                borderRadius: 12,
                backgroundColor: isConnected ? "#059669" : APP_COLORS.claudeTerracotta,
                color: "#FFFFFF",
                fontSize: 15,
                fontWeight: 800,
                display: "inline-flex",
                alignItems: "center",
                gap: 7,
                transform: `scale(${buttonPressed ? 0.94 : 1})`,
              }}
            >
              {isConnected ? <CheckCircleIcon size={16} color="#FFFFFF" /> : null}
              <span>{isConnected ? "Connected" : "Add"}</span>
            </div>
          </div>
        </div>

        <ModelLogosStrip compact />
      </div>
    </div>
  );
};
