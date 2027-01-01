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
          border: "2px dashed rgba(5, 150, 105, 0.85)",
          boxSizing: "border-box",
        }}
      >
        <span
          style={{
            position: "absolute",
            top: 8,
            right: 10,
            fontFamily: MONO_FONT_FAMILY,
            fontSize: 13,
            fontWeight: 700,
            padding: "3px 8px",
            borderRadius: 6,
            backgroundColor: "rgba(17, 19, 24, 0.88)",
            color: "#34D399",
          }}
        >
          SAFE ZONE {aspect} ({box.width}x{box.height})
        </span>
      </div>
    </AbsoluteFill>
  );
};
