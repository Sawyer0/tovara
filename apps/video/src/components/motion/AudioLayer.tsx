import type React from "react";
import { Audio } from "@remotion/media";
import { interpolate, staticFile } from "remotion";
import audioCues from "../../data/audio-cues.json";
import { FPS, getCueStartFrame } from "../../lib/timeline";

export type AudioCueKey = keyof typeof audioCues;
export type SfxCueKey = Exclude<AudioCueKey, "tovara-bright-pop.wav">;

export type AudioSfxEvent = {
  readonly cue: SfxCueKey;
  readonly atFrame: number;
  readonly volume?: number;
  readonly name?: string;
};

export type AudioLayerProps = {
  readonly soundEnabled: boolean;
  readonly totalFrames: number;
  readonly bedCue?: AudioCueKey;
  readonly bedVolume?: number;
  readonly sfxVolume?: number;
  readonly includeBed?: boolean;
  readonly events?: readonly AudioSfxEvent[];
};

function clampGain(value: number, fallback: number): number {
  return Number.isFinite(value) ? Math.max(0, Math.min(1, value)) : fallback;
}

export const AudioLayer: React.FC<AudioLayerProps> = ({
  soundEnabled,
  totalFrames,
  bedCue = "tovara-bright-pop.wav",
  bedVolume = 0.86,
  sfxVolume = 0.34,
  includeBed = true,
  events = [],
}) => {
  if (!soundEnabled || !Number.isFinite(totalFrames) || totalFrames <= 0) {
    return null;
  }

  const safeTotal = Math.floor(totalFrames);
  if (safeTotal <= 0) {
    return null;
  }

  const bedMeta = audioCues[bedCue];
  const fadeIn = Math.min(6, Math.floor((safeTotal - 1) / 4));
  const fadeOut = Math.min(18, Math.floor((safeTotal - 1) / 4));
  const safeBed = clampGain(bedVolume, 0.86);
  const safeSfx = clampGain(sfxVolume, 0.34);

  return (
    <>
      {includeBed && bedMeta ? (
        <Audio
          durationInFrames={safeTotal}
          from={0}
          name={`Bed: ${bedCue}`}
          src={staticFile(bedMeta.file)}
          volume={(localFrame) =>
            interpolate(
              localFrame,
              [0, fadeIn, safeTotal - fadeOut, safeTotal],
              [0, safeBed, safeBed, 0],
              { extrapolateLeft: "clamp", extrapolateRight: "clamp" },
            )
          }
        />
      ) : null}

      {events.map((event, idx) => {
        if (!Object.hasOwn(audioCues, event.cue)) {
          return null;
        }
        const meta = audioCues[event.cue];
        const { startFrame, trimBeforeFrames } = getCueStartFrame(
          event.atFrame,
          meta.leadFrames30,
        );
        if (startFrame >= safeTotal) {
          return null;
        }
        const rawDurFrames = Math.max(1, Math.round(meta.durationSec * FPS));
        const playableFrames = Math.max(
          1,
          Math.min(rawDurFrames - trimBeforeFrames, safeTotal - startFrame),
        );
        const eventMult = event.volume === undefined ? 1 : clampGain(event.volume, 1);
        const gain = Math.max(0, Math.min(1, safeSfx * eventMult));

        return (
          <Audio
            durationInFrames={playableFrames}
            from={startFrame}
            key={`${event.cue}-${event.atFrame}-${idx}`}
            name={event.name ?? `SFX: ${event.cue}`}
            src={staticFile(meta.file)}
            trimBefore={trimBeforeFrames}
            volume={gain}
          />
        );
      })}
    </>
  );
};
