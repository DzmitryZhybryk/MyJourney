import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { on } from "../auth/events";
import { clearAccessToken, getAccessToken, setAccessToken } from "../auth/tokenStore";
import {
  broadcastAsAnotherTab,
  holdRefreshLockAsAnotherTab,
  installWebLocks,
  nextBroadcast,
  queuedForRefreshLock,
  uninstallWebLocks,
} from "../test/crossTab";
import { deferred } from "../test/deferred";
import { jsonResponse, type FetchSignature } from "../test/fetchStub";
import { appFetch, ensureRefreshed, refreshAccessToken, runBetweenRefreshes } from "./client";
import { ApiError } from "./errors";

const REFRESH_PATH = "/v1/auth/refresh/";
// The transport builds a `Request`, which does not resolve a relative path outside a browser, so
// addresses in tests are absolute (in the app `sdk.ts` supplies the baseUrl).
const ORIGIN = "https://app.test";

/** The n-th request the `fetch` stub received. */
function requestAt(mock: ReturnType<typeof vi.fn<FetchSignature>>, index: number): Request {
  return mock.mock.calls[index][0] as Request;
}

/** Counts how many times exactly `/v1/auth/refresh/` was called. */
function refreshCallCount(mock: ReturnType<typeof vi.fn<FetchSignature>>): number {
  return mock.mock.calls.filter(([url]) => url === REFRESH_PATH).length;
}

function hangUntilAborted(...[, init]: Parameters<FetchSignature>): Promise<Response> {
  return new Promise((_resolve, reject) => {
    init?.signal?.addEventListener("abort", () => reject(init.signal?.reason));
  });
}

let fetchMock: ReturnType<typeof vi.fn<FetchSignature>>;

beforeEach(() => {
  fetchMock = vi.fn<FetchSignature>();
  vi.stubGlobal("fetch", fetchMock);
});

describe("appFetch", () => {
  it("отдаёт успешный ответ как есть — разбор тела на стороне SDK", async () => {
    fetchMock.mockResolvedValueOnce(jsonResponse(200, { id: 1 }));

    const response = await appFetch(`${ORIGIN}/v1/x/`);

    expect(response.status).toBe(200);
    expect(await response.json()).toEqual({ id: 1 });
  });

  it("подставляет Authorization и credentials include", async () => {
    setAccessToken("my-token");
    fetchMock.mockResolvedValueOnce(jsonResponse(200, {}));

    await appFetch(`${ORIGIN}/v1/x/`);

    const request = requestAt(fetchMock, 0);
    expect(request.headers.get("Authorization")).toBe("Bearer my-token");
    expect(request.credentials).toBe("include");
  });

  it("не добавляет Authorization без токена", async () => {
    fetchMock.mockResolvedValueOnce(jsonResponse(200, {}));

    await appFetch(`${ORIGIN}/v1/x/`);

    expect(requestAt(fetchMock, 0).headers.has("Authorization")).toBe(false);
  });

  it("на 401 invalid_credentials не делает refresh и бросает ApiError", async () => {
    fetchMock.mockResolvedValueOnce(jsonResponse(401, { code: "auth.invalid_credentials", message: "x" }));

    await expect(appFetch(`${ORIGIN}/v1/auth/login/`, { method: "POST" })).rejects.toMatchObject({
      status: 401,
      code: "auth.invalid_credentials",
    });
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it("на прочий 401 делает один refresh и повторяет запрос ВМЕСТЕ С ТЕЛОМ", async () => {
    // A request body is a one-shot stream: without a clone before the first send the retry would go
    // out empty and a POST after an expired token would silently lose its payload.
    fetchMock
      .mockResolvedValueOnce(jsonResponse(401, { code: "auth.invalid_access_token", message: "x" }))
      .mockResolvedValueOnce(jsonResponse(200, { accessToken: "new-token" }))
      .mockResolvedValueOnce(jsonResponse(200, { ok: true }));

    const response = await appFetch(`${ORIGIN}/v1/protected/`, {
      method: "POST",
      body: JSON.stringify({ a: 1 }),
      headers: { "Content-Type": "application/json" },
    });

    expect(await response.json()).toEqual({ ok: true });
    expect(getAccessToken()).toBe("new-token");
    expect(refreshCallCount(fetchMock)).toBe(1);
    const retried = requestAt(fetchMock, 2);
    expect(retried.method).toBe("POST");
    expect(await retried.text()).toBe(JSON.stringify({ a: 1 }));
  });

  it("на 403 permission_required делает один refresh и повторяет запрос со свежим токеном", async () => {
    // The access token lives for minutes: a right granted meanwhile reaches the client only with a new token.
    setAccessToken("token-without-right");
    fetchMock
      .mockResolvedValueOnce(jsonResponse(403, { code: "permission_required", message: "x" }))
      .mockResolvedValueOnce(jsonResponse(200, { accessToken: "token-with-right" }))
      .mockResolvedValueOnce(jsonResponse(200, { ok: true }));

    const response = await appFetch(`${ORIGIN}/v1/admin/x/`);

    expect(await response.json()).toEqual({ ok: true });
    expect(refreshCallCount(fetchMock)).toBe(1);
    expect(requestAt(fetchMock, 2).headers.get("Authorization")).toBe("Bearer token-with-right");
  });

  it("на прочий 403 не делает refresh и бросает ApiError", async () => {
    fetchMock.mockResolvedValueOnce(jsonResponse(403, { code: "permission_denied", message: "x" }));

    await expect(appFetch(`${ORIGIN}/v1/x/`)).rejects.toMatchObject({ status: 403, code: "permission_denied" });
    expect(refreshCallCount(fetchMock)).toBe(0);
  });

  it("повтор после refresh уходит с НОВЫМ токеном, а не с протухшим", async () => {
    setAccessToken("stale-token");
    fetchMock
      .mockResolvedValueOnce(jsonResponse(401, { code: "auth.invalid_access_token", message: "x" }))
      .mockResolvedValueOnce(jsonResponse(200, { accessToken: "fresh-token" }))
      .mockResolvedValueOnce(jsonResponse(200, { ok: true }));

    await appFetch(`${ORIGIN}/v1/protected/`);

    expect(requestAt(fetchMock, 0).headers.get("Authorization")).toBe("Bearer stale-token");
    expect(requestAt(fetchMock, 2).headers.get("Authorization")).toBe("Bearer fresh-token");
  });

  it("если повтор после refresh упал — бросает ошибку повтора", async () => {
    fetchMock
      .mockResolvedValueOnce(jsonResponse(401, { code: "auth.invalid_access_token", message: "x" }))
      .mockResolvedValueOnce(jsonResponse(200, { accessToken: "new-token" }))
      .mockResolvedValueOnce(jsonResponse(500, { code: "internal_error", message: "x" }));

    await expect(appFetch(`${ORIGIN}/v1/protected/`)).rejects.toMatchObject({
      status: 500,
      code: "internal_error",
    });
  });

  // account_not_found: a valid token whose account is gone ends the session the same way.
  it.each(["auth.invalid_access_token", "auth.account_not_found"])(
    "если refresh после 401 %s не удался — эмитит auth-required и бросает исходную ошибку",
    async (code) => {
      const authListener = vi.fn();
      const off = on("auth-required", authListener);
      fetchMock
        .mockResolvedValueOnce(jsonResponse(401, { code, message: "x" }))
        .mockResolvedValueOnce(jsonResponse(401, { code: "auth.invalid_refresh_token", message: "x" }));

      const error: unknown = await appFetch(`${ORIGIN}/v1/x/`).catch((reason: unknown) => reason);

      expect(error).toBeInstanceOf(ApiError);
      expect(error).toMatchObject({ status: 401, code });
      expect(authListener).toHaveBeenCalledTimes(1);
      off();
    },
  );

  it("если refresh после 403 permission_required упал по сети — не завершает сессию и бросает 403", async () => {
    const authListener = vi.fn();
    const off = on("auth-required", authListener);
    fetchMock
      .mockResolvedValueOnce(jsonResponse(403, { code: "permission_required", message: "x" }))
      .mockRejectedValue(new TypeError("Failed to fetch"));

    const error: unknown = await appFetch(`${ORIGIN}/v1/x/`).catch((reason: unknown) => reason);

    expect(error).toMatchObject({ status: 403, code: "permission_required" });
    expect(authListener).not.toHaveBeenCalled();
    off();
  });

  it("на ошибку без валидного JSON-тела отдаёт unknown_error", async () => {
    fetchMock.mockResolvedValueOnce(
      new Response("<html>502</html>", { status: 502, headers: { "Content-Type": "text/html" } }),
    );

    await expect(appFetch(`${ORIGIN}/v1/x/`)).rejects.toMatchObject({ status: 502, code: "unknown_error" });
  });

  it("на ошибку с JSON-телом без code отдаёт unknown_error", async () => {
    fetchMock.mockResolvedValueOnce(jsonResponse(404, { detail: "Not Found" }));

    await expect(appFetch(`${ORIGIN}/v1/x/`)).rejects.toMatchObject({ status: 404, code: "unknown_error" });
  });

  it("из тела ошибки бэкенда берёт code и details", async () => {
    fetchMock.mockResolvedValueOnce(
      jsonResponse(429, {
        code: "auth.resend_cooldown",
        message: "x",
        details: { retry_after_seconds: 5 },
        timestamp: "2027-01-02T03:12:35.917153Z",
      }),
    );

    await expect(appFetch(`${ORIGIN}/v1/x/`)).rejects.toMatchObject({
      status: 429,
      code: "auth.resend_cooldown",
      details: { retry_after_seconds: 5 },
    });
  });

  it("на 401 самого /refresh/ не уходит в цикл refresh", async () => {
    fetchMock.mockResolvedValueOnce(jsonResponse(401, { code: "auth.invalid_refresh_token", message: "x" }));

    await expect(appFetch(`${ORIGIN}${REFRESH_PATH}`, { method: "POST" })).rejects.toMatchObject({ status: 401 });
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });
});

describe("ensureRefreshed", () => {
  it("два параллельных вызова делают один запрос /refresh/ (single-flight)", async () => {
    const inFlight = deferred<Response>();
    fetchMock.mockReturnValueOnce(inFlight.promise);

    const first = ensureRefreshed();
    const second = ensureRefreshed();
    inFlight.resolve(jsonResponse(200, { accessToken: "shared" }));
    const [firstResult, secondResult] = await Promise.all([first, second]);

    expect(firstResult).toBe(true);
    expect(secondResult).toBe(true);
    expect(refreshCallCount(fetchMock)).toBe(1);
    expect(getAccessToken()).toBe("shared");
  });

  it.each([401, 429])("на %i от /refresh/ возвращает false без повтора", async (status) => {
    fetchMock.mockResolvedValueOnce(jsonResponse(status, { code: "rejected", message: "x" }));

    expect(await ensureRefreshed()).toBe(false);
    expect(getAccessToken()).toBeNull();
    expect(refreshCallCount(fetchMock)).toBe(1);
  });

  it("на 200 от /refresh/ с телом не по схеме возвращает false без повтора и токен не пишет", async () => {
    fetchMock.mockResolvedValue(jsonResponse(200, { token: "renamed-field" }));

    expect(await ensureRefreshed()).toBe(false);
    expect(getAccessToken()).toBeNull();
    expect(refreshCallCount(fetchMock)).toBe(1);
  });

  it("если /refresh/ упал по сети — сразу повторяет его и берёт токен повтора", async () => {
    fetchMock
      .mockRejectedValueOnce(new TypeError("Failed to fetch"))
      .mockResolvedValueOnce(jsonResponse(200, { accessToken: "from-retry" }));

    expect(await ensureRefreshed()).toBe(true);
    expect(getAccessToken()).toBe("from-retry");
    expect(refreshCallCount(fetchMock)).toBe(2);
  });

  it.each([500, 503])("на %i от /refresh/ сразу повторяет его и берёт токен повтора", async (status) => {
    fetchMock
      .mockResolvedValueOnce(jsonResponse(status, { code: "internal_error", message: "x" }))
      .mockResolvedValueOnce(jsonResponse(200, { accessToken: "from-retry" }));

    expect(await ensureRefreshed()).toBe(true);
    expect(getAccessToken()).toBe("from-retry");
    expect(refreshCallCount(fetchMock)).toBe(2);
  });

  it("после второго сбоя подряд возвращает false и третьей попытки не делает", async () => {
    fetchMock.mockRejectedValue(new TypeError("Failed to fetch"));

    expect(await ensureRefreshed()).toBe(false);
    expect(refreshCallCount(fetchMock)).toBe(2);
  });

  it("если повтор получил 401 — возвращает false", async () => {
    fetchMock
      .mockResolvedValueOnce(jsonResponse(503, { code: "service_unavailable", message: "x" }))
      .mockResolvedValueOnce(jsonResponse(401, { code: "auth.invalid_refresh_token", message: "x" }));

    expect(await ensureRefreshed()).toBe(false);
    expect(refreshCallCount(fetchMock)).toBe(2);
  });
});

describe("refreshAccessToken", () => {
  it("успешный refresh отдаёт токен, уже записанный в хранилище", async () => {
    fetchMock.mockResolvedValueOnce(jsonResponse(200, { accessToken: "fresh" }));

    expect(await refreshAccessToken()).toEqual({ type: "refreshed", accessToken: "fresh" });
    expect(getAccessToken()).toBe("fresh");
  });

  it("отказ сервера — failed: сессии больше нет", async () => {
    fetchMock.mockResolvedValueOnce(jsonResponse(401, { code: "auth.invalid_refresh_token", message: "x" }));

    expect(await refreshAccessToken()).toEqual({ type: "failed" });
  });

  it("два сбоя подряд — unavailable: сессия может быть жива", async () => {
    fetchMock
      .mockRejectedValueOnce(new TypeError("Failed to fetch"))
      .mockResolvedValueOnce(jsonResponse(503, { code: "service_unavailable", message: "x" }));

    expect(await refreshAccessToken()).toEqual({ type: "unavailable" });
  });
});

describe("ensureRefreshed между вкладками", () => {
  beforeEach(() => {
    installWebLocks();
  });

  afterEach(() => {
    uninstallWebLocks();
  });

  it("токен от вкладки, державшей блокировку, становится токеном этой вкладки без своего /refresh/", async () => {
    await holdRefreshLockAsAnotherTab();

    const result = ensureRefreshed();
    broadcastAsAnotherTab({ type: "refreshed", accessToken: "from-other-tab" });

    expect(await result).toBe(true);
    expect(getAccessToken()).toBe("from-other-tab");
    expect(refreshCallCount(fetchMock)).toBe(0);
  });

  it("рассылает другим вкладкам токен, полученный своим /refresh/", async () => {
    fetchMock.mockResolvedValueOnce(jsonResponse(200, { accessToken: "fresh" }));
    const broadcast = nextBroadcast();

    await ensureRefreshed();

    expect(await broadcast).toEqual({ type: "refreshed", accessToken: getAccessToken() });
  });

  it("токен, разосланный, пока вкладка сама не обновляется, её токен не меняет", async () => {
    // A tab that has just logged out must not get a session back from its neighbour's refresh.
    setAccessToken("mine");
    const delivered = nextBroadcast();

    broadcastAsAnotherTab({ type: "refreshed", accessToken: "from-other-tab" });
    await delivered;

    expect(getAccessToken()).toBe("mine");
  });

  it("зависший /refresh/ обрывается по таймауту и сразу повторяется", async () => {
    const timeout = new AbortController();
    vi.spyOn(AbortSignal, "timeout").mockReturnValueOnce(timeout.signal);
    fetchMock
      .mockImplementationOnce(hangUntilAborted)
      .mockResolvedValueOnce(jsonResponse(200, { accessToken: "from-retry" }));

    const refreshed = ensureRefreshed();
    await vi.waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(1));
    timeout.abort(new DOMException("timed out", "TimeoutError"));

    expect(await refreshed).toBe(true);
    expect(getAccessToken()).toBe("from-retry");
  });

  it("зависшие /refresh/ и его повтор обрываются по таймауту и отпускают очередь следующему", async () => {
    const firstTimeout = new AbortController();
    const retryTimeout = new AbortController();
    vi.spyOn(AbortSignal, "timeout")
      .mockReturnValueOnce(firstTimeout.signal)
      .mockReturnValueOnce(retryTimeout.signal);
    fetchMock.mockImplementationOnce(hangUntilAborted).mockImplementationOnce(hangUntilAborted);

    const hung = ensureRefreshed();
    await vi.waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(1));
    firstTimeout.abort(new DOMException("timed out", "TimeoutError"));
    await vi.waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(2));
    retryTimeout.abort(new DOMException("timed out", "TimeoutError"));

    expect(await hung).toBe(false);
    fetchMock.mockResolvedValueOnce(jsonResponse(200, { accessToken: "after-timeout" }));
    expect(await ensureRefreshed()).toBe(true);
  });

  it("повтор /refresh/ идёт под той же блокировкой: другая вкладка ждёт его конца", async () => {
    const retry = deferred<Response>();
    fetchMock.mockRejectedValueOnce(new TypeError("Failed to fetch")).mockReturnValueOnce(retry.promise);

    const refreshed = ensureRefreshed();
    await vi.waitFor(() => expect(refreshCallCount(fetchMock)).toBe(2));
    const otherTabHolds = holdRefreshLockAsAnotherTab();
    await vi.waitFor(async () => expect(await queuedForRefreshLock()).toBe(1));
    retry.resolve(jsonResponse(200, { accessToken: "from-retry" }));

    expect(await refreshed).toBe(true);
    (await otherTabHolds)();
  });

  it("после повтора рассылает другим вкладкам одно сообщение — токен повтора", async () => {
    fetchMock
      .mockRejectedValueOnce(new TypeError("Failed to fetch"))
      .mockResolvedValueOnce(jsonResponse(200, { accessToken: "from-retry" }));
    const broadcast = nextBroadcast();

    await ensureRefreshed();

    expect(await broadcast).toEqual({ type: "refreshed", accessToken: "from-retry" });
  });

  it("если браузер отказал в блокировке, отвечает unavailable, а не падает", async () => {
    Object.defineProperty(navigator, "locks", {
      configurable: true,
      value: { request: () => Promise.reject(new DOMException("Document is not fully active", "InvalidStateError")) },
    });

    expect(await refreshAccessToken()).toEqual({ type: "unavailable" });
    expect(refreshCallCount(fetchMock)).toBe(0);
  });

  it("запрос выхода уходит только после того, как другая вкладка закончит рефреш", async () => {
    const release = await holdRefreshLockAsAnotherTab();
    const request = vi.fn(async () => undefined);

    const loggedOut = runBetweenRefreshes(request);
    await vi.waitFor(async () => expect(await queuedForRefreshLock()).toBe(1));
    expect(request).not.toHaveBeenCalled();
    release();
    await loggedOut;

    expect(request).toHaveBeenCalledOnce();
  });

  it("рефреш, начатый, пока выход ждёт в очереди, идёт после выхода и не запирает очередь", async () => {
    const release = await holdRefreshLockAsAnotherTab();
    const loggedOut = runBetweenRefreshes(async () => undefined);
    await vi.waitFor(async () => expect(await queuedForRefreshLock()).toBe(1));
    fetchMock.mockResolvedValueOnce(jsonResponse(401, { code: "auth.invalid_refresh_token", message: "x" }));

    const refreshed = ensureRefreshed();
    release();
    await loggedOut;

    expect(await refreshed).toBe(false);
  });

  it("токен от рефреша, начатого до выхода, не возвращает сессию после выхода", async () => {
    const release = await holdRefreshLockAsAnotherTab();
    const refreshed = ensureRefreshed();
    const loggedOut = runBetweenRefreshes(async () => undefined).then(() => clearAccessToken());

    broadcastAsAnotherTab({ type: "refreshed", accessToken: "from-other-tab" });
    expect(await refreshed).toBe(true);
    release();
    await loggedOut;

    expect(getAccessToken()).toBeNull();
  });
});

describe("runBetweenRefreshes", () => {
  it("ждёт рефреш этой вкладки и отправляет запрос уже после него", async () => {
    const inFlight = deferred<Response>();
    fetchMock.mockReturnValueOnce(inFlight.promise);
    let tokenWhenSent: string | null = "not sent";

    void ensureRefreshed();
    const loggedOut = runBetweenRefreshes(async () => {
      tokenWhenSent = getAccessToken();
    });
    inFlight.resolve(jsonResponse(200, { accessToken: "fresh" }));
    await loggedOut;

    expect(tokenWhenSent).toBe("fresh");
  });

  it("отдаёт запросу сигнал таймаута, чтобы зависший сервер не держал очередь вкладок", async () => {
    const timeout = new AbortController();
    vi.spyOn(AbortSignal, "timeout").mockReturnValueOnce(timeout.signal);

    const received = await runBetweenRefreshes(async (signal) => signal);

    expect(received).toBe(timeout.signal);
  });
});
