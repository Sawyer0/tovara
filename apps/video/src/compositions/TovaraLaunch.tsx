import type React from "react";
import { TransitionSeries, linearTiming } from "@remotion/transitions";
import { slide } from "@remotion/transitions/slide";
import { AbsoluteFill, useVideoConfig } from "remotion";
import { AudioLayer, type AudioSfxEvent, SafeAreaOverlay } from "../components/motion";
import { type AspectRatio, buildTimeline } from "../lib/timeline";
import { Beat1DropRush } from "../scenes/Beat1DropRush";
import { Beat2ConnectAi } from "../scenes/Beat2ConnectAi";
import type { VideoProps } from "../schema";
import { DAYLIGHT_THEME } from "../theme";

const TIMELINE = buildTimeline("TovaraLaunch");
const [S0, S1, S2, S3, S4, S5, S6] = TIMELINE.scenes;
const T0 = TIMELINE.transitions[0] ?? 12;

export const LAUNCH_SFX: readonly AudioSfxEvent[] = [
  { cue: "pop.wav", atFrame: S0.masterStart + 4, volume: 0.7, name: "beat1-burst" },
  { cue: "pop.wav", atFrame: S0.masterStart + 68, volume: 0.5, name: "ig-comment-1" },
  { cue: "pop.wav", atFrame: S0.masterStart + 88, volume: 0.5, name: "ig-comment-2" },
  { cue: "whoosh.wav", atFrame: S1.masterStart, volume: 0.65, name: "cut-b1-b2" },
  { cue: "click.wav", atFrame: S1.masterStart + 130, volume: 0.85, name: "claude-add-click" },
  { cue: "approve-chime.wav", atFrame: S1.masterStart + 134, volume: 0.7, name: "claude-connected" },
  { cue: "whoosh.wav", atFrame: S2.masterStart, volume: 0.65, name: "cut-b2-b3" },
  { cue: "whoosh.wav", atFrame: S3.masterStart, volume: 0.65, name: "cut-b3-b4" },
  { cue: "whoosh.wav", atFrame: S4.masterStart, volume: 0.65, name: "cut-b4-b5" },
  { cue: "whoosh.wav", atFrame: S5.masterStart, volume: 0.65, name: "cut-b5-b6" },
  { cue: "whoosh.wav", atFrame: S6.masterStart, volume: 0.65, name: "cut-b6-b7" },
];

const PlaceholderBeat: React.FC<{ readonly label: string }> = ({ label }) => (
  <AbsoluteFill
    style={{
      backgroundColor: DAYLIGHT_THEME.paper,
      alignItems: "center",
      justifyContent: "center",
      fontSize: 48,
      fontWeight: 800,
      color: DAYLIGHT_THEME.ink,
    }}
  >
    {label}
  </AbsoluteFill>
);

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
          <PlaceholderBeat label="Beat 3 Pending" />
        </TransitionSeries.Sequence>
        <TransitionSeries.Transition
          presentation={slide({ direction: "from-right" })}
          timing={linearTiming({ durationInFrames: T0 })}
        />
        <TransitionSeries.Sequence name="LiveReplySale" durationInFrames={S3.seqDur}>
          <PlaceholderBeat label="Beat 4 Pending" />
        </TransitionSeries.Sequence>
        <TransitionSeries.Transition
          presentation={slide({ direction: "from-right" })}
          timing={linearTiming({ durationInFrames: T0 })}
        />
        <TransitionSeries.Sequence name="SupportHandoff" durationInFrames={S4.seqDur}>
          <PlaceholderBeat label="Beat 5 Pending" />
        </TransitionSeries.Sequence>
        <TransitionSeries.Transition
          presentation={slide({ direction: "from-right" })}
          timing={linearTiming({ durationInFrames: T0 })}
        />
        <TransitionSeries.Sequence name="OwnerPayoff" durationInFrames={S5.seqDur}>
          <PlaceholderBeat label="Beat 6 Pending" />
        </TransitionSeries.Sequence>
        <TransitionSeries.Transition
          presentation={slide({ direction: "from-right" })}
          timing={linearTiming({ durationInFrames: T0 })}
        />
        <TransitionSeries.Sequence name="EndCard" durationInFrames={S6.seqDur}>
          <PlaceholderBeat label="Beat 7 Pending" />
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
