import type React from "react";
import { Composition } from "remotion";
import { VideoPropsSchema } from "../schema";
import { DropDayFlagship16x9, DropDayFlagship9x16 } from "./s30/DropDayFlagship";
import {
  TurnkeySlackAutopilot16x9,
  TurnkeySlackAutopilot9x16,
} from "./s30/TurnkeySlackAutopilot";

export const Compositions30: React.FC = () => {
  return (
    <>
      <Composition
        component={DropDayFlagship16x9}
        defaultProps={{
          soundEnabled: true,
          themeMode: "dark",
          ctaUrl: "github.com/Sawyer0/tovara",
          ctaLabel: "Deploy on Fly Sprites",
          subCopy: "Free BYO-AI MCP · Zero secrets on the Sprite",
          safeAreaGuide: false,
        }}
        durationInFrames={900}
        fps={30}
        height={1080}
        id="DropDayFlagship-16x9"
        schema={VideoPropsSchema}
        width={1920}
      />
      <Composition
        component={DropDayFlagship9x16}
        defaultProps={{
          soundEnabled: true,
          themeMode: "dark",
          ctaUrl: "github.com/Sawyer0/tovara",
          ctaLabel: "Deploy on Fly Sprites",
          subCopy: "Free BYO-AI MCP · Zero secrets on the Sprite",
          safeAreaGuide: false,
        }}
        durationInFrames={900}
        fps={30}
        height={1920}
        id="DropDayFlagship-9x16"
        schema={VideoPropsSchema}
        width={1080}
      />
      <Composition
        component={TurnkeySlackAutopilot16x9}
        defaultProps={{
          soundEnabled: true,
          themeMode: "dark",
          ctaUrl: "github.com/Sawyer0/tovara",
          ctaLabel: "Deploy on Fly Sprites",
          subCopy: "Free BYO-AI MCP · Zero secrets on the Sprite",
          safeAreaGuide: false,
        }}
        durationInFrames={900}
        fps={30}
        height={1080}
        id="TurnkeySlackAutopilot-16x9"
        schema={VideoPropsSchema}
        width={1920}
      />
      <Composition
        component={TurnkeySlackAutopilot9x16}
        defaultProps={{
          soundEnabled: true,
          themeMode: "dark",
          ctaUrl: "github.com/Sawyer0/tovara",
          ctaLabel: "Deploy on Fly Sprites",
          subCopy: "Free BYO-AI MCP · Zero secrets on the Sprite",
          safeAreaGuide: false,
        }}
        durationInFrames={900}
        fps={30}
        height={1920}
        id="TurnkeySlackAutopilot-9x16"
        schema={VideoPropsSchema}
        width={1080}
      />
    </>
  );
};
