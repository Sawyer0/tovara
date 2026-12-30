import type React from "react";
import { interpolate, useCurrentFrame } from "remotion";
import type { AspectRatio } from "../../lib/timeline";
import { MONO_FONT_FAMILY, easings, getTheme, type ThemeMode } from "../../theme";
import { CardSurface, StatusBadge } from "../stage";

export type SlackApprovalCardProps = {
  readonly aspect: AspectRatio;
  readonly themeMode: ThemeMode;
  readonly stage?: "draft" | "approve" | "autopilot";
  readonly enterFrame?: number;
};

const SIZES = [
  { size: "S", chest: "55.0 cm", qty: 14 },
  { size: "M", chest: "58.0 cm", qty: 11 },
  { size: "L", chest: "61.0 cm", qty: 7 },
] as const;

export const SlackApprovalCard: React.FC<SlackApprovalCardProps> = ({
  aspect,
  themeMode,
  stage = "approve",
  enterFrame = 4,
}) => {
  const frame = useCurrentFrame();
  const theme = getTheme(themeMode);

  const badgeLabel =
    stage === "draft"
      ? "DRAFT_PARSED V1"
      : stage === "approve"
        ? "APPROVED V1 · LIVE IG ARMED"
        : "PAID_TURNKEY · MAX_STEPS=2";

  return (
    <CardSurface
      enterFrame={enterFrame}
      padding={aspect === "16x9" ? 22 : 20}
      rightSlot={
        <StatusBadge
          label={badgeLabel}
          pulseDot
          themeMode={themeMode}
          tone={stage === "draft" ? "amber" : "emerald"}
        />
      }
      subtitle="Slack Block Kit · #tovara-drops · Appless Founder Workflow"
      themeMode={themeMode}
      title={
        stage === "autopilot"
          ? "Bounded Turnkey Autopilot + 180s Dead-Man SLA"
          : "1-Click Slack Size-Table Capability Approval"
      }
      tone={stage === "draft" ? "amber" : "emerald"}
    >
      <div
        style={{
          display: "grid",
          gridTemplateColumns: "1fr 1fr 1fr",
          gap: 10,
          marginBottom: 12,
        }}
      >
        {SIZES.map((row) => (
          <div
            key={row.size}
            style={{
              backgroundColor: theme.surfaceSubtle,
              border: `1px solid ${theme.line}`,
              borderRadius: 10,
              padding: "10px 12px",
              textAlign: "center",
            }}
          >
            <div style={{ fontSize: 16, fontWeight: 800, color: theme.ink }}>Size {row.size}</div>
            <div
              style={{
                fontFamily: MONO_FONT_FAMILY,
                fontSize: 13,
                fontWeight: 700,
                color: theme.accent,
                marginTop: 2,
              }}
            >
              {row.chest}
            </div>
            <div style={{ fontFamily: MONO_FONT_FAMILY, fontSize: 11, color: theme.inkMuted }}>
              qty: {row.qty}
            </div>
          </div>
        ))}
      </div>

      {stage === "autopilot" ? (
        <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
          <div
            style={{
              backgroundColor: theme.codeBg,
              border: `1px solid ${theme.line}`,
              borderRadius: 12,
              padding: "11px 14px",
              display: "flex",
              justifyContent: "space-between",
              alignItems: "center",
            }}
          >
            <div>
              <div style={{ fontFamily: MONO_FONT_FAMILY, fontSize: 12, color: theme.accent }}>
                turnkey_client · llm Connector (max_steps = 2)
              </div>
              <div style={{ fontSize: 13, color: theme.ink, marginTop: 3 }}>
                Core MCP stays 100% LLM-free · policy_gate enforces ±0.2 cm grounding
              </div>
            </div>
            <StatusBadge label="14s / 180s SLA" themeMode={themeMode} tone="emerald" />
          </div>

          <div
            style={{
              backgroundColor: theme.surfaceSubtle,
              border: `1px solid ${theme.line}`,
              borderRadius: 12,
              padding: "11px 14px",
              display: "flex",
              justifyContent: "space-between",
              alignItems: "center",
            }}
          >
            <div>
              <div style={{ fontSize: 13, fontWeight: 700, color: theme.ink }}>
                Instant Slack Kill Switch &amp; Epoch Fencing
              </div>
              <div style={{ fontFamily: MONO_FONT_FAMILY, fontSize: 11, color: theme.inkMuted }}>
                session_epoch: 4 · revokes in-flight replies atomically
              </div>
            </div>
            <StatusBadge label="EPOCH FENCED" themeMode={themeMode} tone="amber" />
          </div>
        </div>
      ) : (
        <div style={{ display: "flex", flexDirection: "column", gap: 9 }}>
          <div
            style={{
              backgroundColor: theme.codeBg,
              border: `1px solid ${theme.line}`,
              borderRadius: 11,
              padding: "10px 13px",
            }}
          >
            <div style={{ fontFamily: MONO_FONT_FAMILY, fontSize: 11, color: theme.inkMuted }}>
              STEP 1 · SLACK LINK UNFURLER SAFE
            </div>
            <div style={{ fontFamily: MONO_FONT_FAMILY, fontSize: 13, color: theme.ink, marginTop: 2 }}>
              GET /actions/act_7d2a -&gt; Read-Only Preview (0 state mutation)
            </div>
          </div>

          <div
            style={{
              backgroundColor: stage === "approve" ? theme.accentSoft : theme.surfaceSubtle,
              border: `1px solid ${stage === "approve" ? theme.accent : theme.line}`,
              borderRadius: 11,
              padding: "11px 13px",
              opacity: interpolate(frame, [enterFrame + 10, enterFrame + 24], [0.55, 1], {
                extrapolateLeft: "clamp",
                extrapolateRight: "clamp",
                easing: easings.outExpo,
              }),
            }}
          >
            <div style={{ fontFamily: MONO_FONT_FAMILY, fontSize: 11, color: theme.accent }}>
              STEP 2 · EXPLICIT POST REDEMPTION
            </div>
            <div style={{ fontFamily: MONO_FONT_FAMILY, fontSize: 13, fontWeight: 700, color: theme.ink, marginTop: 2 }}>
              POST /actions/act_7d2a -&gt; approved v1 · Live IG Replies Armed
            </div>
          </div>
        </div>
      )}
    </CardSurface>
  );
};
