import { z } from "zod";

export const VideoPropsSchema = z.object({
  soundEnabled: z.boolean(),
  ctaLabel: z.string(),
  ctaUrl: z.string(),
  subCopy: z.string(),
  trialCopy: z.string(),
  safeAreaGuide: z.boolean(),
  debugClicks: z.boolean(),
});

export type VideoProps = z.infer<typeof VideoPropsSchema>;

export const DEFAULT_VIDEO_PROPS: VideoProps = {
  soundEnabled: true,
  ctaLabel: "Get early access",
  ctaUrl: "tovara.app",
  subCopy: "Works with any model FREE",
  trialCopy: "or sign up for a 7-day free trial",
  safeAreaGuide: false,
  debugClicks: false,
};
