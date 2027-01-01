import type React from "react";
import { ThreeCanvas } from "@remotion/three";
import { AbsoluteFill, interpolate, spring, useCurrentFrame, useVideoConfig } from "remotion";
import { easings } from "../../theme";

export type ThreeBurstAccentProps = {
  readonly width: number;
  readonly height: number;
  readonly durationInFrames?: number;
};

const ORB_SPECS = [
  { angle: 0.4, radius: 3.1, z: -0.6, scale: 0.58, color: "#FB7185" },
  { angle: 1.9, radius: 3.5, z: -1.1, scale: 0.72, color: "#FECDD3" },
  { angle: 3.35, radius: 3.25, z: -0.4, scale: 0.5, color: "#E11D48" },
  { angle: 4.8, radius: 3.4, z: -1.2, scale: 0.66, color: "#FFFFFF" },
  { angle: 5.7, radius: 2.75, z: 0.1, scale: 0.36, color: "#FDA4AF" },
] as const;

export const ThreeBurstAccent: React.FC<ThreeBurstAccentProps> = ({
  width,
  height,
  durationInFrames = 42,
}) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();

  if (frame > durationInFrames) {
    return null;
  }

  const expand = spring({
    frame,
    fps,
    config: { damping: 20, stiffness: 170, mass: 0.9 },
  });
  const out = interpolate(frame, [28, durationInFrames], [1, 0], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
    easing: easings.outQuint,
  });
  const ringRotX = 0.52 + frame * 0.025;
  const ringRotY = -0.35 + frame * 0.04;
  const ringScale = (0.35 + expand * 0.95) * (0.9 + out * 0.1);
  const aspectFactor = width > height ? 1.15 : 0.78;

  return (
    <AbsoluteFill style={{ pointerEvents: "none", opacity: out }}>
      <ThreeCanvas
        width={width}
        height={height}
        camera={{ position: [0, 0, 7.6], fov: 40 }}
        gl={{ alpha: true, antialias: true }}
      >
        <ambientLight intensity={0.82} />
        <directionalLight position={[6, 7, 6]} intensity={1.15} color="#FFF7F5" />
        <directionalLight position={[-6, -4, 4]} intensity={0.45} color="#FECDD3" />

        <group scale={aspectFactor}>
          <mesh rotation={[ringRotX, ringRotY, 0.25]} scale={ringScale}>
            <torusGeometry args={[2.15, 0.22, 28, 72]} />
            <meshStandardMaterial color="#FB7185" roughness={0.34} metalness={0.08} />
          </mesh>

          <mesh rotation={[-ringRotX * 0.75, ringRotY * 1.15, 0.9]} scale={ringScale * 1.24}>
            <torusGeometry args={[2.45, 0.075, 20, 72]} />
            <meshStandardMaterial color="#E11D48" roughness={0.28} metalness={0.14} />
          </mesh>

          {ORB_SPECS.map((orb, i) => {
            const dist = orb.radius * (0.3 + expand * 0.76);
            const theta = orb.angle + frame * 0.018 * (i % 2 === 0 ? 1 : -1);
            const s = orb.scale * expand;
            return (
              <mesh
                key={orb.angle}
                position={[Math.cos(theta) * dist, Math.sin(theta) * dist * 0.72, orb.z]}
                rotation={[frame * 0.03 + i, frame * 0.04, 0]}
                scale={[s, s, s]}
              >
                {i % 2 === 0 ? (
                  <sphereGeometry args={[0.7, 28, 28]} />
                ) : (
                  <octahedronGeometry args={[0.76, 0]} />
                )}
                <meshStandardMaterial color={orb.color} roughness={0.26} metalness={0.1} />
              </mesh>
            );
          })}
        </group>
      </ThreeCanvas>
    </AbsoluteFill>
  );
};
