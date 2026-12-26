import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import {
  broadcastAsAnotherTab,
  holdRefreshLockAsAnotherTab,
  installWebLocks,
  nextBroadcast,
  queuedForRefreshLock,
  uninstallWebLocks,
} from "../test/crossTab";
import { deferred } from "../test/deferred";
import { refreshAcrossTabs, runUnderRefreshLock, type RefreshOutcome } from "./crossTabRefresh";

const OWN_OUTCOME: RefreshOutcome = { type: "refreshed", accessToken: "own" };

beforeEach(() => {
  installWebLocks();
});

afterEach(() => {
  uninstallWebLocks();
});

describe("refreshAcrossTabs", () => {
  it("пока блокировку держит другая вкладка, ждёт в очереди и обновляет токен только после неё", async () => {
    const release = await holdRefreshLockAsAnotherTab();
    const refresh = vi.fn(async () => OWN_OUTCOME);

    const result = refreshAcrossTabs(refresh);
    await vi.waitFor(async () => expect(await queuedForRefreshLock()).toBe(1));
    expect(refresh).not.toHaveBeenCalled();
    release();

    expect(await result).toEqual(OWN_OUTCOME);
    expect(refresh).toHaveBeenCalledTimes(1);
  });

  it.each<RefreshOutcome>([
    { type: "refreshed", accessToken: "from-other-tab" },
    { type: "failed" },
    { type: "unavailable" },
  ])(
    "берёт ответ другой вкладки ($type) и выходит из очереди без своего запроса",
    async (answer) => {
      const release = await holdRefreshLockAsAnotherTab();
      const refresh = vi.fn(async () => OWN_OUTCOME);

      const result = refreshAcrossTabs(refresh);
      broadcastAsAnotherTab(answer);

      // Resolves while the other tab still holds the lock.
      expect(await result).toEqual(answer);
      // Node lists an aborted request until the lock frees, then drops it without a grant.
      release();
      await vi.waitFor(async () => expect(await queuedForRefreshLock()).toBe(0));
      expect(refresh).not.toHaveBeenCalled();
    },
  );

  it("пропускает сообщение чужого формата и берёт следующее корректное", async () => {
    await holdRefreshLockAsAnotherTab();
    const valid: RefreshOutcome = { type: "refreshed", accessToken: "valid" };

    const result = refreshAcrossTabs(async () => OWN_OUTCOME);
    broadcastAsAnotherTab({ type: "refreshed", accessToken: 42 }, valid);

    expect(await result).toEqual(valid);
  });

  it.each<RefreshOutcome>([OWN_OUTCOME, { type: "failed" }, { type: "unavailable" }])(
    "сама сходив за токеном, рассылает результат ($type) остальным вкладкам",
    async (outcome) => {
      const broadcast = nextBroadcast();

      await refreshAcrossTabs(async () => outcome);

      expect(await broadcast).toEqual(outcome);
    },
  );

  it("без Web Locks просто обновляет токен сама", async () => {
    uninstallWebLocks();

    expect(await refreshAcrossTabs(async () => OWN_OUTCOME)).toEqual(OWN_OUTCOME);
  });
});

describe("runUnderRefreshLock", () => {
  it("пока другая вкладка обновляет токен, ждёт и выполняет действие только после неё", async () => {
    const release = await holdRefreshLockAsAnotherTab();
    const action = vi.fn(async () => "done");

    const result = runUnderRefreshLock(action);
    await vi.waitFor(async () => expect(await queuedForRefreshLock()).toBe(1));
    expect(action).not.toHaveBeenCalled();
    release();

    expect(await result).toBe("done");
  });

  it("рефреш, запрошенный во время действия, ждёт его конца", async () => {
    const actionDone = deferred<void>();
    const action = runUnderRefreshLock(() => actionDone.promise);
    const refresh = vi.fn(async () => OWN_OUTCOME);

    const refreshed = refreshAcrossTabs(refresh);
    await vi.waitFor(async () => expect(await queuedForRefreshLock()).toBe(1));
    expect(refresh).not.toHaveBeenCalled();
    actionDone.resolve();
    await action;

    expect(await refreshed).toEqual(OWN_OUTCOME);
  });

  it("без Web Locks просто выполняет действие", async () => {
    uninstallWebLocks();

    expect(await runUnderRefreshLock(async () => "done")).toBe("done");
  });
});
