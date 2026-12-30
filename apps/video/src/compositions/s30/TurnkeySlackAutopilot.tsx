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
  calmWipe,
  settleSpringTiming,
  type AudioSfxEvent,
} from "../../components/stage";
import { SlackApprovalCard, SpriteGatewayCard } from "../../components/tovara";
import { buildTimeline, type AspectRatio } from "../../lib/timeline";
import type { VideoProps } from "../../schema";
import { CtaSceneShell, SceneShell } from "../SceneShell";

const TIMELINE = buildTimeline("TurnkeySlackAutopilot");
const [S0, S1, S2, S3, S4] = TIMELINE.scenes as [
  (typeof TIMELINE.scenes)[0],
  (typeof TIMELINE.scenes)[0],
  (typeof TIMELINE.scenes)[0],
  (typeof TIMELINE.scenes)[0],
  (typeof TIMELINE.scenes)[0],
];

export const TURNKEY_SFX: readonly AudioSfxEvent[] = [
  { cue: "pop.wav", atFrame: S0.masterStart + 15, volume: 0.85, name: "Metafield draft alert" },
  { cue: "page-turn.wav", atFrame: S1.masterStart + 15, volume: 0.85, name: "Slack card enter" },
  { cue: "click.wav", atFrame: S1.masterStart + 45, volume: 0.95, name: "POST capability approve" },
  { cue: "whoosh.wav", atFrame: S2.masterStart + 15, volume: 0.85, name: "Turnkey autopilot arm" },
  { cue: "switch.wav", atFrame: S2.masterStart + 45, volume: 0.85, name: "Session epoch fence" },
  { cue: "pop.wav", atFrame: S3.masterStart + 15, volume: 0.8, name: "Connectors verified" },
  { cue: "calm-chime.wav", atFrame: S4.masterStart + 15, volume: 0.9, name: "End card chime" },
];

type VariantProps = VideoProps & { readonly aspect: AspectRatio };

const TurnkeyBase: React.FC<VariantProps> = (props) => {
  const { aspect, themeMode } = props;
  const [t0 = 15, t1 = 15, t2 = 15, t3 = 15] = TIMELINE.transitions;

  return (
    <AbsoluteFill>
      <AudioLayer
        events={TURNKEY_SFX}
        soundEnabled={props.soundEnabled}
        totalFrames={TIMELINE.totalFrames}
      />
      <TransitionSeries>
        <TransitionSeries.Sequence durationInFrames={S0.seqDur}>
          <SceneShell
            accentTone="amber"
            aspect={aspect}
            card={<SlackApprovalCard aspect={aspect} stage="draft" themeMode={themeMode} />}
            durationInFrames={S0.seqDur}
            eyebrow="APPLESS FOUNDER WORKFLOW"
            highlight="No New Dashboard to Babysit."
            panDirection={1}
            plate="drop-rack"
            stepLabel="01 / 05 · SHOPIFY METAFIELD PARSE"
            subtitle="Tovara parses Boxy Hoodie measurements from read-only Shopify 2026-10 metafields into Slack."
            tag="DRAFT_PARSED V1"
            themeMode={themeMode}
            title="Mid-Drop? Stay in Slack."
          />
        </TransitionSeries.Sequence>

        <TransitionSeries.Transition
          presentation={calmFade()}
          timing={calmLinearTiming(t0)}
        />

        <TransitionSeries.Sequence durationInFrames={S1.seqDur}>
          <SceneShell
            accentTone="emerald"
            aspect={aspect}
            card={<SlackApprovalCard aspect={aspect} stage="approve" themeMode={themeMode} />}
            durationInFrames={S1.seqDur}
            eyebrow="UNFURLER-SAFE CAPABILITY TOKEN"
            highlight="GET Preview -> POST Confirm."
            panDirection={-1}
            plate="drop-rack"
            stepLabel="02 / 05 · 1-CLICK SLACK APPROVAL"
            subtitle="Slack link unfurlers hit read-only GET /actions/{token}; explicit POST arms approved v1 replies."
            tag="/ACTIONS/ACT_7D2A"
            themeMode={themeMode}
            title="1-Click Size-Table Sign-Off."
          />
        </TransitionSeries.Sequence>

        <TransitionSeries.Transition
          presentation={calmSlide("from-right")}
          timing={settleSpringTiming(t1)}
        />

        <TransitionSeries.Sequence durationInFrames={S2.seqDur}>
          <SceneShell
            accentTone="emerald"
            aspect={aspect}
            card={<SlackApprovalCard aspect={aspect} stage="autopilot" themeMode={themeMode} />}
            durationInFrames={S2.seqDur}
            eyebrow="PAID_TURNKEY · BOUNDED AGENT LOOP"
            highlight="180s Dead-Man SLA + Kill Switch."
            metrics={
              <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 12 }}>
                <AnimatedMetric
                  compact
                  label="Turnkey Agent Cap"
                  sublabel="Bounded llm Connector loop"
                  suffix=" steps"
                  themeMode={themeMode}
                  tone="emerald"
                  toValue={2}
                />
                <AnimatedMetric
                  compact
                  label="Dead-Man Escalation"
                  sublabel="Slack + email fallback"
                  suffix="s SLA"
                  themeMode={themeMode}
                  tone="emerald"
                  toValue={180}
                />
              </div>
            }
            panDirection={1}
            plate="sprite-vault"
            stepLabel="03 / 05 · TURNKEY AUTOPILOT"
            subtitle="In-Sprite turnkey_client answers within 2 bounded steps while core MCP remains 100% LLM-free."
            tag="PAID_TURNKEY TIER"
            themeMode={themeMode}
            title="Autopilot With Hard Guardrails."
          />
        </TransitionSeries.Sequence>

        <TransitionSeries.Transition
          presentation={calmWipe("from-left")}
          timing={calmLinearTiming(t2)}
        />

        <TransitionSeries.Sequence durationInFrames={S3.seqDur}>
          <SceneShell
            accentTone="emerald"
            aspect={aspect}
            card={<SpriteGatewayCard aspect={aspect} mode="connect-health" themeMode={themeMode} />}
            durationInFrames={S3.seqDur}
            eyebrow="/CONNECT OPERATOR HEALTH"
            highlight="6/6 Connectors · 0 Stored Keys."
            panDirection={-1}
            plate="sprite-vault"
            stepLabel="04 / 05 · CONNECTOR HEALTH"
            subtitle="Strict CSP frame-ancestors 'none', no-referrer headers, and zero third-party secrets on disk."
            tag="SPRITES CONNECTORS"
            themeMode={themeMode}
            title="Hardened From Ingress to Egress."
          />
        </TransitionSeries.Sequence>

        <TransitionSeries.Transition
          presentation={calmFade()}
          timing={calmLinearTiming(t3)}
        />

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

export const TurnkeySlackAutopilot16x9: React.FC<VideoProps> = (props) => (
  <TurnkeyBase {...props} aspect="16x9" />
);

export const TurnkeySlackAutopilot9x16: React.FC<VideoProps> = (props) => (
  <TurnkeyBase {...props} aspect="9x16" />
);
