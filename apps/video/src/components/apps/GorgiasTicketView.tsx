import type React from "react";
import { interpolate } from "remotion";
import { STORY } from "../../data/story";
import type { AspectRatio } from "../../lib/timeline";
import { APP_COLORS, DAYLIGHT_THEME, easings } from "../../theme";
import { GorgiasIcon } from "./AppIcons";
import { CheckCircleIcon } from "./ChromeIcons";
import { GorgiasSidebarPanel } from "./GorgiasSidebarPanel";

export type GorgiasTicketViewProps = {
  readonly aspect: AspectRatio;
  readonly stepBackProgress: number;
  readonly mayaReplyProgress: number;
};

const QUEUE_ROWS = [
  { name: "Jordan Lee", sub: "Order #1042 exchange", active: true },
  { name: "Chris Park", sub: "Shipping ETA", active: false },
  { name: "Tessa Bloom", sub: "Size M notify", active: false },
] as const;

export const GorgiasTicketView: React.FC<GorgiasTicketViewProps> = ({
  aspect,
  stepBackProgress,
  mayaReplyProgress,
}) => {
  const isWide = aspect === "16x9";
  const steppedBack = stepBackProgress > 0.35;
  const replyLift = interpolate(mayaReplyProgress, [0, 1], [22, 0], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
    easing: easings.outQuint,
  });

  return (
    <div
      style={{
        width: isWide ? 1240 : 828,
        height: isWide ? 640 : 790,
        borderRadius: 22,
        backgroundColor: "#FFFFFF",
        border: `1px solid ${DAYLIGHT_THEME.line}`,
        boxShadow: DAYLIGHT_THEME.shadowWindow,
        overflow: "hidden",
        display: "flex",
        flexDirection: isWide ? "row" : "column",
      }}
    >
      {isWide ? (
        <aside
          style={{
            width: 242,
            backgroundColor: "#F8FAFC",
            borderRight: `1px solid ${DAYLIGHT_THEME.line}`,
            padding: "20px 14px",
            display: "flex",
            flexDirection: "column",
            gap: 12,
            flexShrink: 0,
            boxSizing: "border-box",
          }}
        >
          <div style={{ display: "flex", alignItems: "center", gap: 8, paddingInline: 6 }}>
            <GorgiasIcon size={24} />
            <span style={{ fontSize: 17, fontWeight: 800, color: DAYLIGHT_THEME.ink }}>Gorgias</span>
          </div>
          <div style={{ fontSize: 12, fontWeight: 700, color: DAYLIGHT_THEME.inkSubtle, paddingInline: 6, marginTop: 4 }}>
            OPEN TICKETS (4)
          </div>
          {QUEUE_ROWS.map((row) => (
            <div
              key={row.name}
              style={{
                padding: "11px 12px",
                borderRadius: 12,
                backgroundColor: row.active ? "#FFFFFF" : "transparent",
                border: row.active ? `1px solid ${DAYLIGHT_THEME.lineStrong}` : "1px solid transparent",
                boxShadow: row.active ? "0 2px 8px rgba(17,19,24,0.06)" : "none",
              }}
            >
              <div style={{ fontSize: 14, fontWeight: 700, color: DAYLIGHT_THEME.ink }}>{row.name}</div>
              <div style={{ fontSize: 12.5, color: DAYLIGHT_THEME.inkMuted, marginTop: 2 }}>{row.sub}</div>
            </div>
          ))}
        </aside>
      ) : null}

      <div style={{ flex: 1, display: "flex", flexDirection: "column", backgroundColor: "#FFFFFF" }}>
        <div
          style={{
            padding: "16px 22px",
            borderBottom: `1px solid ${DAYLIGHT_THEME.line}`,
            display: "flex",
            alignItems: "center",
            justifyContent: "space-between",
            gap: 10,
          }}
        >
          <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
            {!isWide ? <GorgiasIcon size={22} /> : null}
            <div>
              <div style={{ fontSize: 17, fontWeight: 800, color: DAYLIGHT_THEME.ink }}>
                {STORY.gorgias.customer}
              </div>
              <div style={{ fontSize: 12.5, color: DAYLIGHT_THEME.inkMuted }}>
                {STORY.gorgias.ticketSubject}
              </div>
            </div>
          </div>

          <div
            style={{
              display: "inline-flex",
              alignItems: "center",
              gap: 6,
              padding: "7px 12px",
              borderRadius: 999,
              backgroundColor: steppedBack ? "#EFF6FF" : "#ECFDF5",
              color: steppedBack ? "#1D4ED8" : "#047857",
              border: `1px solid ${steppedBack ? "#BFDBFE" : "#A7F3D0"}`,
              fontSize: 13,
              fontWeight: 700,
              flexShrink: 0,
            }}
          >
            {steppedBack ? <CheckCircleIcon size={15} color="#2563EB" /> : null}
            <span>{steppedBack ? STORY.gorgias.chipDone : STORY.gorgias.chipIdle}</span>
          </div>
        </div>

        <div style={{ flex: 1, padding: isWide ? "24px 26px" : "22px 24px", display: "flex", flexDirection: "column", gap: 16 }}>
          <div style={{ alignSelf: "flex-start", maxWidth: "78%" }}>
            <div style={{ fontSize: 12, fontWeight: 700, color: DAYLIGHT_THEME.inkSubtle, marginBottom: 4 }}>
              {STORY.gorgias.customer} · 10:14 AM
            </div>
            <div style={{ padding: "13px 16px", borderRadius: "18px 18px 18px 6px", backgroundColor: "#F3F4F6", color: DAYLIGHT_THEME.ink, fontSize: 15, lineHeight: 1.4 }}>
              {STORY.gorgias.buyerMsg}
            </div>
          </div>

          {stepBackProgress > 0.04 ? (
            <div
              style={{
                padding: "11px 14px",
                borderRadius: 12,
                backgroundColor: APP_COLORS.gorgiasNote,
                border: `1px solid ${APP_COLORS.gorgiasNoteLine}`,
                fontSize: 13.5,
                fontWeight: 700,
                color: "#713F12",
                opacity: stepBackProgress,
              }}
            >
              {STORY.gorgias.noteTitle}: {STORY.gorgias.noteBody}
            </div>
          ) : null}

          {mayaReplyProgress > 0.02 ? (
            <div style={{ alignSelf: "flex-end", maxWidth: "80%", opacity: mayaReplyProgress, transform: `translate3d(0, ${replyLift.toFixed(1)}px, 0)` }}>
              <div style={{ fontSize: 12, fontWeight: 700, color: DAYLIGHT_THEME.inkSubtle, marginBottom: 4, textAlign: "right" }}>
                {STORY.gorgias.rep} (Support) · Just now
              </div>
              <div style={{ padding: "13px 16px", borderRadius: "18px 18px 6px 18px", backgroundColor: APP_COLORS.gorgiasBlue, color: "#FFFFFF", fontSize: 15, lineHeight: 1.4 }}>
                {STORY.gorgias.repMsg}
              </div>
            </div>
          ) : null}
        </div>
      </div>

      <GorgiasSidebarPanel stacked={!isWide} />
    </div>
  );
};
