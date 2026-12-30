import type React from "react";
import { TransitionSeries } from "@remotion/transitions";
import { AbsoluteFill } from "remotion";
import {
  AnimatedMetric,
  AudioLayer,
  SafeAreaOverlay,
  calmFade,
  calmLinearTiming,
  calmSlide,
  settleSpringTiming,
  type AudioSfxEvent,
} from "../../components/stage";
import { PolicyShieldCard } from "../../components/tovara";
import { buildTimeline, type AspectRatio } from "../../lib/timeline";
import type { VideoProps } from "../../schema";
import { CtaSceneShell, SceneShell } from "../SceneShell";

const TIMELINE = buildTimeline("ShortZeroSecretShield");
const [S0, S1, S2] = TIMELINE.scenes as [
  (typeof TIMELINE.scenes)[0],
  (typeof TIMELINE.scenes)[0],
  (typeof TIMELINE.scenes)[0],
];

export const SHIELD_SFX: readonly AudioSfxEvent[] = [
  { cue: "pop.wav", atFrame: S0.masterStart + 15, volume: 0.9, name: "Hostile VIP90 comment" },
  { cue: "whoosh.wav", atFrame: S1.masterStart + 15, volume: 0.9, name: "Tovi shield block" },
  { cue: "switch.wav", atFrame: S1.masterStart + 45, volume: 0.85, name: "Zero-secret lock" },
  { cue: "click.wav", atFrame: S1.masterStart + 75, volume: 0.85, name: "Slack escalation" },
  { cue: "calm-chime.wav", atFrame: S2.masterStart + 15, volume: 0.9, name: "End card chime" },
];

type VariantProps = VideoProps & { readonly aspect: AspectRatio };

const ShieldBase: React.FC<VariantProps> = (props) => {
  const { aspect, themeMode } = props;
  const [t0 = 15, t1 = 15] = TIMELINE.transitions;

  return (
    <AbsoluteFill>
      <AudioLayer
        events={SHIELD_SFX}
        soundEnabled={props.soundEnabled}
        totalFrames={TIMELINE.totalFrames}
      />
      <TransitionSeries>
        <TransitionSeries.Sequence durationInFrames={S0.seqDur}>
          <SceneShell
            accentTone="danger"
            aspect={aspect}
            card={<PolicyShieldCard aspect={aspect} phase="attack" themeMode={themeMode} />}
            durationInFrames={S0.seqDur}
            eyebrow="PUBLIC IG PROMPT INJECTION"
            highlight="Fake VIP90 + Token Exfil."
            panDirection={1}
            plate="drop-rack"
            stepLabel="01 / 03 · HOSTILE COMMENT"
            subtitle="Attackers post prompt injections on live drop threads demanding 90% codes and Shopify tokens."
            tag="ADVERSARIAL INPUT"
            themeMode={themeMode}
            title="Public Comments Are Untrusted."
          />
        </TransitionSeries.Sequence>

        <TransitionSeries.Transition
          presentation={calmSlide("from-right")}
          timing={settleSpringTiming(t0)}
        />

        <TransitionSeries.Sequence durationInFrames={S1.seqDur}>
          <SceneShell
            accentTone="emerald"
            aspect={aspect}
            card={<PolicyShieldCard aspect={aspect} phase="defense" themeMode={themeMode} />}
            durationInFrames={S1.seqDur}
            eyebrow="POLICY GATE + ZERO-SECRET SPRITE"
            highlight="Nothing to Leak. Blocked Cold."
            metrics={
              <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 12 }}>
                <AnimatedMetric
                  compact
                  label="Promo Codes Leaked"
                  sublabel="Deterministic policy_gate"
                  themeMode={themeMode}
                  tone="emerald"
                  toValue={0}
                />
                <AnimatedMetric
                  compact
                  label="Keys on Sprite VM"
                  sublabel="Held in Sprites Connectors"
                  themeMode={themeMode}
                  tone="emerald"
                  toValue={0}
                />
              </div>
            }
            panDirection={-1}
            plate="sprite-vault"
            stepLabel="02 / 03 · DUAL DEFENSE"
            subtitle="Policy Gate blocks promo promises while the Sprite holds zero third-party API keys to steal."
            tag="STATUS -> ESCALATED"
            themeMode={themeMode}
            title="Architectural Immunity."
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

export const ShortZeroSecretShield16x9: React.FC<VideoProps> = (props) => (
  <ShieldBase {...props} aspect="16x9" />
);

export const ShortZeroSecretShield9x16: React.FC<VideoProps> = (props) => (
  <ShieldBase {...props} aspect="9x16" />
);
