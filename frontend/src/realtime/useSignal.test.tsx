import { StrictMode } from "react";

import { renderHook } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import * as z from "zod/mini";

import { setAccessToken } from "../auth/tokenStore";
import { installCentrifugo, type CentrifugoServer } from "../test/centrifugo";
import { makeAccessToken } from "../test/handlers";
import { useSignal } from "./useSignal";

const CHANNEL = "signals:#user-1";
const WAIT = { timeout: 3000 };
const signalSchema = z.object({ type: z.literal("test.changed"), id: z.number() });

type TestSignal = z.infer<typeof signalSchema>;

/** Mounts the hook under StrictMode, as the app does, and waits for its subscription. */
async function renderSubscribed(centrifugo: CentrifugoServer, onSignal: (signal: TestSignal) => void) {
  setAccessToken(makeAccessToken({ sub: "user-1" }));
  const onSubscribed = vi.fn();
  const hook = renderHook(
    (props: { readonly onSignal: (signal: TestSignal) => void }) =>
      useSignal(signalSchema, { onSignal: props.onSignal, onSubscribed }),
    { wrapper: StrictMode, initialProps: { onSignal } },
  );
  await vi.waitFor(() => expect(onSubscribed).toHaveBeenCalled(), WAIT);
  expect(centrifugo.openConnections()).toBe(1);
  return hook;
}

describe("useSignal", () => {
  it("под StrictMode отдаёт каждый сигнал один раз, а сообщения чужой формы пропускает", async () => {
    const centrifugo = installCentrifugo();
    const received: TestSignal[] = [];
    await renderSubscribed(centrifugo, (signal) => received.push(signal));

    centrifugo.publish(CHANNEL, { type: "other.changed", id: 1 });
    centrifugo.publish(CHANNEL, { type: "test.changed", id: "not a number" });
    centrifugo.publish(CHANNEL, { type: "test.changed", id: 2 });
    centrifugo.publish(CHANNEL, { type: "test.changed", id: 3 });

    await vi.waitFor(() => expect(received.at(-1)?.id).toBe(3), WAIT);
    expect(received.map(({ id }) => id)).toEqual([2, 3]);
  });

  it("после перерисовки зовёт новый обработчик, не подписываясь заново", async () => {
    const centrifugo = installCentrifugo();
    const first: TestSignal[] = [];
    const second: TestSignal[] = [];
    const { rerender } = await renderSubscribed(centrifugo, (signal) => first.push(signal));
    const subscriptionsBefore = centrifugo.subscriptions.length;

    rerender({ onSignal: (signal) => second.push(signal) });
    centrifugo.publish(CHANNEL, { type: "test.changed", id: 1 });

    await vi.waitFor(() => expect(second).toHaveLength(1), WAIT);
    expect(first).toEqual([]);
    expect(centrifugo.subscriptions).toHaveLength(subscriptionsBefore);
  });

  it("после размонтирования отписывается от канала", async () => {
    const centrifugo = installCentrifugo();
    const { unmount } = await renderSubscribed(centrifugo, () => {});
    const unsubscribedBefore = centrifugo.unsubscribedChannels.length;

    unmount();

    await vi.waitFor(() => expect(centrifugo.unsubscribedChannels).toHaveLength(unsubscribedBefore + 1), WAIT);
  });
});
