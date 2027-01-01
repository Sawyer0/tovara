import type React from "react";
import { Composition } from "remotion";
import "./lib/fonts";
import { TovaraLaunch } from "./compositions/TovaraLaunch";
import { FPS } from "./lib/timeline";
import { VideoPropsSchema } from "./schema";

export const RemotionRoot: React.FC = () => {
  return (
    <>
      <Composition
        id="TovaraLaunch-16x9"
        component={TovaraLaunch}
        durationInFrames={1200}
        fps={FPS}
        width={1920}
        height={1080}
        schema={VideoPropsSchema}
        defaultProps={{
          soundEnabled: true,
          ctaLabel: "Get early access",
          ctaUrl: "tovara.app",
          subCopy: "Works with any model FREE",
          trialCopy: "or sign up for a 7-day free trial",
          safeAreaGuide: false,
          debugClicks: false,
        }}
      />
      <Composition
        id="TovaraLaunch-9x16"
        component={TovaraLaunch}
        durationInFrames={1200}
        fps={FPS}
        width={1080}
        height={1920}
        schema={VideoPropsSchema}
        defaultProps={{
          soundEnabled: true,
          ctaLabel: "Get early access",
          ctaUrl: "tovara.app",
          subCopy: "Works with any model FREE",
          trialCopy: "or sign up for a 7-day free trial",
          safeAreaGuide: false,
          debugClicks: false,
        }}
      />
    </>
  );
};
