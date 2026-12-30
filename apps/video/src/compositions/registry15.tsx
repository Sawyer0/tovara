import type React from "react";
import { Composition } from "remotion";
import { VideoPropsSchema } from "../schema";
import { ShortMarginXray16x9, ShortMarginXray9x16 } from "./s15/ShortMarginXray";
import {
  ShortZeroSecretShield16x9,
  ShortZeroSecretShield9x16,
} from "./s15/ShortZeroSecretShield";

export const Compositions15: React.FC = () => {
  return (
    <>
      <Composition
        component={ShortZeroSecretShield16x9}
        defaultProps={{
          soundEnabled: true,
          themeMode: "dark",
          ctaUrl: "github.com/Sawyer0/tovara",
          ctaLabel: "Deploy on Fly Sprites",
          subCopy: "Free BYO-AI MCP · Zero secrets on the Sprite",
          safeAreaGuide: false,
        }}
        durationInFrames={450}
        fps={30}
        height={1080}
        id="ShortZeroSecretShield-16x9"
        schema={VideoPropsSchema}
        width={1920}
      />
      <Composition
        component={ShortZeroSecretShield9x16}
        defaultProps={{
          soundEnabled: true,
          themeMode: "dark",
          ctaUrl: "github.com/Sawyer0/tovara",
          ctaLabel: "Deploy on Fly Sprites",
          subCopy: "Free BYO-AI MCP · Zero secrets on the Sprite",
          safeAreaGuide: false,
        }}
        durationInFrames={450}
        fps={30}
        height={1920}
        id="ShortZeroSecretShield-9x16"
        schema={VideoPropsSchema}
        width={1080}
      />
      <Composition
        component={ShortMarginXray16x9}
        defaultProps={{
          soundEnabled: true,
          themeMode: "dark",
          ctaUrl: "github.com/Sawyer0/tovara",
          ctaLabel: "Deploy on Fly Sprites",
          subCopy: "Free BYO-AI MCP · Zero secrets on the Sprite",
          safeAreaGuide: false,
        }}
        durationInFrames={450}
        fps={30}
        height={1080}
        id="ShortMarginXray-16x9"
        schema={VideoPropsSchema}
        width={1920}
      />
      <Composition
        component={ShortMarginXray9x16}
        defaultProps={{
          soundEnabled: true,
          themeMode: "dark",
          ctaUrl: "github.com/Sawyer0/tovara",
          ctaLabel: "Deploy on Fly Sprites",
          subCopy: "Free BYO-AI MCP · Zero secrets on the Sprite",
          safeAreaGuide: false,
        }}
        durationInFrames={450}
        fps={30}
        height={1920}
        id="ShortMarginXray-9x16"
        schema={VideoPropsSchema}
        width={1080}
      />
    </>
  );
};
