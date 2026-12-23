import { http, HttpResponse } from "msw";
import { afterEach, describe, expect, it, vi } from "vitest";

import { getCurrentAccountQueryKey } from "../api/sdk";
import { subscribeToPersonalSignals } from "../realtime/connection";
import { installCentrifugo } from "../test/centrifugo";
import { makeAccessToken, server, TEST_CURRENT_ACCOUNT } from "../test/handlers";
import { createTestQueryClient, renderWithProviders, screen } from "../test/render";
import { useIsAdmin } from "./roles";
import { setAccessToken } from "./tokenStore";
import { useAuth } from "./useAuth";

const CHANNEL = "signals:#user-1";
const WAIT = { timeout: 3000 };

interface AccountState {
  readonly emailVerified: boolean;
  readonly role: "user" | "admin";
}

const INITIAL: AccountState = { emailVerified: false, role: "user" };

let stopWatching: () => void = () => {};

function ClaimsProbe() {
  return <p>{`verified: ${useAuth().emailVerified}, admin: ${useIsAdmin()}`}</p>;
}

function tokenFor({ emailVerified, role }: AccountState): string {
  return makeAccessToken({ sub: "user-1", email_verified: emailVerified, role });
}

/** The backend's account: `/me/` and `/refresh/` answer with its current state, like the real ones. */
function installAccount(state: AccountState = INITIAL) {
  let current = state;
  let isRefreshDown = false;
  let refreshes = 0;
  let reads = 0;
  let answersAllowed: Promise<void> = Promise.resolve();
  server.use(
    http.get("/v1/auth/me/", async () => {
      reads += 1;
      const response = HttpResponse.json({ ...TEST_CURRENT_ACCOUNT, ...current });
      await answersAllowed;
      return response;
    }),
    http.post("/v1/auth/refresh/", () => {
      refreshes += 1;
      return isRefreshDown
        ? HttpResponse.json({ code: "internal_error", message: "x" }, { status: 503 })
        : HttpResponse.json({ accessToken: tokenFor(current) });
    }),
  );

  return {
    change: (next: Partial<AccountState>) => {
      current = { ...current, ...next };
    },
    setRefreshDown: (isDown: boolean) => {
      isRefreshDown = isDown;
    },
    /** Reads already see the account but their answers wait for the returned function. */
    holdAnswers: (): (() => void) => {
      let release: () => void = () => {};
      answersAllowed = new Promise((resolve) => {
        release = resolve;
      });
      return () => release();
    },
    readCount: () => reads,
    refreshCount: () => refreshes,
  };
}

/** Opens a tab that already holds a token of the initial account state. */
function renderTab() {
  setAccessToken(tokenFor(INITIAL));
  const queryClient = createTestQueryClient();
  renderWithProviders(<ClaimsProbe />, { withAuthProvider: true, queryClient });
  const subscribed: boolean[] = [];
  stopWatching = subscribeToPersonalSignals({
    onPublication: () => {},
    onSubscribed: ({ isResubscribe }) => subscribed.push(isResubscribe),
  });

  /** Waits until the tab has subscribed `times` times and the account read each one asks for has arrived. */
  async function settled(times: number): Promise<void> {
    await vi.waitFor(() => {
      expect(subscribed).toHaveLength(times);
      expect(queryClient.getQueryState(getCurrentAccountQueryKey())).toMatchObject({
        status: "success",
        fetchStatus: "idle",
        isInvalidated: false,
      });
    }, WAIT);
  }

  return { settled, subscribed };
}

afterEach(() => {
  stopWatching();
});

describe("useTokenStaleRefresh", () => {
  it("по сигналу обновляет токен, и интерфейс видит новые claims без перезагрузки", async () => {
    const centrifugo = installCentrifugo();
    const account = installAccount();
    const { settled } = renderTab();
    await settled(1);

    account.change({ emailVerified: true });
    centrifugo.publish(CHANNEL, { type: "auth.token_stale" });

    expect(await screen.findByText("verified: true, admin: false")).toBeInTheDocument();
  });

  it.each([
    { change: { emailVerified: true }, expected: "verified: true, admin: false" },
    { change: { role: "admin" }, expected: "verified: false, admin: true" },
  ] as const)("изменение, пропущенное за время обрыва, находит после подписки: $expected", async ({ change, expected }) => {
    const centrifugo = installCentrifugo();
    const account = installAccount();
    const { settled } = renderTab();
    await settled(1);

    account.change(change);
    centrifugo.dropConnections();

    expect(await screen.findByText(expected)).toBeInTheDocument();
    expect(account.refreshCount()).toBe(1);
  });

  it("ответ на чтение, начатое до изменения и подписки, не принимает за свежий", async () => {
    const centrifugo = installCentrifugo();
    const account = installAccount();
    const releaseAnswers = account.holdAnswers();
    const { subscribed } = renderTab();
    await vi.waitFor(() => {
      expect(subscribed).toHaveLength(1);
      expect(account.readCount()).toBeGreaterThanOrEqual(1);
    }, WAIT);

    account.change({ role: "admin" });
    centrifugo.dropConnections();
    await vi.waitFor(() => expect(subscribed).toHaveLength(2), WAIT);
    releaseAnswers();

    expect(await screen.findByText("verified: false, admin: true")).toBeInTheDocument();
  });

  it("если токен совпадает с аккаунтом, ни загрузка, ни обрыв его не обновляют", async () => {
    const centrifugo = installCentrifugo();
    const account = installAccount();
    const { settled } = renderTab();
    await settled(1);

    centrifugo.dropConnections();
    await settled(2);

    expect(account.refreshCount()).toBe(0);
  });

  it("если обновление не удалось, повторяет его после следующего чтения аккаунта с тем же ответом", async () => {
    const centrifugo = installCentrifugo();
    const account = installAccount({ emailVerified: true, role: "user" });
    account.setRefreshDown(true);
    const { settled } = renderTab();
    await settled(1);
    await vi.waitFor(() => expect(account.refreshCount()).toBeGreaterThanOrEqual(2), WAIT);
    expect(screen.getByText("verified: false, admin: false")).toBeInTheDocument();

    account.setRefreshDown(false);
    centrifugo.dropConnections();

    expect(await screen.findByText("verified: true, admin: false")).toBeInTheDocument();
  });
});
