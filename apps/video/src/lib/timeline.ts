import beats from "../data/beats.json";

export type ScenarioId =
  | "DropDayFlagship"
  | "TurnkeySlackAutopilot"
  | "ShortZeroSecretShield"
  | "ShortMarginXray";

export type AspectRatio = "16x9" | "9x16";
export type CompositionId = `${ScenarioId}-${AspectRatio}`;

export type SceneWindow = {
  readonly index: number;
  readonly name: string;
  readonly masterStart: number;
  readonly masterEnd: number;
  readonly seqDur: number;
  readonly settleBeat: number;
  readonly tIn: number;
  readonly tOut: number;
  readonly transitionStart: number;
  readonly transitionEnd: number;
};

export type BuiltTimeline = {
  readonly totalFrames: 900 | 450;
  readonly fps: 30;
  readonly beats: number[];
  readonly transitions: number[];
  readonly scenes: SceneWindow[];
};

export const FPS = 30 as const;
export const BEAT_FRAMES = 30 as const;
export const HALF_BEAT_FRAMES = 15 as const;

export const SCENARIO_IDS: readonly ScenarioId[] = [
  "DropDayFlagship",
  "TurnkeySlackAutopilot",
  "ShortZeroSecretShield",
  "ShortMarginXray",
] as const;

export const ASPECT_RATIOS: readonly AspectRatio[] = ["16x9", "9x16"] as const;

export const ASPECT_DIMENSIONS: Record<AspectRatio, { width: number; height: number }> = {
  "16x9": { width: 1920, height: 1080 },
  "9x16": { width: 1080, height: 1920 },
};

type RawScenario = {
  totalFrames: number;
  durationSec: number;
  sceneNames: string[];
  beatEndpoints: number[];
  transitions: number[];
  transitionKinds: string[];
};

function invariant(cond: boolean, msg: string): asserts cond {
  if (!cond) {
    throw new Error(`[timeline] ${msg}`);
  }
}

function getRawScenario(scenarioId: ScenarioId): RawScenario {
  const map = beats.scenarios as Record<string, RawScenario | undefined>;
  const raw = Object.hasOwn(beats.scenarios, scenarioId) ? map[scenarioId] : undefined;
  if (!raw) {
    throw new Error(`[timeline] Unknown scenarioId: ${String(scenarioId)}`);
  }
  return raw;
}

export function buildTimeline(scenarioId: ScenarioId): BuiltTimeline {
  const raw = getRawScenario(scenarioId);
  const { totalFrames, sceneNames, beatEndpoints, transitions, transitionKinds } = raw;

  invariant(beats.fps === FPS, `Expected fps=${FPS}`);
  invariant(beats.beatFrames === BEAT_FRAMES, `Expected beatFrames=${BEAT_FRAMES}`);
  invariant(beats.halfBeatFrames === HALF_BEAT_FRAMES, `Expected halfBeat=${HALF_BEAT_FRAMES}`);
  invariant(totalFrames === 900 || totalFrames === 450, `${scenarioId}: invalid totalFrames`);
  invariant(raw.durationSec * FPS === totalFrames, `${scenarioId}: durationSec mismatch`);

  const n = sceneNames.length;
  invariant(n >= 2, `${scenarioId}: need >= 2 scenes`);
  invariant(beatEndpoints.length === n + 1, `${scenarioId}: beatEndpoints count mismatch`);
  invariant(transitions.length === n - 1, `${scenarioId}: transitions count mismatch`);
  invariant(transitionKinds.length === n - 1, `${scenarioId}: transitionKinds count mismatch`);
  invariant(beatEndpoints[0] === 0 && beatEndpoints[n] === totalFrames, `${scenarioId}: bounds`);

  for (let i = 0; i < beatEndpoints.length; i += 1) {
    const b = beatEndpoints[i];
    invariant(typeof b === "number" && Number.isInteger(b), `${scenarioId}: non-int beat`);
    invariant(b % HALF_BEAT_FRAMES === 0, `${scenarioId}: beat ${b} not divisible by 15`);
    if (i > 0) {
      const prev = beatEndpoints[i - 1];
      invariant(typeof prev === "number" && b > prev, `${scenarioId}: beats not monotonic`);
    }
  }

  let sumTransitions = 0;
  for (let i = 0; i < transitions.length; i += 1) {
    const t = transitions[i];
    const kind = transitionKinds[i];
    invariant(typeof t === "number" && Number.isInteger(t) && t > 0, `${scenarioId}: bad t[${i}]`);
    invariant(typeof kind === "string" && kind.trim().length > 0, `${scenarioId}: bad kind[${i}]`);
    sumTransitions += t;
  }

  const scenes: SceneWindow[] = [];
  let sumSeqDur = 0;
  for (let i = 0; i < n; i += 1) {
    const name = sceneNames[i];
    const startBeat = beatEndpoints[i];
    const endBeat = beatEndpoints[i + 1];
    const tIn = i === 0 ? 0 : transitions[i - 1];
    const tOut = i === n - 1 ? 0 : transitions[i];
    invariant(
      typeof name === "string" &&
        name.length > 0 &&
        typeof startBeat === "number" &&
        typeof endBeat === "number" &&
        typeof tIn === "number" &&
        typeof tOut === "number",
      `${scenarioId}: malformed scene ${i}`,
    );
    const seqDur = endBeat - startBeat + tIn;
    const masterStart = startBeat - tIn;
    invariant(tIn + tOut <= seqDur, `${scenarioId}: tIn+tOut > seqDur at scene ${i}`);
    sumSeqDur += seqDur;
    scenes.push({
      index: i,
      name,
      masterStart,
      masterEnd: endBeat,
      seqDur,
      settleBeat: startBeat,
      tIn,
      tOut,
      transitionStart: masterStart,
      transitionEnd: startBeat,
    });
  }

  invariant(sumSeqDur - sumTransitions === totalFrames, `${scenarioId}: frame budget mismatch`);
  return {
    totalFrames,
    fps: FPS,
    beats: [...beatEndpoints],
    transitions: [...transitions],
    scenes,
  };
}

export function getTransitionKinds(scenarioId: ScenarioId): string[] {
  return [...getRawScenario(scenarioId).transitionKinds];
}

export function getCueStartFrame(
  targetMasterFrame: number,
  leadFrames30: number,
): { startFrame: number; trimBeforeFrames: number } {
  if (!Number.isFinite(targetMasterFrame) || !Number.isFinite(leadFrames30)) {
    throw new RangeError("[timeline] getCueStartFrame requires finite numbers");
  }
  const rawStart = Math.max(0, Math.round(targetMasterFrame)) - Math.max(0, Math.round(leadFrames30));
  return {
    startFrame: Math.max(0, rawStart),
    trimBeforeFrames: Math.max(0, -rawStart),
  };
}

export function getMasterFrame(scene: SceneWindow, localFrame: number): number {
  return scene.masterStart + localFrame;
}

for (const id of SCENARIO_IDS) {
  buildTimeline(id);
}
