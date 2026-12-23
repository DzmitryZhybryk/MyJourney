import type { ScreenRect } from "./layout";

/**
 * Rects for `stubScreenLayout`: the `WorldMap` SVG fills the whole 1000x487 px area, so in the
 * whole-world view a pixel equals a canvas unit.
 */
export const WORLD_MAP_RECTS: Readonly<Record<string, ScreenRect>> = {
  "world-map": { left: 0, top: 0, width: 1000, height: 487 },
  "world-map-canvas": { left: 0, top: 0, width: 1000, height: 487 },
  "world-map-wrap": { left: 0, top: 0, width: 1000, height: 487 },
};

/** jsdom may store a colour in another notation (`#0c4` as `rgb(0, 204, 68)`): compare through it. */
function normalizeColor(color: string): string {
  const probe = document.createElement("div");
  probe.style.color = color;
  return probe.style.color;
}

/**
 * Country paths of a `WorldMap` drawn with `fill`. A path has no accessible name, so a country is
 * found by its fill, which the map sets per status from the tone.
 */
export function countriesWithFill(container: HTMLElement, fill: string): SVGPathElement[] {
  const wanted = normalizeColor(fill);
  return [...container.querySelectorAll<SVGPathElement>(".world-map__country")].filter(
    (path) => normalizeColor(path.style.fill) === wanted,
  );
}
