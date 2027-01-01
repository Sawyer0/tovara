import { Config } from "@remotion/cli/config";

Config.setEntryPoint("./src/index.ts");
Config.setVideoImageFormat("png");
Config.setStillImageFormat("png");
Config.setOverwriteOutput(true);
Config.setColorSpace("bt709");
Config.setChromiumOpenGlRenderer("swangle");
