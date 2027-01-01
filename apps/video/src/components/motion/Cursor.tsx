import type React from "react";
import { AbsoluteFill, interpolate, useCurrentFrame } from "remotion";
import { DAYLIGHT_THEME, easings } from "../../theme";

export type CursorWaypoint = {
  readonly frame: number;
  readonly x: number;
  readonly y: number;
};

export type CursorProps = {
  readonly waypoints: readonly CursorWaypoint[];
  readonly clickFrames?: readonly number[];
  readonly debugClicks?: boolean;
  readonly accentColor?: string;
};

function samplePoint(
  frame: number,
  waypoints: readonly CursorWaypoint[],
): { x: number; y: number } {
  const first = waypoints[0];
  if (!first) return { x: 0, y: 0 };
  if (frame <= first.frame) return { x: first.x, y: first.y };
  const last = waypoints[waypoints.length - 1];
  if (last && frame >= last.frame) return { x: last.x, y: last.y };

  for (let i = 0; i < waypoints.length - 1; i += 1) {
    const a = waypoints[i];
    const b = waypoints[i + 1];
    if (a && b && frame >= a.frame && frame <= b.frame) {
      const p = interpolate(frame, [a.frame, b.frame], [0, 1], {
        extrapolateLeft: "clamp",
        extrapolateRight: "clamp",
        easing: easings.inOutCubic,
      });
      const arc = Math.sin(Math.PI * p) * Math.min(22, Math.hypot(b.x - a.x, b.y - a.y) * 0.08);
      return {
        x: a.x + (b.x - a.x) * p,
        y: a.y + (b.y - a.y) * p - arc,
      };
    }
  }
  return { x: first.x, y: first.y };
}

export const Cursor: React.FC<CursorProps> = ({
  waypoints,
  clickFrames = [],
  debugClicks = false,
  accentColor = DAYLIGHT_THEME.accent,
}) => {
  const frame = useCurrentFrame();
  if (waypoints.length === 0) return null;

  const firstFrame = waypoints[0]?.frame ?? 0;
  const fadeIn = interpolate(frame, [firstFrame - 6, firstFrame + 2], [0, 1], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
  });
  if (fadeIn <= 0.01) return null;

  const pos = samplePoint(frame, waypoints);
  let pressScale = 1;
  for (const cf of clickFrames) {
    if (frame >= cf - 2 && frame <= cf + 6) {
      pressScale = interpolate(frame, [cf - 2, cf + 1, cf + 6], [1, 0.84, 1], {
        extrapolateLeft: "clamp",
        extrapolateRight: "clamp",
      });
    }
  }

  return (
    <AbsoluteFill style={{ pointerEvents: "none", zIndex: 45 }}>
      {clickFrames.map((cf) => {
        const dt = frame - cf;
        if (dt < 0 || dt > 16) return null;
        const cp = samplePoint(cf, waypoints);
        const r = interpolate(dt, [0, 16], [10, 46], {
          extrapolateLeft: "clamp",
          extrapolateRight: "clamp",
          easing: easings.outQuint,
        });
        const op = interpolate(dt, [0, 16], [0.65, 0], {
          extrapolateLeft: "clamp",
          extrapolateRight: "clamp",
        });
        return (
          <div
            key={`ripple-${cf}`}
            style={{
              position: "absolute",
              left: cp.x - r,
              top: cp.y - r,
              width: r * 2,
              height: r * 2,
              borderRadius: "50%",
              border: `3px solid ${accentColor}`,
              backgroundColor: `${accentColor}1A`,
              opacity: op,
            }}
          />
        );
      })}

      {debugClicks
        ? clickFrames.map((cf) => {
            const cp = samplePoint(cf, waypoints);
            return (
              <div
                key={`dbg-${cf}`}
                style={{
                  position: "absolute",
                  left: cp.x - 6,
                  top: cp.y - 6,
                  width: 12,
                  height: 12,
                  borderRadius: "50%",
                  border: "2px solid #E11D48",
                  backgroundColor: "rgba(225, 29, 72, 0.25)",
                }}
              />
            );
          })
        : null}

      <div
        style={{
          position: "absolute",
          left: pos.x - 4,
          top: pos.y - 3,
          opacity: fadeIn,
          transform: `scale(${pressScale.toFixed(3)})`,
          transformOrigin: "4px 3px",
          filter: "drop-shadow(0 8px 14px rgba(17, 19, 24, 0.28))",
        }}
      >
        <svg width="34" height="38" viewBox="0 0 28 32" fill="none">
          <path
            d="M3 2.5L23.5 16.2L14.2 17.7L18.4 27.6L14.1 29.4L9.9 19.6L3.2 25.4L3 2.5Z"
            fill="#111318"
            stroke="#FFFFFF"
            strokeWidth="2.4"
            strokeLinejoin="round"
          />
        </svg>
      </div>
    </AbsoluteFill>
  );
};
