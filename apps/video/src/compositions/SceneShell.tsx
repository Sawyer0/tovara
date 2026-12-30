import type React from "react";
import type { AspectRatio } from "../lib/timeline";
import type { VideoProps } from "../schema";
import type { ThemeMode } from "../theme";
import {
  AtelierStage,
  MaskedHeadline,
  SafeZoneFrame,
  Stage,
  type ContinuityPlate,
} from "../components/stage";
import { EndCardCta } from "../components/tovara";

export type SceneShellProps = {
  readonly aspect: AspectRatio;
  readonly themeMode: ThemeMode;
  readonly durationInFrames: number;
  readonly plate?: ContinuityPlate;
  readonly accentTone?: "emerald" | "amber" | "danger";
  readonly tag: string;
  readonly stepLabel: string;
  readonly eyebrow: string;
  readonly title: string;
  readonly highlight?: string;
  readonly subtitle: string;
  readonly metrics?: React.ReactNode;
  readonly card: React.ReactNode;
  readonly panDirection?: 1 | -1;
};

export const SceneShell: React.FC<SceneShellProps> = ({
  aspect,
  themeMode,
  durationInFrames,
  plate = "drop-rack",
  accentTone = "emerald",
  tag,
  stepLabel,
  eyebrow,
  title,
  highlight,
  subtitle,
  metrics,
  card,
  panDirection = 1,
}) => {
  const isVertical = aspect === "9x16";

  return (
    <>
      <AtelierStage
        accentTone={accentTone}
        aspect={aspect}
        plate={plate}
        themeMode={themeMode}
      />
      <Stage
        durationInFrames={durationInFrames}
        panXFrom={-7 * panDirection}
        panXTo={7 * panDirection}
        panYFrom={5 * panDirection}
        panYTo={-5 * panDirection}
        scaleFrom={1.0}
        scaleTo={1.032}
      >
        <SafeZoneFrame
          aspect={aspect}
          stepLabel={stepLabel}
          tag={tag}
          themeMode={themeMode}
        >
          <div
            style={{
              flex: 1,
              padding: "6px 0",
              boxSizing: "border-box",
              display: isVertical ? "flex" : "grid",
              flexDirection: isVertical ? "column" : undefined,
              gridTemplateColumns: isVertical ? undefined : "560px 1fr",
              gap: isVertical ? 16 : 36,
              alignItems: isVertical ? "stretch" : "center",
              justifyContent: "center",
            }}
          >
            <div style={{ display: "flex", flexDirection: "column", gap: isVertical ? 14 : 20 }}>
              <MaskedHeadline
                aspect={aspect}
                compact={isVertical}
                eyebrow={eyebrow}
                highlight={highlight}
                subtitle={subtitle}
                themeMode={themeMode}
                title={title}
                tone={accentTone}
              />
              {!isVertical && metrics ? metrics : null}
            </div>

            <div style={{ display: "flex", flexDirection: "column", gap: 14 }}>
              {card}
              {isVertical && metrics ? metrics : null}
            </div>
          </div>
        </SafeZoneFrame>
      </Stage>
    </>
  );
};

export type CtaSceneShellProps = {
  readonly aspect: AspectRatio;
  readonly durationInFrames: number;
  readonly props: VideoProps;
  readonly stepLabel: string;
};

export const CtaSceneShell: React.FC<CtaSceneShellProps> = ({
  aspect,
  durationInFrames,
  props,
  stepLabel,
}) => {
  return (
    <>
      <AtelierStage
        accentTone="emerald"
        aspect={aspect}
        plate="sprite-vault"
        themeMode={props.themeMode}
      />
      <Stage
        durationInFrames={durationInFrames}
        panXFrom={-6}
        panXTo={6}
        panYFrom={4}
        panYTo={-4}
        scaleFrom={1.0}
        scaleTo={1.032}
      >
        <SafeZoneFrame
          aspect={aspect}
          stepLabel={stepLabel}
          tag="FLY.IO HACK-MAS 2026"
          themeMode={props.themeMode}
        >
          <div style={{ flex: 1, padding: "6px 0", display: "flex" }}>
            <EndCardCta aspect={aspect} props={props} />
          </div>
        </SafeZoneFrame>
      </Stage>
    </>
  );
};
