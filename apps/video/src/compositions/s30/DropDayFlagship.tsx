import type React from "react";
import { TransitionSeries } from "@remotion/transitions";
import { AbsoluteFill } from "remotion";
import {
  AudioLayer,
  SafeAreaOverlay,
  calmFade,
  calmLinearTiming,
  calmSlide,
  settleSpringTiming,
  type AudioSfxEvent,
} from "../../components/stage";
import {
  AttributionLedgerCard,
  Sep3415InquiryCard,
  SpriteGatewayCard,
} from "../../components/tovara";
import { buildTimeline, type AspectRatio } from "../../lib/timeline";
import type { VideoProps } from "../../schema";
import { CtaSceneShell, SceneShell } from "../SceneShell";
import { DropRushMetrics, SpriteIsolationMetrics } from "./DropDayMetrics";

const TIMELINE = buildTimeline("DropDayFlagship");
const [S0, S1, S2, S3, S4] = TIMELINE.scenes as [
  (typeof TIMELINE.scenes)[0],
  (typeof TIMELINE.scenes)[0],
  (typeof TIMELINE.scenes)[0],
  (typeof TIMELINE.scenes)[0],
  (typeof TIMELINE.scenes)[0],
];

export const DROP_DAY_SFX: readonly AudioSfxEvent[] = [
  { cue: "soft-swell.wav", atFrame: S0.masterStart + 18, volume: 0.75, name: "Drop hook swell" },
  { cue: "pop.wav", atFrame: S0.masterStart + 30, volume: 0.85, name: "Cash trap spike" },
  { cue: "whoosh.wav", atFrame: S1.masterStart + 15, volume: 0.85, name: "Sprite vault reveal" },
  { cue: "switch.wav", atFrame: S1.masterStart + 45, volume: 0.8, name: "Gateway lock" },
  { cue: "page-turn.wav", atFrame: S2.masterStart + 15, volume: 0.85, name: "SEP-3415 event" },
  { cue: "click.wav", atFrame: S2.masterStart + 45, volume: 0.9, name: "Policy gate pass" },
  { cue: "whoosh.wav", atFrame: S3.masterStart + 15, volume: 0.85, name: "Attribution ledger" },
  { cue: "pop.wav", atFrame: S3.masterStart + 45, volume: 0.85, name: "72h net verified" },
  { cue: "calm-chime.wav", atFrame: S4.masterStart + 15, volume: 0.9, name: "End card chime" },
];

type VariantProps = VideoProps & { readonly aspect: AspectRatio };

const DropDayFlagshipBase: React.FC<VariantProps> = (props) => {
  const { aspect, themeMode } = props;
  const [t0 = 15, t1 = 15, t2 = 15, t3 = 15] = TIMELINE.transitions;

  return (
    <AbsoluteFill>
      <AudioLayer
        events={DROP_DAY_SFX}
        soundEnabled={props.soundEnabled}
        totalFrames={TIMELINE.totalFrames}
      />
      <TransitionSeries>
        <TransitionSeries.Sequence durationInFrames={S0.seqDur}>
          <SceneShell
            accentTone="amber"
            aspect={aspect}
            card={<Sep3415InquiryCard aspect={aspect} themeMode={themeMode} variant="rush" />}
            durationInFrames={S0.seqDur}
            eyebrow="DROP HOUR · IG SIZING CHAOS"
            highlight="$14,800 Trapped in Dead Curves."
            metrics={<DropRushMetrics themeMode={themeMode} />}
            panDirection={1}
            plate="drop-rack"
            stepLabel="01 / 05 · DROP HOOK"
            subtitle="Buyers flood IG comments asking M or L while dead size-curve stock drains cash."
            tag="DTC APPAREL DROP"
            themeMode={themeMode}
            title="Fit Hesitation Kills Conversion."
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
            card={<SpriteGatewayCard aspect={aspect} mode="architecture" themeMode={themeMode} />}
            durationInFrames={S1.seqDur}
            eyebrow="ISOLATED FLY.IO SPRITE ARCHITECTURE"
            highlight="Zero API Keys on the Sprite."
            metrics={<SpriteIsolationMetrics themeMode={themeMode} />}
            panDirection={-1}
            plate="sprite-vault"
            stepLabel="02 / 05 · ZERO-SECRET SPRITE"
            subtitle="Every Shopify, Meta, and Slack request exits exclusively via Fly Sprites Connectors."
            tag="SPRITE.INTERNAL GATEWAY"
            themeMode={themeMode}
            title="One Dedicated Micro-VM."
          />
        </TransitionSeries.Sequence>

        <TransitionSeries.Transition presentation={calmFade()} timing={calmLinearTiming(t1)} />

        <TransitionSeries.Sequence durationInFrames={S2.seqDur}>
          <SceneShell
            accentTone="emerald"
            aspect={aspect}
            card={<Sep3415InquiryCard aspect={aspect} themeMode={themeMode} variant="gate" />}
            durationInFrames={S2.seqDur}
            eyebrow="SEP-3415 MCP · FREE BYO-AI TIER"
            highlight="±0.2 cm Grounded Cart Reply."
            panDirection={1}
            plate="drop-rack"
            stepLabel="03 / 05 · POLICY GATE"
            subtitle="Your own Claude or ChatGPT answers SEP-3415 events; Tovara enforces deterministic fit & stock rules."
            tag="FREE_BYO_AI · 0 SPRITE LLM"
            themeMode={themeMode}
            title="Bring Your Own AI."
          />
        </TransitionSeries.Sequence>

        <TransitionSeries.Transition
          presentation={calmSlide("from-right")}
          timing={settleSpringTiming(t2)}
        />

        <TransitionSeries.Sequence durationInFrames={S3.seqDur}>
          <SceneShell
            accentTone="emerald"
            aspect={aspect}
            card={<AttributionLedgerCard aspect={aspect} themeMode={themeMode} />}
            durationInFrames={S3.seqDur}
            eyebrow="72H REFUND-CLAWBACK LEDGER"
            highlight="$75.00 Verified Net Revenue."
            panDirection={-1}
            plate="drop-rack"
            stepLabel="04 / 05 · NET ATTRIBUTION"
            subtitle="Tovara deducts partial refunds within 72 hours so founders see real retained margin, never inflated GMV."
            tag="_AGENT_REF = ATTR_9F3C"
            themeMode={themeMode}
            title="Honest Margin Accounting."
          />
        </TransitionSeries.Sequence>

        <TransitionSeries.Transition presentation={calmFade()} timing={calmLinearTiming(t3)} />

        <TransitionSeries.Sequence durationInFrames={S4.seqDur}>
          <CtaSceneShell
            aspect={aspect}
            durationInFrames={S4.seqDur}
            props={props}
            stepLabel="05 / 05 · DEPLOY ON SPRITES"
          />
        </TransitionSeries.Sequence>
      </TransitionSeries>
      <SafeAreaOverlay aspect={aspect} enabled={props.safeAreaGuide} />
    </AbsoluteFill>
  );
};

export const DropDayFlagship16x9: React.FC<VideoProps> = (props) => (
  <DropDayFlagshipBase {...props} aspect="16x9" />
);

export const DropDayFlagship9x16: React.FC<VideoProps> = (props) => (
  <DropDayFlagshipBase {...props} aspect="9x16" />
);
