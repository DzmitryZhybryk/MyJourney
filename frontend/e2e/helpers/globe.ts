import type { BrowserContext } from "@playwright/test";

/**
 * Keeps the WebGL globe from loading in every page of the context; the app stays usable without it.
 * Without a GPU the globe is drawn by the CPU, and a CI runner has none left for the test itself.
 */
export async function blockGlobe(context: BrowserContext): Promise<void> {
  await context.route(/\/GlobeCanvas\.tsx/u, (route) => route.abort());
}
