import type React from "react";
import { DAYLIGHT_THEME } from "../../theme";
import { ChatGptIcon, ClaudeIcon, GeminiIcon } from "./AppIcons";

export type ModelLogosStripProps = {
  readonly subCopy?: string;
  readonly trialCopy?: string;
  readonly compact?: boolean;
};

export const ModelLogosStrip: React.FC<ModelLogosStripProps> = ({
  subCopy = "Works with any model FREE",
  trialCopy,
  compact = false,
}) => (
  <div
    style={{
      display: "flex",
      flexDirection: compact ? "row" : "column",
      alignItems: "center",
      justifyContent: compact ? "space-between" : "center",
      gap: compact ? 14 : 12,
      padding: compact ? "12px 16px" : "16px 26px",
      borderRadius: 16,
      backgroundColor: "#FFFFFF",
      border: `1px solid ${DAYLIGHT_THEME.line}`,
      boxShadow: compact ? "none" : DAYLIGHT_THEME.shadowCard,
      width: compact ? "100%" : "auto",
      boxSizing: "border-box",
    }}
  >
    <div
      style={{
        display: "flex",
        alignItems: "center",
        justifyContent: compact ? "space-between" : "center",
        flexWrap: "wrap",
        gap: compact ? 16 : 20,
        width: compact ? "100%" : "auto",
      }}
    >
      <span style={{ fontSize: compact ? 14.5 : 18, fontWeight: 800, color: DAYLIGHT_THEME.ink }}>
        {subCopy}
      </span>
      <div style={{ display: "flex", alignItems: "center", gap: compact ? 14 : 20 }}>
        <div style={{ display: "flex", alignItems: "center", gap: 6, fontSize: compact ? 14 : 17, fontWeight: 700, color: DAYLIGHT_THEME.ink }}>
          <ClaudeIcon size={compact ? 18 : 22} /> Claude
        </div>
        <div style={{ display: "flex", alignItems: "center", gap: 6, fontSize: compact ? 14 : 17, fontWeight: 700, color: DAYLIGHT_THEME.ink }}>
          <ChatGptIcon size={compact ? 18 : 22} /> ChatGPT
        </div>
        <div style={{ display: "flex", alignItems: "center", gap: 6, fontSize: compact ? 14 : 17, fontWeight: 700, color: DAYLIGHT_THEME.ink }}>
          <GeminiIcon size={compact ? 18 : 22} /> Gemini
        </div>
      </div>
    </div>
    {trialCopy ? (
      <div style={{ fontSize: 16, fontWeight: 600, color: DAYLIGHT_THEME.inkMuted }}>
        {trialCopy}
      </div>
    ) : null}
  </div>
);
