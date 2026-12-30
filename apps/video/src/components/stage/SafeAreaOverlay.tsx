import type React from "react";
import { AbsoluteFill } from "remotion";
import type { AspectRatio } from "../../lib/timeline";
import { MONO_FONT_FAMILY, getSafeZoneBounds } from "../../theme";

export type SafeAreaOverlayProps = {
  readonly enabled: boolean;
  readonly aspect: AspectRatio;
};

export const SafeAreaOverlay: React.FC<SafeAreaOverlayProps> = ({ enabled, aspect }) => {
  if (!enabled) {
    return null;
  }
  const box = getSafeZoneBounds(aspect);
  return (
    <AbsoluteFill style={{ pointerEvents: "none", zIndex: 99 }}>
      <div
        style={{
          position: "absolute",
          left: box.left,
          top: box.top,
          width: box.width,
          height: box.height,
          border: "2px dashed rgba(16, 185, 129, 0.8)",
          boxSizing: "border-box",
        }}
      >
        <span
          style={{
            position: "absolute",
            top: 6,
            right: 8,
            fontFamily: MONO_FONT_FAMILY,
            fontSize: 11,
            padding: "2px 6px",
            borderRadius: 4,
            backgroundColor: "rgba(13, 15, 20, 0.85)",
            color: "#10B981",
          }}
        >
          SAFE ZONE {aspect} ({box.width}x{box.height})
        </span>
      </div>
    </AbsoluteFill>
  );
};
