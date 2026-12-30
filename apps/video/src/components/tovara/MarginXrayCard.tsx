import type React from "react";
import { interpolate, useCurrentFrame } from "remotion";
import type { AspectRatio } from "../../lib/timeline";
import { MONO_FONT_FAMILY, easings, getTheme, type ThemeMode } from "../../theme";
import { CardSurface, StatusBadge } from "../stage";

export type MarginXrayCardProps = {
  readonly aspect: AspectRatio;
  readonly themeMode: ThemeMode;
  readonly focus?: "checks" | "provenance";
  readonly enterFrame?: number;
};

const XRAY_CHECKS = [
  {
    id: "size_curve_cash_trap",
    metric: "$14,800",
    note: "Trapped in dead XS / XXL SKU curves",
    tone: "amber" as const,
  },
  {
    id: "bracketing_and_fake_vips",
    metric: "$6,420",
    note: "Multi-size bracket return drain (60d)",
    tone: "amber" as const,
  },
  {
    id: "bad_fit_high_refund_skus",
    metric: "2.1x baseline",
    note: "Boxy Hoodie fit-related refund spike",
    tone: "danger" as const,
  },
  {
    id: "stalled_chargeback_exposure",
    metric: "5d+ scan stall",
    note: "3 unfulfilled drop orders flagged early",
    tone: "danger" as const,
  },
] as const;

export const MarginXrayCard: React.FC<MarginXrayCardProps> = ({
  aspect,
  themeMode,
  focus = "checks",
  enterFrame = 4,
}) => {
  const frame = useCurrentFrame();
  const theme = getTheme(themeMode);
  const isProv = focus === "provenance";

  return (
    <CardSurface
      enterFrame={enterFrame}
      padding={aspect === "16x9" ? 22 : 20}
      rightSlot={
        <StatusBadge
          label={isProv ? "PROVENANCE ENVELOPE" : "RUN_MARGIN_XRAY · 4 CHECKS"}
          pulseDot
          themeMode={themeMode}
          tone={isProv ? "emerald" : "amber"}
        />
      }
      subtitle="Read-Only Shopify 2026-10 · Deterministic integer_cents Math"
      themeMode={themeMode}
      title={isProv ? "Auditable ProvenanceEnvelope on Every Dollar" : "4-Check Shopify Margin X-Ray"}
      tone={isProv ? "emerald" : "amber"}
    >
      <div
        style={{
          display: "grid",
          gridTemplateColumns: "1fr 1fr",
          gap: 10,
          marginBottom: 12,
        }}
      >
        {XRAY_CHECKS.map((item, idx) => {
          const t0 = enterFrame + 5 + idx * 3;
          const color = item.tone === "danger" ? theme.statusDanger : theme.statusWarn;
          return (
            <div
              key={item.id}
              style={{
                backgroundColor: theme.surfaceSubtle,
                border: `1px solid ${theme.line}`,
                borderRadius: 12,
                padding: "11px 13px",
                opacity: interpolate(frame, [t0, t0 + 10], [0, 1], {
                  extrapolateLeft: "clamp",
                  extrapolateRight: "clamp",
                  easing: easings.outExpo,
                }),
              }}
            >
              <div
                style={{
                  fontFamily: MONO_FONT_FAMILY,
                  fontSize: 11,
                  color: theme.inkMuted,
                  marginBottom: 4,
                }}
              >
                {item.id}
              </div>
              <div
                style={{
                  fontFamily: MONO_FONT_FAMILY,
                  fontSize: aspect === "16x9" ? 21 : 19,
                  fontWeight: 800,
                  color,
                }}
              >
                {item.metric}
              </div>
              <div style={{ fontSize: 12, color: theme.ink, marginTop: 3 }}>{item.note}</div>
            </div>
          );
        })}
      </div>

      <div
        style={{
          backgroundColor: isProv ? theme.accentSoft : theme.codeBg,
          border: `1px solid ${isProv ? theme.accent : theme.line}`,
          borderRadius: 12,
          padding: "11px 14px",
          display: "flex",
          flexDirection: "column",
          gap: 6,
        }}
      >
        <div
          style={{
            display: "flex",
            justifyContent: "space-between",
            alignItems: "center",
            flexWrap: "wrap",
            gap: 8,
          }}
        >
          <span style={{ fontFamily: MONO_FONT_FAMILY, fontSize: 12, fontWeight: 700, color: theme.accent }}>
            ProvenanceEnvelope · confidence: &ldquo;verified&rdquo;
          </span>
          <span style={{ fontFamily: MONO_FONT_FAMILY, fontSize: 12, color: theme.ink }}>
            window_clamped_60d: true · sample_size: 42
          </span>
        </div>
        <div style={{ fontFamily: MONO_FONT_FAMILY, fontSize: 11, color: theme.inkMuted }}>
          formula_inputs: [&ldquo;orders_60d&rdquo;, &ldquo;refund_line_items&rdquo;, &ldquo;inventory_levels&rdquo;] · 0 LLM calls
        </div>
      </div>
    </CardSurface>
  );
};
