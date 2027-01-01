import type React from "react";
import { ThreeCanvas } from "@remotion/three";
import { AbsoluteFill, interpolate, useCurrentFrame } from "remotion";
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

  if (frame > durationInFrames) {
    return null;
  }

  const expand = interpolate(frame, [0, 30], [0, 1], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
    easing: easings.inOutCubic,
  });
  const out = interpolate(frame, [28, durationInFrames], [1, 0], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
    easing: easings.inOutCubic,
  });
  const ringRotX = 0.28 + frame * 0.014;
  const ringRotY = -0.22 + frame * 0.022;
  const ringScale = (0.96 + expand * 0.18) * (0.92 + out * 0.08);
  const aspectFactor = width > height ? 1.18 : 0.84;

  return (
    <AbsoluteFill style={{ pointerEvents: "none", opacity: out }}>
      <ThreeCanvas
        width={width}
        height={height}
        camera={{ position: [0, 0, 9.6], fov: 38 }}
        gl={{ alpha: true, antialias: true }}
      >
        <ambientLight intensity={0.92} />
        <directionalLight position={[6, 7, 6]} intensity={0.95} color="#FFFFFF" />
        <directionalLight position={[-6, -4, 4]} intensity={0.45} color="#FECDD3" />

        <group scale={aspectFactor}>
          <mesh rotation={[ringRotX, ringRotY, 0.15]} scale={ringScale}>
            <torusGeometry args={[3.35, 0.13, 28, 84]} />
            <meshStandardMaterial color="#FDA4AF" roughness={0.38} metalness={0.05} transparent opacity={0.78} />
          </mesh>

          <mesh rotation={[-ringRotX * 0.7, ringRotY * 1.1, 0.6]} scale={ringScale * 1.18}>
            <torusGeometry args={[3.65, 0.06, 20, 84]} />
            <meshStandardMaterial color="#FB7185" roughness={0.32} metalness={0.08} transparent opacity={0.72} />
          </mesh>

          {ORB_SPECS.map((orb, i) => {
            const dist = (orb.radius + 1.15) * (0.88 + expand * 0.14);
            const theta = orb.angle + frame * 0.012 * (i % 2 === 0 ? 1 : -1);
            const s = orb.scale * (0.82 + expand * 0.14);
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
