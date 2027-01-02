import type { GlobePov } from "../components/globe/GlobeCanvas";
import type { GlobeRoute } from "../components/globe/route";

interface GlobeCanvasStubProps {
  arcs?: readonly unknown[];
  labelCities?: readonly { name?: string }[];
  paused?: boolean;
  interactive?: boolean;
  autoRotate?: boolean;
  route?: GlobeRoute | null;
  routeFading?: boolean;
  pov?: GlobePov;
  reveal?: boolean;
}

/**
 * Stands in for the real canvas, which pulls in three/WebGL that jsdom lacks, and reflects its props
 * into data attributes: `vi.mock(<GlobeCanvas path>, () => import(<this file>))`.
 *
 * Every test that renders the globe host uses this one stub: with `isolate: false` the host stays bound
 * to the canvas of the file that loaded it first, so a different stub would reach other files.
 */
export function GlobeCanvas({
  arcs,
  labelCities,
  paused,
  interactive,
  autoRotate,
  route,
  routeFading,
  pov,
  reveal,
}: GlobeCanvasStubProps) {
  return (
    <div
      data-testid="globe-canvas"
      data-arcs={arcs?.length ?? 0}
      data-cities={labelCities?.length ?? 0}
      data-city-names={labelCities?.map((city) => city.name ?? "∅").join("|") ?? ""}
      data-paused={String(paused ?? false)}
      data-interactive={String(interactive ?? false)}
      data-auto-rotate={String(autoRotate ?? true)}
      data-route={route ? route.originLabel : "none"}
      data-route-fading={String(routeFading ?? false)}
      data-pov-lat={pov?.lat}
      data-pov-altitude={pov?.altitude}
      data-reveal={String(reveal ?? false)}
    />
  );
}
