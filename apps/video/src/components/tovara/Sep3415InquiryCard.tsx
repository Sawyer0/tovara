import type React from "react";
import { interpolate, useCurrentFrame } from "remotion";
import type { AspectRatio } from "../../lib/timeline";
import { MONO_FONT_FAMILY, easings, getTheme, type ThemeMode } from "../../theme";
import { CardSurface, StatusBadge } from "../stage";

export type Sep3415InquiryCardProps = {
  readonly aspect: AspectRatio;
  readonly themeMode: ThemeMode;
  readonly variant?: "rush" | "gate";
  readonly enterFrame?: number;
};

const GATE_CHECKS = [
  { key: "sku_size_tables", val: "L: chest 61.0 cm (±0.2 cm verified)" },
  { key: "live_inventory", val: "available_qty: 7 (> 0 required)" },
  { key: "promo_promise", val: "none (0 discount / refund claims)" },
  { key: "sqlite_cas", val: "awaiting_agent -> dispatching -> replied" },
] as const;

export const Sep3415InquiryCard: React.FC<Sep3415InquiryCardProps> = ({
  aspect,
  themeMode,
  variant = "gate",
  enterFrame = 4,
}) => {
  const frame = useCurrentFrame();
  const theme = getTheme(themeMode);
  const isRush = variant === "rush";

  return (
    <CardSurface
      enterFrame={enterFrame}
      padding={aspect === "16x9" ? 22 : 20}
      rightSlot={
        <StatusBadge
          label={isRush ? "48 COMMENTS / MIN" : "SEP-3415 · FREE_BYO_AI"}
          pulseDot
          themeMode={themeMode}
          tone={isRush ? "amber" : "emerald"}
        />
      }
      subtitle={
        isRush
          ? "IG Drop Comment Queue · Boxy Heavyweight Hoodie"
          : "io.modelcontextprotocol/events -> send_ig_sizing_reply"
      }
      themeMode={themeMode}
      title={isRush ? "Live Drop Sizing Flood + Cash Trap" : "SEP-3415 Event + Deterministic Policy Gate"}
      tone={isRush ? "amber" : "emerald"}
    >
      <div
        style={{
          backgroundColor: theme.surfaceSubtle,
          border: `1px solid ${theme.line}`,
          borderRadius: 12,
          padding: "12px 14px",
          marginBottom: 12,
        }}
      >
        <div
          style={{
            display: "flex",
            justifyContent: "space-between",
            fontFamily: MONO_FONT_FAMILY,
            fontSize: 11,
            color: theme.inkMuted,
            marginBottom: 5,
          }}
        >
          <span>@maya.chen · IG Comment (&lt; 7d window)</span>
          <span>SKU: BOXY-HD-BLK</span>
        </div>
        <div style={{ fontSize: 16, fontWeight: 700, color: theme.ink }}>
          &ldquo;5&apos;11 180 lbs - M or L in Boxy Hoodie?&rdquo;
        </div>
      </div>

      {isRush ? (
        <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
          <div
            style={{
              backgroundColor: theme.statusWarnSoft,
              border: `1px solid ${theme.statusWarn}`,
              borderRadius: 12,
              padding: "12px 14px",
              display: "flex",
              justifyContent: "space-between",
              alignItems: "center",
            }}
          >
            <div>
              <div style={{ fontSize: 13, fontWeight: 700, color: theme.statusWarn }}>
                SIZE-CURVE CASH TRAP DETECTED
              </div>
              <div style={{ fontSize: 13, color: theme.ink, marginTop: 2 }}>
                Dead XS / XXL overstock while M &amp; L buyers hesitate in comments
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
              $14,800
            </div>
          </div>
          <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
            <StatusBadge label="Unanswered fit DMs leak high-intent carts" themeMode={themeMode} tone="neutral" />
            <StatusBadge label="Bracketing returns: $6,420/60d" themeMode={themeMode} tone="amber" />
          </div>
        </div>
      ) : (
        <>
          <div
            style={{
              display: "grid",
              gridTemplateColumns: aspect === "16x9" ? "1fr 1fr" : "1fr",
              gap: 8,
              marginBottom: 12,
            }}
          >
            {GATE_CHECKS.map((chk, idx) => {
              const t0 = enterFrame + 8 + idx * 4;
              return (
                <div
                  key={chk.key}
                  style={{
                    backgroundColor: theme.codeBg,
                    border: `1px solid ${theme.line}`,
                    borderRadius: 10,
                    padding: "8px 11px",
                    opacity: interpolate(frame, [t0, t0 + 10], [0, 1], {
                      extrapolateLeft: "clamp",
                      extrapolateRight: "clamp",
                      easing: easings.outExpo,
                    }),
                  }}
                >
                  <div style={{ fontFamily: MONO_FONT_FAMILY, fontSize: 11, color: theme.accent }}>
                    PASS · {chk.key}
                  </div>
                  <div style={{ fontSize: 12, fontWeight: 600, color: theme.ink, marginTop: 2 }}>
                    {chk.val}
                  </div>
                </div>
              );
            })}
          </div>

          <div
            style={{
              backgroundColor: theme.accentSoft,
              border: `1px solid ${theme.accent}`,
              borderRadius: 12,
              padding: "10px 13px",
            }}
          >
            <div style={{ fontFamily: MONO_FONT_FAMILY, fontSize: 11, color: theme.accent }}>
              READ-ONLY SHOPIFY CART PERMALINK POSTED (0 ADMIN MUTATIONS)
            </div>
            <div
              style={{
                fontFamily: MONO_FONT_FAMILY,
                fontSize: 13,
                fontWeight: 700,
                color: theme.ink,
                marginTop: 4,
              }}
            >
              /cart/12345:1?attributes[_agent_ref]=attr_9f3c
            </div>
          </div>
        </>
      )}
    </CardSurface>
  );
};
