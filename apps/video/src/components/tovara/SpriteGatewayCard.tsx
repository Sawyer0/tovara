import type React from "react";
import { interpolate, useCurrentFrame } from "remotion";
import type { AspectRatio } from "../../lib/timeline";
import { MONO_FONT_FAMILY, easings, getTheme, type ThemeMode } from "../../theme";
import { CardSurface, StatusBadge } from "../stage";

export type SpriteGatewayCardProps = {
  readonly aspect: AspectRatio;
  readonly themeMode: ThemeMode;
  readonly mode?: "architecture" | "connect-health";
  readonly enterFrame?: number;
};

const CONNECTORS = [
  { id: "shopify", detail: "Admin 2026-10 · read-only", conn: "conn_shp_01" },
  { id: "meta", detail: "Graph v22.0 · comments & DMs", conn: "conn_mta_01" },
  { id: "slack", detail: "Block Kit · drop approvals", conn: "conn_slk_01" },
  { id: "stripe", detail: "Billing · plan_tier sync", conn: "conn_str_01" },
  { id: "resend", detail: "Email · SLA escalations", conn: "conn_rsd_01" },
  { id: "llm", detail: "Turnkey only · max_steps=2", conn: "conn_llm_01" },
] as const;

export const SpriteGatewayCard: React.FC<SpriteGatewayCardProps> = ({
  aspect,
  themeMode,
  mode = "architecture",
  enterFrame = 4,
}) => {
  const frame = useCurrentFrame();
  const theme = getTheme(themeMode);
  const isHealth = mode === "connect-health";

  return (
    <CardSurface
      enterFrame={enterFrame}
      padding={aspect === "16x9" ? 22 : 20}
      rightSlot={
        <StatusBadge
          label={isHealth ? "6/6 CONFIGURED" : "0 API KEYS ON SPRITE"}
          pulseDot
          themeMode={themeMode}
          tone="emerald"
        />
      }
      subtitle="store_config.id = 1 · single-store isolated Fly.io Sprite"
      themeMode={themeMode}
      title={isHealth ? "/connect Zero-Secret Operator Health" : "Fly.io Sprite + Connector Gateway"}
      tone="emerald"
    >
      <div
        style={{
          backgroundColor: theme.codeBg,
          border: `1px solid ${theme.line}`,
          borderRadius: 12,
          padding: "11px 14px",
          marginBottom: 14,
          display: "flex",
          flexDirection: "column",
          gap: 5,
        }}
      >
        <div
          style={{
            fontFamily: MONO_FONT_FAMILY,
            fontSize: 11,
            color: theme.inkMuted,
            letterSpacing: "0.06em",
          }}
        >
          OUTBOUND EGRESS BOUNDARY (ZERO SECRETS IN RUNTIME ENV / SQLITE)
        </div>
        <div
          style={{
            fontFamily: MONO_FONT_FAMILY,
            fontSize: aspect === "16x9" ? 14 : 13,
            fontWeight: 700,
            color: theme.accent,
            wordBreak: "break-all",
          }}
        >
          http://sprite.internal/v1/gateway/&lt;provider&gt;/&lt;conn_id&gt;/*
        </div>
      </div>

      <div
        style={{
          display: "grid",
          gridTemplateColumns: "1fr 1fr",
          gap: 10,
          marginBottom: 14,
        }}
      >
        {CONNECTORS.map((item, idx) => {
          const itemStart = enterFrame + 6 + idx * 3;
          return (
            <div
              key={item.id}
              style={{
                backgroundColor: theme.surfaceSubtle,
                border: `1px solid ${theme.line}`,
                borderRadius: 11,
                padding: "10px 12px",
                display: "flex",
                flexDirection: "column",
                gap: 4,
                opacity: interpolate(frame, [itemStart, itemStart + 10], [0, 1], {
                  extrapolateLeft: "clamp",
                  extrapolateRight: "clamp",
                  easing: easings.outExpo,
                }),
              }}
            >
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                <span
                  style={{
                    fontFamily: MONO_FONT_FAMILY,
                    fontSize: 13,
                    fontWeight: 700,
                    color: theme.ink,
                  }}
                >
                  {item.id}
                </span>
                <span
                  style={{
                    fontFamily: MONO_FONT_FAMILY,
                    fontSize: 11,
                    color: theme.accent,
                  }}
                >
                  {isHealth ? "configured" : item.conn}
                </span>
              </div>
              <div style={{ fontSize: 12, color: theme.inkMuted }}>{item.detail}</div>
            </div>
          );
        })}
      </div>

      <div
        style={{
          display: "flex",
          flexWrap: "wrap",
          gap: 8,
          paddingTop: 10,
          borderTop: `1px solid ${theme.line}`,
        }}
      >
        <StatusBadge
          label="Webhook: SHA-256 hint + gateway fetch-back"
          themeMode={themeMode}
          tone="neutral"
        />
        <StatusBadge
          label={isHealth ? "CSP: frame-ancestors 'none' · no-referrer" : "0 env tokens inside VM"}
          themeMode={themeMode}
          tone="emerald"
        />
      </div>
    </CardSurface>
  );
};
