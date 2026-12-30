import { z } from "zod";

export const VideoPropsSchema = z.object({
  soundEnabled: z.boolean(),
  themeMode: z.enum(["dark", "light"]),
  ctaUrl: z.string(),
  ctaLabel: z.string(),
  subCopy: z.string(),
  safeAreaGuide: z.boolean(),
});

export type VideoProps = z.infer<typeof VideoPropsSchema>;

export const DEFAULT_VIDEO_PROPS: VideoProps = {
  soundEnabled: true,
  themeMode: "dark",
  ctaUrl: "github.com/Sawyer0/tovara",
  ctaLabel: "Deploy on Fly Sprites",
  subCopy: "Free BYO-AI MCP · Zero secrets on the Sprite",
  safeAreaGuide: false,
};
