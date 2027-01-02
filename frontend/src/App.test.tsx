import { MantineProvider } from "@mantine/core";
import { QueryClientProvider } from "@tanstack/react-query";
import { render } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import App from "./App";
import { setAccessToken } from "./auth/tokenStore";
import { makeAccessToken } from "./test/handlers";
import { createTestQueryClient, screen } from "./test/render";
import { theme } from "./theme";

vi.mock("./components/globe/GlobeCanvas", () => import("./test/globeCanvasStub"));

/** Opens the app at an address. App brings its own router, so `renderWithProviders` does not fit. */
function openApp(path: string) {
  window.history.replaceState(null, "", path);
  render(
    <MantineProvider theme={theme} defaultColorScheme="dark" env="test">
      <QueryClientProvider client={createTestQueryClient()}>
        <App />
      </QueryClientProvider>
    </MantineProvider>,
  );
}

describe("App — кого пускают адреса", () => {
  afterEach(() => {
    window.history.replaceState(null, "", "/");
  });

  it.each(["/home", "/profile", "/journeys", "/journeys/all", "/admin", "/admin/accounts"])(
    "анонима с %s уводит на вход",
    async (path) => {
      openApp(path);

      expect(await screen.findByRole("button", { name: "Log in" })).toBeInTheDocument();
      expect(window.location.pathname).toBe("/login");
    },
  );

  it.each(["/", "/login", "/signup", "/admin", "/admin/accounts"])(
    "вошедшего пользователя без роли админа с %s уводит на главную",
    async (path) => {
      setAccessToken(makeAccessToken({ role: "user" }));

      openApp(path);

      expect(await screen.findByText("Hello, traveler")).toBeInTheDocument();
      expect(window.location.pathname).toBe("/home");
    },
  );
});
