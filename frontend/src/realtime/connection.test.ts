import { http, HttpResponse } from "msw";
import { afterEach, describe, expect, it, vi } from "vitest";

import { on } from "../auth/events";
import { clearAccessToken, getAccessToken, setAccessToken } from "../auth/tokenStore";
import { installCentrifugo } from "../test/centrifugo";
import { makeAccessToken, server } from "../test/handlers";
import { subscribeToChannel, subscribeToPersonalSignals, type ChannelHandlers } from "./connection";

const LATER_EXP = 4_102_444_801;
const WAIT = { timeout: 3000 };

const cleanups: (() => void)[] = [];

/** Subscribes until the end of the test and records what the listener received. */
function listenToPersonalSignals() {
  const received: unknown[] = [];
  const subscribed: boolean[] = [];
  const onInterrupted = vi.fn<() => void>();
  cleanups.push(
    subscribeToPersonalSignals({
      onPublication: (data) => received.push(data),
      onSubscribed: ({ isResubscribe }) => subscribed.push(isResubscribe),
      onInterrupted,
    }),
  );
  return { received, subscribed, onInterrupted };
}

/** Answers `/refresh/` with `respond` and counts the requests. */
function stubRefresh(respond: () => Response): { readonly count: () => number } {
  let count = 0;
  server.use(
    http.post("/v1/auth/refresh/", () => {
      count += 1;
      return respond();
    }),
  );
  return { count: () => count };
}

function refreshedWith(accessToken: string): () => Response {
  return () => HttpResponse.json({ accessToken });
}

function setVisibility(state: DocumentVisibilityState): void {
  vi.spyOn(document, "visibilityState", "get").mockReturnValue(state);
  document.dispatchEvent(new Event("visibilitychange"));
}

function silent(): ChannelHandlers {
  return { onPublication: () => {} };
}

afterEach(() => {
  cleanups.splice(0).forEach((cleanup) => cleanup());
  clearAccessToken();
});

describe("соединение и сессия", () => {
  it("подключается с токеном сессии и доставляет сообщение личного канала", async () => {
    const centrifugo = installCentrifugo();
    const token = makeAccessToken({ sub: "user-1" });
    setAccessToken(token);

    const { received, subscribed } = listenToPersonalSignals();
    await vi.waitFor(() => expect(subscribed).toEqual([false]), WAIT);
    centrifugo.publish("signals:#user-1", { type: "test.signal" });

    await vi.waitFor(() => expect(received).toEqual([{ type: "test.signal" }]), WAIT);
    expect(centrifugo.connectTokens).toEqual([token]);
  });

  it("без сессии не подключается, а после входа подключается сам", async () => {
    const centrifugo = installCentrifugo();
    const { subscribed } = listenToPersonalSignals();
    expect(centrifugo.openConnections()).toBe(0);

    const token = makeAccessToken({ sub: "user-1" });
    setAccessToken(token);

    await vi.waitFor(() => expect(subscribed).toEqual([false]), WAIT);
    expect(centrifugo.connectTokens).toEqual([token]);
  });

  it("выход закрывает соединение, повторный вход тем же аккаунтом открывает новое с новым токеном", async () => {
    const centrifugo = installCentrifugo();
    const first = makeAccessToken({ sub: "user-1" });
    setAccessToken(first);
    const { subscribed } = listenToPersonalSignals();
    await vi.waitFor(() => expect(subscribed).toHaveLength(1), WAIT);

    clearAccessToken();
    await vi.waitFor(() => expect(centrifugo.openConnections()).toBe(0), WAIT);
    const second = makeAccessToken({ sub: "user-1", exp: LATER_EXP });
    setAccessToken(second);

    await vi.waitFor(() => expect(subscribed).toHaveLength(2), WAIT);
    expect(centrifugo.connectTokens).toEqual([first, second]);
  });

  it("при смене аккаунта слушатель переходит на канал нового и прежний не подписывает", async () => {
    const centrifugo = installCentrifugo();
    setAccessToken(makeAccessToken({ sub: "user-1" }));
    const { received, subscribed } = listenToPersonalSignals();
    await vi.waitFor(() => expect(subscribed).toHaveLength(1), WAIT);

    const second = makeAccessToken({ sub: "user-2" });
    setAccessToken(second);
    await vi.waitFor(() => expect(subscribed).toHaveLength(2), WAIT);
    centrifugo.publish("signals:#user-2", { type: "test.signal" });

    await vi.waitFor(() => expect(received).toEqual([{ type: "test.signal" }]), WAIT);
    expect(centrifugo.connectTokens[1]).toBe(second);
    expect(centrifugo.subscriptions.map(({ channel }) => channel)).toEqual(["signals:#user-1", "signals:#user-2"]);
  });

  it("новый токен того же аккаунта соединение не трогает", async () => {
    const centrifugo = installCentrifugo();
    setAccessToken(makeAccessToken({ sub: "user-1" }));
    const { received, subscribed } = listenToPersonalSignals();
    await vi.waitFor(() => expect(subscribed).toHaveLength(1), WAIT);

    setAccessToken(makeAccessToken({ sub: "user-1", exp: LATER_EXP }));
    centrifugo.publish("signals:#user-1", { type: "test.signal" });

    await vi.waitFor(() => expect(received).toHaveLength(1), WAIT);
    expect(centrifugo.connectTokens).toHaveLength(1);
  });
});

describe("подписки", () => {
  it("два слушателя канала делят одну подписку, и закрывает её уход последнего", async () => {
    const centrifugo = installCentrifugo();
    setAccessToken(makeAccessToken({ sub: "user-1" }));
    const { received, subscribed } = listenToPersonalSignals();
    const leave = subscribeToPersonalSignals(silent());
    await vi.waitFor(() => expect(subscribed).toHaveLength(1), WAIT);

    leave();
    centrifugo.publish("signals:#user-1", { type: "test.signal" });
    await vi.waitFor(() => expect(received).toHaveLength(1), WAIT);
    expect(centrifugo.unsubscribedChannels).toEqual([]);
    cleanups.splice(0).forEach((cleanup) => cleanup());

    await vi.waitFor(() => expect(centrifugo.unsubscribedChannels).toEqual(["signals:#user-1"]), WAIT);
    expect(centrifugo.subscriptions).toHaveLength(1);
  });

  it("канал со своим токеном подписки подписывается с ним", async () => {
    const centrifugo = installCentrifugo();
    setAccessToken(makeAccessToken({ sub: "user-1" }));

    cleanups.push(subscribeToChannel("group:list", silent(), { getToken: async () => "subscription-token" }));

    await vi.waitFor(
      () => expect(centrifugo.subscriptions).toEqual([{ channel: "group:list", token: "subscription-token" }]),
      WAIT,
    );
  });

  it("после обрыва сообщает слушателю о разрыве и о повторной подписке", async () => {
    const centrifugo = installCentrifugo();
    setAccessToken(makeAccessToken({ sub: "user-1" }));
    const { subscribed, onInterrupted } = listenToPersonalSignals();
    await vi.waitFor(() => expect(subscribed).toEqual([false]), WAIT);

    centrifugo.dropConnections();

    await vi.waitFor(() => expect(subscribed).toEqual([false, true]), WAIT);
    expect(onInterrupted).toHaveBeenCalledOnce();
  });
});

describe("токен соединения", () => {
  it("истёкший токен сначала обновляет и подключается уже с новым", async () => {
    const centrifugo = installCentrifugo();
    const fresh = makeAccessToken({ sub: "user-1" });
    stubRefresh(refreshedWith(fresh));
    setAccessToken(makeAccessToken({ sub: "user-1", exp: 1 }));

    const { subscribed } = listenToPersonalSignals();

    await vi.waitFor(() => expect(subscribed).toHaveLength(1), WAIT);
    expect(centrifugo.connectTokens).toEqual([fresh]);
  });

  it("отклонённый сервером токен второй раз не отдаёт, а обновляет", async () => {
    // Local clocks behind the server: the token looks alive here and expired there.
    const rejected = makeAccessToken({ sub: "user-1" });
    const fresh = makeAccessToken({ sub: "user-1", exp: LATER_EXP });
    const centrifugo = installCentrifugo({ rejectedTokens: [rejected] });
    const refresh = stubRefresh(refreshedWith(fresh));
    setAccessToken(rejected);

    const { subscribed } = listenToPersonalSignals();

    await vi.waitFor(() => expect(subscribed).toHaveLength(1), WAIT);
    expect(centrifugo.connectTokens).toEqual([rejected, fresh]);
    expect(refresh.count()).toBe(1);
  });

  it("если сессия закончилась, сообщает auth-required и не подключается", async () => {
    const centrifugo = installCentrifugo();
    const authListener = vi.fn();
    cleanups.push(on("auth-required", authListener));
    setAccessToken(makeAccessToken({ sub: "user-1", exp: 1 }));

    listenToPersonalSignals();

    await vi.waitFor(() => expect(authListener).toHaveBeenCalledOnce(), WAIT);
    expect(centrifugo.connectTokens).toEqual([]);
  });

  it("если бэкенд недоступен, сессию не завершает и подключается, когда он ответит", async () => {
    installCentrifugo();
    const authListener = vi.fn();
    cleanups.push(on("auth-required", authListener));
    let isDown = true;
    const refresh = stubRefresh(() =>
      isDown
        ? HttpResponse.json({ code: "internal_error", message: "x" }, { status: 503 })
        : refreshedWith(makeAccessToken({ sub: "user-1" }))(),
    );
    setAccessToken(makeAccessToken({ sub: "user-1", exp: 1 }));

    const { subscribed } = listenToPersonalSignals();
    await vi.waitFor(() => expect(refresh.count()).toBe(2), WAIT);
    isDown = false;

    await vi.waitFor(() => expect(subscribed).toHaveLength(1), WAIT);
    expect(authListener).not.toHaveBeenCalled();
  });

  it("скрытая вкладка токен не обновляет, а подключается, когда её откроют", async () => {
    const centrifugo = installCentrifugo();
    const stale = makeAccessToken({ sub: "user-1", exp: 1 });
    const fresh = makeAccessToken({ sub: "user-1" });
    const refresh = stubRefresh(refreshedWith(fresh));
    setVisibility("hidden");
    setAccessToken(stale);
    const { subscribed } = listenToPersonalSignals();
    // The SDK chunk is cached after the first import, so a macrotask is enough for the token request to run.
    await new Promise((resolve) => setTimeout(resolve, 0));
    expect(refresh.count()).toBe(0);
    expect(getAccessToken()).toBe(stale);

    setVisibility("visible");

    await vi.waitFor(() => expect(subscribed).toHaveLength(1), WAIT);
    expect(centrifugo.connectTokens).toEqual([fresh]);
    expect(refresh.count()).toBe(1);
  });

  it("подключённая вкладка, скрытая к истечению токена, отключается, а открытая берёт новый", async () => {
    const expiredTokens: string[] = [];
    const centrifugo = installCentrifugo({ rejectedTokens: expiredTokens, tokenTtlSeconds: 1 });
    const first = makeAccessToken({ sub: "user-1" });
    const fresh = makeAccessToken({ sub: "user-1", exp: LATER_EXP });
    const refresh = stubRefresh(refreshedWith(fresh));
    setAccessToken(first);
    const { subscribed } = listenToPersonalSignals();
    await vi.waitFor(() => expect(subscribed).toEqual([false]), WAIT);

    setVisibility("hidden");
    await vi.waitFor(() => expect(centrifugo.openConnections()).toBe(0), WAIT);
    expect(refresh.count()).toBe(0);
    expiredTokens.push(first);
    setVisibility("visible");

    await vi.waitFor(() => expect(subscribed).toEqual([false, true]), WAIT);
    expect(centrifugo.connectTokens.at(-1)).toBe(fresh);
    expect(refresh.count()).toBe(1);
  });
});
