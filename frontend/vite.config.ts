/// <reference types="vitest/config" />
import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// The defaults are the published ports of the dev backend and Centrifugo: the dev Vite runs on the
// host. The e2e stack runs Vite in a container and sets the in-network addresses explicitly.
const apiProxyTarget = process.env.API_PROXY_TARGET ?? "http://127.0.0.1:8050";
const centrifugoProxyTarget = process.env.CENTRIFUGO_PROXY_TARGET ?? "http://127.0.0.1:8060";

/**
 * Vitest test scope by extension: unit (`*.test.ts`, pure logic) vs component (`*.test.tsx`,
 * React render; JSX requires `.tsx`). Controlled by `VITEST_SCOPE` from the Makefile
 * (`make test-unit` / `make test-component`); both by default. e2e (`*.spec.ts`) is Playwright and
 * is not included here. The glob `*.test.ts` does not match `.test.tsx` (the extra `x`), so the split is clean.
 */
function resolveVitestInclude(): string[] {
  const scope = process.env.VITEST_SCOPE;
  if (scope === "unit") {
    return ["src/**/*.test.ts"];
  }

  if (scope === "component") {
    return ["src/**/*.test.tsx"];
  }

  return ["src/**/*.test.{ts,tsx}"];
}

// https://vite.dev/config/
export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    strictPort: true,
    proxy: {
      "/v1": {
        target: apiProxyTarget,
        changeOrigin: true,
      },
      "/connection": {
        target: centrifugoProxyTarget,
        ws: true,
      },
    },
  },
  test: {
    environment: "jsdom",
    setupFiles: ["./src/test/setup.ts"],
    // Pinned: `src/test/crossTab.ts` uses Node's locks and BroadcastChannel, shared by every thread of a
    // process, so a thread pool (the `vmThreads` Vitest suggests included) lets test files collide.
    pool: "forks",
    // A worker runs its files one after another and keeps modules, jsdom and globals between them: a
    // file undoes what it installs, and `src/test/setup.ts` resets what the app leaves behind.
    isolate: false,
    // Pinned: under an AI agent Vitest defaults to "minimal", which hides the console output of passing
    // tests, and that output is part of the result. CI keeps its annotation reporter.
    reporters: process.env.GITHUB_ACTIONS === "true" ? ["default", "github-actions"] : ["default"],
    // Per-test cap: a test near it is a defect to speed up, not a reason to raise the cap.
    testTimeout: 5000,
    // Only co-located unit/component tests from src (never `e2e/**/*.spec.ts`, those are Playwright).
    // The exact set depends on VITEST_SCOPE (see resolveVitestInclude).
    include: resolveVitestInclude(),
    coverage: {
      provider: "v8",
      reporter: ["text", "html"],
      include: ["src/**/*.{ts,tsx}"],
      exclude: [
        "src/**/*.test.{ts,tsx}",
        "src/test/**",
        "src/main.tsx",
        "src/**/*.d.ts",
        // SDK generated from OpenAPI: no hand-written code there, nothing to cover.
        "src/api/generated/**",
        // Declarative composition without logic: the route table and layout shells with <Outlet/>.
        // No branching; `App.test.tsx` checks who each address admits, e2e the navigation. PublicLayout is trivial since
        // the globe moved to the root (header + <Outlet/> through a cross-fade).
        "src/App.tsx",
        "src/pages/journeys/JourneysLayout.tsx",
        "src/pages/PublicLayout.tsx",
      ],
      // Merge gate: coverage >= 90% (enforced by the pre-commit hook, not CI; see CLAUDE.md).
      thresholds: {
        statements: 90,
        branches: 90,
        functions: 90,
        lines: 90,
      },
    },
  },
});
