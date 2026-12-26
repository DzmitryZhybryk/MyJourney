import type { BrowserContext } from "@playwright/test";

/** The request that loads the WebGL globe: `GlobeCanvas-<hash>.js` in a build, `GlobeCanvas.tsx` on the dev server. */
export const GLOBE_CHUNK = /\/GlobeCanvas[-.]/u;

/** Headless Firefox on Linux refuses WebGL without a GPU, `webgl.force-enabled` included. */
export const FIREFOX_LINUX_WEBGL_REASON = "Firefox на Linux без видеокарты не даёт WebGL — глобусу не на чем рисоваться";

/**
 * Keeps the WebGL globe from loading in every page of the context; the app stays usable without it.
 * Without a GPU the globe is drawn by the CPU, and a CI runner has none left for the test itself.
 */
export async function blockGlobe(context: BrowserContext): Promise<void> {
  await context.route(GLOBE_CHUNK, (route) => route.abort());
}
