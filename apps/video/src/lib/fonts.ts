import { loadFont } from "@remotion/fonts";
import { staticFile } from "remotion";

let fontLoadPromise: Promise<void> | null = null;

export function ensureBrandFonts(): Promise<void> {
  if (fontLoadPromise === null) {
    fontLoadPromise = loadFont({
      family: "Plus Jakarta Sans",
      url: staticFile("brand/fonts/plus-jakarta-sans-latin.woff2"),
      format: "woff2",
      weight: "400 800",
      style: "normal",
      display: "block",
    });
  }
  return fontLoadPromise;
}

void ensureBrandFonts();
