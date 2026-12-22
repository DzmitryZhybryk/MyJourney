import { http, HttpResponse } from "msw";
import { afterEach, describe, expect, it, vi } from "vitest";

import { subscribeToPersonalSignals } from "../realtime/connection";
import { installCentrifugo } from "../test/centrifugo";
import { makeAccessToken, server } from "../test/handlers";
import { act, renderWithProviders, screen } from "../test/render";
import { setAccessToken } from "./tokenStore";
import { useAuth } from "./useAuth";

const CHANNEL = "signals:#user-1";
const WAIT = { timeout: 3000 };
const STALE_TOKEN = makeAccessToken({ sub: "user-1", email_verified: false });
const FRESH_TOKEN = makeAccessToken({ sub: "user-1", email_verified: true });

let stopWatching: () => void = () => {};

function VerifiedProbe() {
  return <p>{`verified: ${useAuth().emailVerified}`}</p>;
}

/**
 * Signs the tab in with the stale token; every later `/refresh/` answers with the fresh one. `subscribed`
 * is filled after the hook has handled the same event: listeners run in the order they were added.
 */
async function renderSignedIn() {
  const centrifugo = installCentrifugo();
  let isBootstrap = true;
  server.use(
    http.post("/v1/auth/refresh/", () => {
      const accessToken = isBootstrap ? STALE_TOKEN : FRESH_TOKEN;
      isBootstrap = false;
      return HttpResponse.json({ accessToken });
    }),
  );
  const fetchSpy = vi.spyOn(globalThis, "fetch");
  renderWithProviders(<VerifiedProbe />, { withAuthProvider: true });
  const subscribed: boolean[] = [];
  stopWatching = subscribeToPersonalSignals({
    onPublication: () => {},
    onSubscribed: ({ isResubscribe }) => subscribed.push(isResubscribe),
  });
  await vi.waitFor(() => expect(subscribed).toEqual([false]), WAIT);
  expect(screen.getByText("verified: false")).toBeInTheDocument();

  return {
    centrifugo,
    subscribed,
    refreshCount: () => fetchSpy.mock.calls.filter(([url]) => url === "/v1/auth/refresh/").length,
  };
}

afterEach(() => {
  stopWatching();
});

describe("useTokenStaleRefresh", () => {
  it("по сигналу обновляет токен, и интерфейс видит новые claims без перезагрузки", async () => {
    const { centrifugo } = await renderSignedIn();

    centrifugo.publish(CHANNEL, { type: "auth.token_stale" });

    expect(await screen.findByText("verified: true")).toBeInTheDocument();
  });

  it("после обрыва с прежним токеном обновляет его: сигнал мог потеряться", async () => {
    const { centrifugo } = await renderSignedIn();

    centrifugo.dropConnections();

    expect(await screen.findByText("verified: true")).toBeInTheDocument();
  });

  it("если токен сменился, пока связи не было, после обрыва лишний раз не обновляет", async () => {
    const { centrifugo, subscribed, refreshCount } = await renderSignedIn();
    const onInterrupted = vi.fn();
    const stopInterruptionProbe = subscribeToPersonalSignals({ onPublication: () => {}, onInterrupted });

    centrifugo.dropConnections();
    await vi.waitFor(() => expect(onInterrupted).toHaveBeenCalledOnce(), WAIT);
    act(() => setAccessToken(FRESH_TOKEN));
    await vi.waitFor(() => expect(subscribed).toEqual([false, true]), WAIT);

    // Only the bootstrap one: the hook would have called fetch synchronously on the resubscribe.
    expect(refreshCount()).toBe(1);
    stopInterruptionProbe();
  });
});
