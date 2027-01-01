import type React from "react";
import { ThreeCanvas } from "@remotion/three";
import { AbsoluteFill, interpolate, spring, useCurrentFrame, useVideoConfig } from "remotion";
import { easings } from "../../theme";

export type ThreeResolveAccentProps = {
  readonly width: number;
  readonly height: number;
  readonly durationInFrames?: number;
};

const PRISM_SPECS = [
  { angle: 0.2, startR: 5.6, endR: 3.45, color: "#10B981", scale: 0.34 },
  { angle: 1.5, startR: 5.8, endR: 3.65, color: "#059669", scale: 0.28 },
  { angle: 2.7, startR: 5.5, endR: 3.55, color: "#D1FAE5", scale: 0.36 },
  { angle: 3.9, startR: 5.7, endR: 3.48, color: "#047857", scale: 0.26 },
  { angle: 5.1, startR: 5.6, endR: 3.62, color: "#A7F3D0", scale: 0.32 },
] as const;

export const ThreeResolveAccent: React.FC<ThreeResolveAccentProps> = ({
  width,
  height,
  durationInFrames = 90,
}) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();

  if (frame > durationInFrames) {
    return null;
  }

  const converge = spring({
    frame,
    fps,
    config: { damping: 24, stiffness: 120, mass: 1.0 },
  });
  const fadeOut = interpolate(frame, [66, durationInFrames], [1, 0], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
    easing: easings.outQuint,
  });
  const aspectFactor = width > height ? 1.15 : 0.84;
  const ringScale = interpolate(converge, [0, 1], [1.52, 0.98]);

  return (
    <AbsoluteFill style={{ pointerEvents: "none", opacity: fadeOut * 0.85 }}>
      <ThreeCanvas
        width={width}
        height={height}
        camera={{ position: [0, 0, 9.8], fov: 38 }}
        gl={{ alpha: true, antialias: true }}
      >
        <ambientLight intensity={0.92} />
        <directionalLight position={[5, 8, 6]} intensity={1.05} color="#FFFFFF" />
        <directionalLight position={[-6, -3, 5]} intensity={0.5} color="#A7F3D0" />

        <group scale={aspectFactor}>
          <mesh rotation={[0.1 + frame * 0.006, -0.08 + frame * 0.008, 0.08]} scale={ringScale}>
            <torusGeometry args={[4.1, 0.075, 24, 96]} />
            <meshStandardMaterial
              color="#10B981"
              roughness={0.28}
              metalness={0.18}
              transparent
              opacity={0.62}
            />
          </mesh>

          <mesh rotation={[-0.14 + frame * 0.005, 0.12 - frame * 0.006, 0.35]} scale={ringScale * 1.12}>
            <torusGeometry args={[4.35, 0.04, 20, 96]} />
            <meshStandardMaterial
              color="#D1CCC0"
              roughness={0.35}
              metalness={0.12}
              transparent
              opacity={0.85}
            />
          </mesh>

          {PRISM_SPECS.map((p, i) => {
            const r = interpolate(converge, [0, 1], [p.startR, p.endR]);
            const theta = p.angle + frame * 0.012;
            const s = p.scale * interpolate(fadeOut, [0, 1], [0.4, 1]);
            return (
              <mesh
                key={p.angle}
                position={[Math.cos(theta) * r, Math.sin(theta) * r * 0.62, -0.4 - (i % 2) * 0.5]}
                rotation={[frame * 0.02 + i, frame * 0.03, i * 0.4]}
                scale={[s, s, s]}
              >
                <octahedronGeometry args={[0.8, 0]} />
                <meshStandardMaterial color={p.color} roughness={0.25} metalness={0.12} />
              </mesh>
            );
          })}
        </group>
      </ThreeCanvas>
    </AbsoluteFill>
  );
};
