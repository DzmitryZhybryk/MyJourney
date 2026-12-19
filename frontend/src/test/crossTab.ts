import { locks } from "node:worker_threads";

import { deferred } from "./deferred";

// Pinned here, not imported: tabs of different builds meet on these names, so renaming one in
// `src/api/crossTabRefresh.ts` must fail a test.
const REFRESH_LOCK_NAME = "myjourney.auth.refresh";
const REFRESH_CHANNEL_NAME = "myjourney.auth.refresh";

const heldLockReleases = new Set<() => void>();
const openObservers = new Set<BroadcastChannel>();

/** jsdom has no Web Locks: lends `navigator` Node's real lock manager until `uninstallWebLocks`. */
export function installWebLocks(): void {
  Object.defineProperty(navigator, "locks", { configurable: true, value: locks });
}

/** Removes `navigator.locks` and frees what "another tab" still holds, so no test inherits a held lock. */
export function uninstallWebLocks(): void {
  Reflect.deleteProperty(navigator, "locks");
  heldLockReleases.forEach((release) => release());
  heldLockReleases.clear();
  openObservers.forEach((channel) => channel.close());
  openObservers.clear();
}

/** Takes the refresh lock as another tab would; resolves once it is held, with its release. */
export async function holdRefreshLockAsAnotherTab(): Promise<() => void> {
  const held = deferred<void>();
  const released = deferred<void>();
  void locks.request(REFRESH_LOCK_NAME, async () => {
    held.resolve();
    await released.promise;
  });
  await held.promise;

  const release = (): void => {
    heldLockReleases.delete(release);
    released.resolve();
  };
  heldLockReleases.add(release);

  return release;
}

/** How many requests for the refresh lock wait in the queue of every tab. */
export async function queuedForRefreshLock(): Promise<number> {
  const { pending = [] } = await locks.query();
  return pending.filter((lock) => lock.name === REFRESH_LOCK_NAME).length;
}

/** Posts on the refresh channel as another tab would; one sender keeps the messages in order. */
export function broadcastAsAnotherTab(...messages: readonly unknown[]): void {
  const channel = new BroadcastChannel(REFRESH_CHANNEL_NAME);
  messages.forEach((message) => channel.postMessage(message));
  channel.close();
}

/** Resolves with the next message another tab receives on the refresh channel. */
export function nextBroadcast(): Promise<unknown> {
  const channel = new BroadcastChannel(REFRESH_CHANNEL_NAME);
  openObservers.add(channel);

  return new Promise((resolve) => {
    channel.onmessage = (event: MessageEvent<unknown>) => {
      openObservers.delete(channel);
      channel.close();
      resolve(event.data);
    };
  });
}
