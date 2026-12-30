import type React from "react";
import { interpolate, useCurrentFrame } from "remotion";
import type { AspectRatio } from "../../lib/timeline";
import { MONO_FONT_FAMILY, easings, getTheme, type ThemeMode } from "../../theme";
import { CardSurface, StatusBadge } from "../stage";

export type AttributionLedgerCardProps = {
  readonly aspect: AspectRatio;
  readonly themeMode: ThemeMode;
  readonly enterFrame?: number;
};

export const AttributionLedgerCard: React.FC<AttributionLedgerCardProps> = ({
  aspect,
  themeMode,
  enterFrame = 4,
}) => {
  const frame = useCurrentFrame();
  const theme = getTheme(themeMode);

  const netProgress = interpolate(frame, [enterFrame + 10, enterFrame + 38], [0, 1], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
    easing: easings.outExpo,
  });
  const netDollars = (75 * netProgress).toFixed(2);

  return (
    <CardSurface
      enterFrame={enterFrame}
      padding={aspect === "16x9" ? 24 : 20}
      rightSlot={
        <StatusBadge label="72H CLAWBACK VERIFIED" pulseDot themeMode={themeMode} tone="emerald" />
      }
      subtitle="Order #2001 · _agent_ref = attr_9f3c · integer minor units (_cents)"
      themeMode={themeMode}
      title="Honest Net Attribution Ledger"
      tone="emerald"
    >
      <div style={{ display: "flex", flexDirection: "column", gap: 10, marginBottom: 14 }}>
        <div
          style={{
            display: "flex",
            justifyContent: "space-between",
            alignItems: "center",
            backgroundColor: theme.surfaceSubtle,
            border: `1px solid ${theme.line}`,
            borderRadius: 12,
            padding: "12px 15px",
          }}
        >
          <div>
            <div style={{ fontSize: 14, fontWeight: 700, color: theme.ink }}>
              Gross Attributed Shopify Order #2001
            </div>
            <div style={{ fontFamily: MONO_FONT_FAMILY, fontSize: 11, color: theme.inkMuted }}>
              Boxy Hoodie (Size L) · gross_cents: 12000
            </div>
          </div>
          <div
            style={{
              fontFamily: MONO_FONT_FAMILY,
              fontSize: 22,
              fontWeight: 800,
              color: theme.ink,
            }}
          >
            $120.00
          </div>
        </div>

        <div
          style={{
            display: "flex",
            justifyContent: "space-between",
            alignItems: "center",
            backgroundColor: theme.statusWarnSoft,
            border: `1px solid ${theme.statusWarn}`,
            borderRadius: 12,
            padding: "12px 15px",
          }}
        >
          <div>
            <div style={{ fontSize: 14, fontWeight: 700, color: theme.statusWarn }}>
              72h Partial Refund Clawback Deducted
            </div>
            <div style={{ fontFamily: MONO_FONT_FAMILY, fontSize: 11, color: theme.inkMuted }}>
              Shopify refund fetch-back · clawback_cents: 4500
            </div>
          </div>
          <div
            style={{
              fontFamily: MONO_FONT_FAMILY,
              fontSize: 22,
              fontWeight: 800,
              color: theme.statusWarn,
            }}
          >
            -$45.00
          </div>
        </div>

        <div
          style={{
            display: "flex",
            justifyContent: "space-between",
            alignItems: "center",
            backgroundColor: theme.accentSoft,
            border: `2px solid ${theme.accent}`,
            borderRadius: 14,
            padding: "14px 16px",
          }}
        >
          <div>
            <div style={{ fontSize: 15, fontWeight: 800, color: theme.accent }}>
              Verified Net Attributed Revenue
            </div>
            <div style={{ fontFamily: MONO_FONT_FAMILY, fontSize: 12, color: theme.ink }}>
              net_cents: 7500 · zero inflated GMV claims
            </div>
          </div>
          <div
            style={{
              fontFamily: MONO_FONT_FAMILY,
              fontSize: 30,
              fontWeight: 800,
              color: theme.accent,
            }}
          >
            ${netDollars}
          </div>
        </div>
      </div>

      <div style={{ display: "flex", flexDirection: "column", gap: 6 }}>
        <div
          style={{
            height: 10,
            borderRadius: 99,
            backgroundColor: theme.line,
            overflow: "hidden",
            display: "flex",
          }}
        >
          <div
            style={{
              width: `${(62.5 * netProgress).toFixed(1)}%`,
              backgroundColor: theme.accent,
            }}
          />
          <div
            style={{
              width: `${(37.5 * netProgress).toFixed(1)}%`,
              backgroundColor: theme.statusWarn,
            }}
          />
        </div>
        <div
          style={{
            display: "flex",
            justifyContent: "space-between",
            fontFamily: MONO_FONT_FAMILY,
            fontSize: 11,
            color: theme.inkMuted,
          }}
        >
          <span>NET RETAINED: 62.5% ($75.00)</span>
          <span>REFUND CLAWBACK: 37.5% ($45.00)</span>
        </div>
      </div>
    </CardSurface>
  );
};
