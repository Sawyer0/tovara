import type React from "react";
import { STORY } from "../../data/story";
import type { AspectRatio } from "../../lib/timeline";
import { APP_COLORS, DAYLIGHT_THEME } from "../../theme";
import { SlackIcon } from "./AppIcons";
import { CheckCircleIcon } from "./ChromeIcons";

export type SlackApproveCardProps = {
  readonly aspect: AspectRatio;
  readonly approvedProgress: number;
  readonly buttonPressed?: boolean;
};

export const SlackApproveCard: React.FC<SlackApproveCardProps> = ({
  aspect,
  approvedProgress,
  buttonPressed = false,
}) => {
  const isWide = aspect === "16x9";
  const isApproved = approvedProgress > 0.35;

  return (
    <div
      style={{
        width: isWide ? 520 : 800,
        borderRadius: 20,
        backgroundColor: "#FFFFFF",
        border: `1px solid ${DAYLIGHT_THEME.lineStrong}`,
        boxShadow: DAYLIGHT_THEME.shadowFloat,
        overflow: "hidden",
      }}
    >
      <div
        style={{
          backgroundColor: APP_COLORS.slackPurple,
          color: "#FFFFFF",
          padding: "13px 20px",
          display: "flex",
          alignItems: "center",
          justifyContent: "space-between",
        }}
      >
        <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
          <SlackIcon size={20} />
          <span style={{ fontSize: 16, fontWeight: 800 }}>{STORY.slack.channel}</span>
        </div>
        <span style={{ fontSize: 12, fontWeight: 600, opacity: 0.85 }}>3 members</span>
      </div>

      <div style={{ padding: isWide ? "22px 22px 24px" : "24px 26px 26px" }}>
        <div style={{ display: "flex", alignItems: "center", gap: 8, marginBottom: 12 }}>
          <div
            style={{
              width: 28,
              height: 28,
              borderRadius: 8,
              backgroundColor: "#111318",
              color: "#FFFFFF",
              fontSize: 13,
              fontWeight: 800,
              display: "flex",
              alignItems: "center",
              justifyContent: "center",
            }}
          >
            t.
          </div>
          <span style={{ fontSize: 15, fontWeight: 800, color: DAYLIGHT_THEME.ink }}>
            {STORY.slack.appName}
          </span>
          <span
            style={{
              fontSize: 10.5,
              fontWeight: 700,
              padding: "2px 6px",
              borderRadius: 4,
              backgroundColor: "#F3F0E9",
              color: DAYLIGHT_THEME.inkMuted,
            }}
          >
            APP
          </span>
          <span style={{ fontSize: 12, color: DAYLIGHT_THEME.inkSubtle, marginLeft: "auto" }}>10:02 AM</span>
        </div>

        <div
          style={{
            borderLeft: `4px solid ${isApproved ? "#059669" : APP_COLORS.slackGreen}`,
            paddingLeft: 14,
            display: "flex",
            flexDirection: "column",
            gap: 12,
          }}
        >
          <div>
            <div style={{ fontSize: 17, fontWeight: 800, color: DAYLIGHT_THEME.ink }}>
              {STORY.slack.title}
            </div>
            <div style={{ fontSize: 13.5, color: DAYLIGHT_THEME.inkMuted, marginTop: 3 }}>
              {STORY.slack.summary}
            </div>
          </div>

          <div
            style={{
              display: "grid",
              gridTemplateColumns: isWide ? "1fr" : "repeat(3, 1fr)",
              gap: 8,
              backgroundColor: DAYLIGHT_THEME.paper,
              padding: "10px 12px",
              borderRadius: 12,
              border: `1px solid ${DAYLIGHT_THEME.line}`,
              fontVariantNumeric: "tabular-nums",
            }}
          >
            {STORY.slack.rows.map((r) => (
              <div key={r.label} style={{ display: "flex", justifyContent: "space-between", flexDirection: isWide ? "row" : "column", gap: 4 }}>
                <span style={{ fontSize: 13, fontWeight: 700, color: DAYLIGHT_THEME.ink }}>{r.label}</span>
                <span style={{ fontSize: 13, color: DAYLIGHT_THEME.inkMuted }}>{r.value}</span>
              </div>
            ))}
          </div>

          <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
            <div
              style={{
                padding: "11px 20px",
                borderRadius: 10,
                backgroundColor: isApproved ? "#059669" : APP_COLORS.slackGreen,
                color: "#FFFFFF",
                fontSize: 15,
                fontWeight: 800,
                display: "inline-flex",
                alignItems: "center",
                gap: 7,
                transform: `scale(${buttonPressed ? 0.94 : 1})`,
              }}
            >
              {isApproved ? <CheckCircleIcon size={16} color="#FFFFFF" /> : null}
              <span>{isApproved ? STORY.slack.ctaDone : STORY.slack.ctaIdle}</span>
            </div>
            {!isApproved ? (
              <div
                style={{
                  padding: "11px 16px",
                  borderRadius: 10,
                  border: `1px solid ${DAYLIGHT_THEME.lineStrong}`,
                  fontSize: 14,
                  fontWeight: 700,
                  color: DAYLIGHT_THEME.ink,
                }}
              >
                Edit chart
              </div>
            ) : (
              <span style={{ fontSize: 13.5, fontWeight: 700, color: "#047857" }}>
                Answering comments now
              </span>
            )}
          </div>
        </div>
      </div>
    </div>
  );
};
