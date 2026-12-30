import type React from "react";
import { createContext, useContext } from "react";
import { AbsoluteFill, interpolate, useCurrentFrame, useVideoConfig } from "remotion";
import { FONT_FAMILY } from "../../theme";

export type StageContextValue = {
  readonly scale: number;
  readonly x: number;
  readonly y: number;
  readonly originX: number;
  readonly originY: number;
};

const StageContext = createContext<StageContextValue | null>(null);

export function useStage(): StageContextValue {
  return (
    useContext(StageContext) ?? {
      scale: 1,
      x: 0,
      y: 0,
      originX: 0,
      originY: 0,
    }
  );
}

export type StageProps = {
  readonly durationInFrames: number;
  readonly scaleFrom?: number;
  readonly scaleTo?: number;
  readonly panXFrom?: number;
  readonly panXTo?: number;
  readonly panYFrom?: number;
  readonly panYTo?: number;
  readonly children: React.ReactNode;
};

export const Stage: React.FC<StageProps> = ({
  durationInFrames,
  scaleFrom = 1.0,
  scaleTo = 1.042,
  panXFrom = -8,
  panXTo = 8,
  panYFrom = 5,
  panYTo = -5,
  children,
}) => {
  const frame = useCurrentFrame();
  const { width, height } = useVideoConfig();
  const maxFrame = Math.max(1, durationInFrames - 1);
  const ox = width / 2;
  const oy = height / 2;

  const scale = interpolate(frame, [0, maxFrame], [scaleFrom, scaleTo], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
    output: "perceptual-scale",
  });
  const x = interpolate(frame, [0, maxFrame], [panXFrom, panXTo], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
  });
  const y = interpolate(frame, [0, maxFrame], [panYFrom, panYTo], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
  });

  return (
    <AbsoluteFill style={{ overflow: "hidden", fontFamily: FONT_FAMILY }}>
      <StageContext.Provider value={{ scale, x, y, originX: ox, originY: oy }}>
        <AbsoluteFill
          style={{
            transform: `translate(${x.toFixed(2)}px, ${y.toFixed(2)}px) scale(${scale.toFixed(5)})`,
            transformOrigin: `${ox.toFixed(1)}px ${oy.toFixed(1)}px`,
          }}
        >
          {children}
        </AbsoluteFill>
      </StageContext.Provider>
    </AbsoluteFill>
  );
};

export type DepthProps = {
  readonly z: number;
  readonly style?: React.CSSProperties;
  readonly children: React.ReactNode;
};

export const Depth: React.FC<DepthProps> = ({ z, style, children }) => {
  const st = useStage();
  const s = st.scale || 1;
  const r = (1 + z * (s - 1)) / s;
  const u = ((z - 1) * st.x) / s;
  const v = ((z - 1) * st.y) / s;

  return (
    <AbsoluteFill
      style={{
        transform: `translate(${u.toFixed(2)}px, ${v.toFixed(2)}px) scale(${r.toFixed(5)})`,
        transformOrigin: `${st.originX.toFixed(1)}px ${st.originY.toFixed(1)}px`,
        ...style,
      }}
    >
      {children}
    </AbsoluteFill>
  );
};
