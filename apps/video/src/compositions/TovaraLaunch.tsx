import type React from "react";
import { TransitionSeries, linearTiming } from "@remotion/transitions";
import { slide } from "@remotion/transitions/slide";
import { AbsoluteFill, useVideoConfig } from "remotion";
import { AudioLayer, type AudioSfxEvent, SafeAreaOverlay } from "../components/motion";
import { type AspectRatio, buildTimeline } from "../lib/timeline";
import {
  Beat1DropRush,
  Beat2ConnectAi,
  Beat3ShopifySlack,
  Beat4LiveReplySale,
  Beat5SupportHandoff,
  Beat6OwnerPayoff,
  Beat7EndCard,
} from "../scenes";
import type { VideoProps } from "../schema";
import { DAYLIGHT_THEME } from "../theme";

const TIMELINE = buildTimeline("TovaraLaunch");
const [S0, S1, S2, S3, S4, S5, S6] = TIMELINE.scenes;
const T0 = TIMELINE.transitions[0] ?? 12;

export const LAUNCH_SFX: readonly AudioSfxEvent[] = [
  { cue: "pop.wav", atFrame: S0.masterStart + 4, volume: 0.72, name: "b1-burst" },
  { cue: "pop.wav", atFrame: S0.masterStart + 68, volume: 0.52, name: "b1-comment-1" },
  { cue: "pop.wav", atFrame: S0.masterStart + 86, volume: 0.52, name: "b1-comment-2" },
  { cue: "pop.wav", atFrame: S0.masterStart + 104, volume: 0.52, name: "b1-comment-3" },
  { cue: "whoosh.wav", atFrame: S1.masterStart, volume: 0.65, name: "cut-b1-b2" },
  { cue: "click.wav", atFrame: S1.masterStart + 130, volume: 0.9, name: "b2-claude-add" },
  { cue: "approve-chime.wav", atFrame: S1.masterStart + 134, volume: 0.76, name: "b2-connected" },
  { cue: "whoosh.wav", atFrame: S2.masterStart, volume: 0.65, name: "cut-b2-b3" },
  { cue: "whoosh.wav", atFrame: S2.masterStart + 102, volume: 0.5, name: "b3-slack-in" },
  { cue: "click.wav", atFrame: S2.masterStart + 148, volume: 0.9, name: "b3-slack-tap" },
  { cue: "approve-chime.wav", atFrame: S2.masterStart + 151, volume: 0.8, name: "b3-drop-live" },
  { cue: "whoosh.wav", atFrame: S3.masterStart, volume: 0.65, name: "cut-b3-b4" },
  { cue: "pop.wav", atFrame: S3.masterStart + 32, volume: 0.62, name: "b4-ig-reply" },
  { cue: "click.wav", atFrame: S3.masterStart + 117, volume: 0.9, name: "b4-cart-tap" },
  { cue: "order-ding.wav", atFrame: S3.masterStart + 125, volume: 0.88, name: "b4-order-1042" },
  { cue: "whoosh.wav", atFrame: S4.masterStart, volume: 0.65, name: "cut-b4-b5" },
  { cue: "soft-step.wav", atFrame: S4.masterStart + 92, volume: 0.78, name: "b5-step-back" },
  { cue: "pop.wav", atFrame: S4.masterStart + 110, volume: 0.55, name: "b5-maya-reply" },
  { cue: "whoosh.wav", atFrame: S5.masterStart, volume: 0.65, name: "cut-b5-b6" },
  { cue: "pop.wav", atFrame: S5.masterStart + 28, volume: 0.48, name: "b6-tile-1" },
  { cue: "pop.wav", atFrame: S5.masterStart + 43, volume: 0.48, name: "b6-tile-2" },
  { cue: "pop.wav", atFrame: S5.masterStart + 58, volume: 0.48, name: "b6-tile-3" },
  { cue: "pop.wav", atFrame: S5.masterStart + 73, volume: 0.48, name: "b6-tile-4" },
  { cue: "approve-chime.wav", atFrame: S5.masterStart + 150, volume: 0.68, name: "b6-net-lock" },
  { cue: "whoosh.wav", atFrame: S6.masterStart, volume: 0.68, name: "cut-b6-b7" },
  { cue: "approve-chime.wav", atFrame: S6.masterStart + 102, volume: 0.82, name: "b7-resolve" },
];

export const TovaraLaunch: React.FC<VideoProps> = (props) => {
  const { width, height } = useVideoConfig();
  const aspect: AspectRatio = width >= height ? "16x9" : "9x16";
  const { soundEnabled, safeAreaGuide, debugClicks } = props;

  return (
    <AbsoluteFill style={{ backgroundColor: DAYLIGHT_THEME.bg }}>
      <TransitionSeries>
        <TransitionSeries.Sequence name="DropRush" durationInFrames={S0.seqDur}>
          <Beat1DropRush aspect={aspect} durationInFrames={S0.seqDur} />
        </TransitionSeries.Sequence>
        <TransitionSeries.Transition
          presentation={slide({ direction: "from-right" })}
          timing={linearTiming({ durationInFrames: T0 })}
        />
        <TransitionSeries.Sequence name="ConnectAi" durationInFrames={S1.seqDur}>
          <Beat2ConnectAi
            aspect={aspect}
            durationInFrames={S1.seqDur}
            tIn={S1.tIn}
            debugClicks={debugClicks}
          />
        </TransitionSeries.Sequence>
        <TransitionSeries.Transition
          presentation={slide({ direction: "from-right" })}
          timing={linearTiming({ durationInFrames: T0 })}
        />
        <TransitionSeries.Sequence name="ShopifySlack" durationInFrames={S2.seqDur}>
          <Beat3ShopifySlack
            aspect={aspect}
            durationInFrames={S2.seqDur}
            tIn={S2.tIn}
            debugClicks={debugClicks}
          />
        </TransitionSeries.Sequence>
        <TransitionSeries.Transition
          presentation={slide({ direction: "from-right" })}
          timing={linearTiming({ durationInFrames: T0 })}
        />
        <TransitionSeries.Sequence name="LiveReplySale" durationInFrames={S3.seqDur}>
          <Beat4LiveReplySale
            aspect={aspect}
            durationInFrames={S3.seqDur}
            tIn={S3.tIn}
            debugClicks={debugClicks}
          />
        </TransitionSeries.Sequence>
        <TransitionSeries.Transition
          presentation={slide({ direction: "from-right" })}
          timing={linearTiming({ durationInFrames: T0 })}
        />
        <TransitionSeries.Sequence name="SupportHandoff" durationInFrames={S4.seqDur}>
          <Beat5SupportHandoff aspect={aspect} durationInFrames={S4.seqDur} tIn={S4.tIn} />
        </TransitionSeries.Sequence>
        <TransitionSeries.Transition
          presentation={slide({ direction: "from-right" })}
          timing={linearTiming({ durationInFrames: T0 })}
        />
        <TransitionSeries.Sequence name="OwnerPayoff" durationInFrames={S5.seqDur}>
          <Beat6OwnerPayoff aspect={aspect} durationInFrames={S5.seqDur} tIn={S5.tIn} />
        </TransitionSeries.Sequence>
        <TransitionSeries.Transition
          presentation={slide({ direction: "from-right" })}
          timing={linearTiming({ durationInFrames: T0 })}
        />
        <TransitionSeries.Sequence name="EndCard" durationInFrames={S6.seqDur}>
          <Beat7EndCard aspect={aspect} durationInFrames={S6.seqDur} tIn={S6.tIn} props={props} />
        </TransitionSeries.Sequence>
      </TransitionSeries>

      <AudioLayer
        soundEnabled={soundEnabled}
        totalFrames={TIMELINE.totalFrames}
        bedCue="tovara-bright-pop.wav"
        events={LAUNCH_SFX}
      />
      <SafeAreaOverlay enabled={safeAreaGuide} aspect={aspect} />
    </AbsoluteFill>
  );
};
