import { linearTiming, springTiming } from "@remotion/transitions";
import type { TransitionPresentation, TransitionTiming } from "@remotion/transitions";
import { fade, type FadeProps } from "@remotion/transitions/fade";
import { slide, type SlideDirection, type SlideProps } from "@remotion/transitions/slide";
import { wipe, type WipeDirection, type WipeProps } from "@remotion/transitions/wipe";
import { easings, settleSpringConfig } from "../../theme";

export function settleSpringTiming(durationInFrames: number): TransitionTiming {
  return springTiming({
    config: settleSpringConfig,
    durationInFrames,
  });
}

export function calmLinearTiming(durationInFrames: number): TransitionTiming {
  return linearTiming({
    durationInFrames,
    easing: easings.editorial,
  });
}

export function calmFade(shouldFadeOutExitingScene = true): TransitionPresentation<FadeProps> {
  return fade({ shouldFadeOutExitingScene });
}

export function calmSlide(
  direction: SlideDirection = "from-right",
): TransitionPresentation<SlideProps> {
  return slide({ direction });
}

export function calmWipe(
  direction: WipeDirection = "from-left",
): TransitionPresentation<WipeProps> {
  return wipe({ direction });
}
