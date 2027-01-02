import * as z from "zod/mini";

// Shared with tabs still running an older build after a deploy: renaming either lets those tabs
// refresh in parallel with this one again.
const REFRESH_LOCK_NAME = "myjourney.auth.refresh";
const REFRESH_CHANNEL_NAME = "myjourney.auth.refresh";

const refreshOutcomeSchema = z.discriminatedUnion("type", [
  z.object({ type: z.literal("refreshed"), accessToken: z.string() }),
  z.object({ type: z.literal("failed") }),
  z.object({ type: z.literal("unavailable") }),
]);

export type RefreshOutcome = z.infer<typeof refreshOutcomeSchema>;

interface AnswerFromAnotherTab {
  /** Aborted once an answer arrives, so a queued lock request leaves the queue. */
  readonly signal: AbortSignal;
  readonly outcome: () => RefreshOutcome | null;
}

/**
 * Runs `refresh` so that one tab at a time talks to `/refresh/`.
 *
 * The backend rotates the refresh cookie with reuse detection: a tab presenting the cookie another
 * tab has just rotated ends the session all tabs of this browser share, unless the backend's reuse window
 * forgives it. The queue does not rely on that window, which an operator may turn off, and it spares a
 * rotation per tab. Tabs queue on a Web Lock; the holder
 * broadcasts its outcome, and a tab still queued takes it and leaves the queue instead of refreshing
 * again. Only a queued tab listens: a token broadcast to an idle tab, one just logged out included,
 * would bring back a session that tab has ended.
 */
export async function refreshAcrossTabs(refresh: () => Promise<RefreshOutcome>): Promise<RefreshOutcome> {
  // Without Web Locks (jsdom, browsers before 2022) the caller's in-tab single-flight is all there is.
  if (!("locks" in navigator)) {
    return refresh();
  }

  const channel = new BroadcastChannel(REFRESH_CHANNEL_NAME);
  const answer = listenForAnswer(channel);
  try {
    return await navigator.locks.request(REFRESH_LOCK_NAME, { signal: answer.signal }, async () => {
      const outcome = await refresh();
      channel.postMessage(outcome);
      return outcome;
    });
  } catch (error) {
    // The abort only removes a request still queued: once the lock is granted this tab's own outcome wins.
    const outcome = answer.outcome();
    if (outcome === null) {
      throw error;
    }

    return outcome;
  } finally {
    channel.close();
  }
}

/**
 * Runs `action` holding the refresh lock, broadcasting nothing: it waits for a refresh in flight in any
 * tab, and a refresh asked for meanwhile waits for it.
 */
export async function runUnderRefreshLock<T>(action: () => Promise<T>): Promise<T> {
  if (!("locks" in navigator)) {
    return action();
  }

  return navigator.locks.request(REFRESH_LOCK_NAME, action);
}

function listenForAnswer(channel: BroadcastChannel): AnswerFromAnotherTab {
  const controller = new AbortController();
  let received: RefreshOutcome | null = null;

  channel.onmessage = (event: MessageEvent<unknown>) => {
    const parsed = refreshOutcomeSchema.safeParse(event.data);
    if (parsed.success && received === null) {
      received = parsed.data;
      controller.abort();
    }
  };

  return { signal: controller.signal, outcome: () => received };
}
