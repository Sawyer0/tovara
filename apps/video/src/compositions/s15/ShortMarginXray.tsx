import type React from "react";
import { TransitionSeries } from "@remotion/transitions";
import { AbsoluteFill } from "remotion";
import {
  AnimatedMetric,
  AudioLayer,
  SafeAreaOverlay,
  calmFade,
  calmLinearTiming,
  calmWipe,
  type AudioSfxEvent,
} from "../../components/stage";
import { MarginXrayCard } from "../../components/tovara";
import { buildTimeline, type AspectRatio } from "../../lib/timeline";
import type { VideoProps } from "../../schema";
import { CtaSceneShell, SceneShell } from "../SceneShell";

const TIMELINE = buildTimeline("ShortMarginXray");
const [S0, S1, S2] = TIMELINE.scenes as [
  (typeof TIMELINE.scenes)[0],
  (typeof TIMELINE.scenes)[0],
  (typeof TIMELINE.scenes)[0],
];

export const XRAY_SFX: readonly AudioSfxEvent[] = [
  { cue: "soft-swell.wav", atFrame: S0.masterStart + 18, volume: 0.75, name: "X-Ray scan swell" },
  { cue: "pop.wav", atFrame: S0.masterStart + 30, volume: 0.85, name: "4-check leak scan" },
  { cue: "page-turn.wav", atFrame: S1.masterStart + 15, volume: 0.85, name: "Provenance reveal" },
  { cue: "click.wav", atFrame: S1.masterStart + 45, volume: 0.85, name: "60d clamp verified" },
  { cue: "calm-chime.wav", atFrame: S2.masterStart + 15, volume: 0.9, name: "End card chime" },
];

type VariantProps = VideoProps & { readonly aspect: AspectRatio };

const XrayBase: React.FC<VariantProps> = (props) => {
  const { aspect, themeMode } = props;
  const [t0 = 15, t1 = 15] = TIMELINE.transitions;

  return (
    <AbsoluteFill>
      <AudioLayer
        events={XRAY_SFX}
        soundEnabled={props.soundEnabled}
        totalFrames={TIMELINE.totalFrames}
      />
      <TransitionSeries>
        <TransitionSeries.Sequence durationInFrames={S0.seqDur}>
          <SceneShell
            accentTone="amber"
            aspect={aspect}
            card={<MarginXrayCard aspect={aspect} focus="checks" themeMode={themeMode} />}
            durationInFrames={S0.seqDur}
            eyebrow="RUN_MARGIN_XRAY MCP TOOL"
            highlight="$21,220 in Hidden Margin Leaks."
            panDirection={1}
            plate="drop-rack"
            stepLabel="01 / 03 · 4-CHECK X-RAY"
            subtitle="One read-only Shopify 2026-10 scan exposes dead size curves, bracket returns, bad-fit SKUs, and scan stalls."
            tag="READ-ONLY SHOPIFY 2026-10"
            themeMode={themeMode}
            title="X-Ray Your Apparel Drop."
          />
        </TransitionSeries.Sequence>

        <TransitionSeries.Transition
          presentation={calmWipe("from-left")}
          timing={calmLinearTiming(t0)}
        />

        <TransitionSeries.Sequence durationInFrames={S1.seqDur}>
          <SceneShell
            accentTone="emerald"
            aspect={aspect}
            card={<MarginXrayCard aspect={aspect} focus="provenance" themeMode={themeMode} />}
            durationInFrames={S1.seqDur}
            eyebrow="AUDITABLE PROVENANCE ENVELOPE"
            highlight="Every Dollar Backed by Math."
            metrics={
              <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 12 }}>
                <AnimatedMetric
                  compact
                  label="Clamped Sample Size"
                  sublabel="window_clamped_60d: true"
                  suffix=" orders"
                  themeMode={themeMode}
                  tone="emerald"
                  toValue={42}
                />
                <AnimatedMetric
                  compact
                  label="Core LLM Guesswork"
                  sublabel="Pure integer_cents SQLite"
                  suffix=" calls"
                  themeMode={themeMode}
                  tone="emerald"
                  toValue={0}
                />
              </div>
            }
            panDirection={-1}
            plate="sprite-vault"
            stepLabel="02 / 03 · PROVENANCE PROOF"
            subtitle="Every finding ships with sample_size, confidence, 60-day clamp status, and exact formula_inputs."
            tag="PROVENANCE_ENVELOPE"
            themeMode={themeMode}
            title="Zero Hallucinated Metrics."
          />
        </TransitionSeries.Sequence>

        <TransitionSeries.Transition
          presentation={calmFade()}
          timing={calmLinearTiming(t1)}
        />

        <TransitionSeries.Sequence durationInFrames={S2.seqDur}>
          <CtaSceneShell
            aspect={aspect}
            durationInFrames={S2.seqDur}
            props={props}
            stepLabel="03 / 03 · DEPLOY ON SPRITES"
          />
        </TransitionSeries.Sequence>
      </TransitionSeries>
      <SafeAreaOverlay aspect={aspect} enabled={props.safeAreaGuide} />
    </AbsoluteFill>
  );
};

export const ShortMarginXray16x9: React.FC<VideoProps> = (props) => (
  <XrayBase {...props} aspect="16x9" />
);

export const ShortMarginXray9x16: React.FC<VideoProps> = (props) => (
  <XrayBase {...props} aspect="9x16" />
);
