import type { Centrifuge, Subscription } from "centrifuge";

import { refreshAccessToken } from "../api/client";
import { emit } from "../auth/events";
import { decodeAccessTokenClaims } from "../auth/jwt";
import { getAccessToken, subscribeAccessToken } from "../auth/tokenStore";

const CONNECTION_PATH = "/connection/websocket";

export interface ChannelHandlers {
  readonly onPublication: (data: unknown) => void;
  readonly onSubscribed?: (context: { readonly isResubscribe: boolean }) => void;
  readonly onInterrupted?: () => void;
}

export interface SubscribeOptions {
  readonly getToken?: () => Promise<string>;
}

interface ChannelState {
  readonly listeners: Set<ChannelHandlers>;
  readonly getToken: (() => Promise<string>) | undefined;
  subscription: Subscription | null;
  hasSubscribed: boolean;
}

interface LoadedClient {
  readonly sdk: typeof import("centrifuge");
  readonly client: Centrifuge;
}

type Unsubscribe = () => void;

const NOOP: Unsubscribe = () => {};

const channels = new Map<string, ChannelState>();
const personalListeners = new Map<ChannelHandlers, Unsubscribe>();
let loaded: LoadedClient | null = null;
let loading: Promise<void> | null = null;
let isWatchingSession = false;
let currentSub: string | null = null;
let givenToken: string | null = null;
let isParked = false;

/**
 * Subscribes to a channel over the tab's one connection; one SDK subscription serves every listener.
 * The first registration fixes the channel's `getToken`. The SDK loads only once a session exists.
 */
export function subscribeToChannel(
  channel: string,
  handlers: ChannelHandlers,
  options: SubscribeOptions = {},
): Unsubscribe {
  watchSession();

  let state = channels.get(channel);
  if (state === undefined) {
    state = { listeners: new Set(), getToken: options.getToken, subscription: null, hasSubscribed: false };
    channels.set(channel, state);
    if (loaded !== null) {
      attach(loaded, channel, state);
    }
  }

  const channelState = state;
  channelState.listeners.add(handlers);

  return () => {
    channelState.listeners.delete(handlers);
    if (channelState.listeners.size === 0 && channels.get(channel) === channelState) {
      detach(channelState);
      channels.delete(channel);
    }
  };
}

/**
 * Subscribes to the signals channel of whoever the stored access token belongs to; the listener follows a
 * change of account without resubscribing itself.
 */
export function subscribeToPersonalSignals(handlers: ChannelHandlers): Unsubscribe {
  watchSession();
  personalListeners.set(handlers, subscribeToCurrentPersonalChannel(handlers));

  return () => {
    personalListeners.get(handlers)?.();
    personalListeners.delete(handlers);
  };
}

function subscribeToCurrentPersonalChannel(handlers: ChannelHandlers): Unsubscribe {
  return currentSub === null ? NOOP : subscribeToChannel(`signals:#${currentSub}`, handlers);
}

function watchSession(): void {
  if (isWatchingSession) {
    return;
  }

  isWatchingSession = true;
  subscribeAccessToken(handleTokenChange);
  document.addEventListener("visibilitychange", handleVisibilityChange);
  handleTokenChange(getAccessToken());
}

function handleTokenChange(token: string | null): void {
  if (loaded === null) {
    if (token !== null) {
      loadClient();
    }

    return;
  }

  const sub = token === null ? null : (decodeAccessTokenClaims(token)?.sub ?? null);
  if (sub === currentSub) {
    return;
  }

  const { client } = loaded;
  // Channels change while disconnected, so the next connection subscribes only the new account's ones.
  client.disconnect();
  client.setToken("");
  givenToken = null;
  isParked = false;
  currentSub = sub;
  personalListeners.forEach((unsubscribe, handlers) => {
    unsubscribe();
    personalListeners.set(handlers, subscribeToCurrentPersonalChannel(handlers));
  });

  if (sub !== null) {
    client.connect();
  }
}

function handleVisibilityChange(): void {
  if (document.visibilityState === "visible" && isParked && loaded !== null && currentSub !== null) {
    isParked = false;
    loaded.client.connect();
  }
}

function loadClient(): void {
  if (loading !== null) {
    return;
  }

  loading = import("centrifuge")
    .then((sdk) => {
      const client = new sdk.Centrifuge(connectionUrl(), { getToken: () => getConnectionToken(sdk) });
      const loadedClient = { sdk, client };
      loaded = loadedClient;
      channels.forEach((state, channel) => attach(loadedClient, channel, state));
      handleTokenChange(getAccessToken());
    })
    // Live updates are an extra: without the chunk the app works, and the next login tries again.
    .catch(() => {
      loading = null;
    });
}

function connectionUrl(): string {
  const scheme = location.protocol === "https:" ? "wss" : "ws";
  return `${scheme}://${location.host}${CONNECTION_PATH}`;
}

/**
 * The SDK asks only when it holds no token or the server rejected the one it holds, so the token handed out
 * last time is never handed out again. A hidden tab does not refresh for the connection: it parks instead.
 */
async function getConnectionToken(sdk: typeof import("centrifuge")): Promise<string> {
  const stored = getAccessToken();
  if (stored !== null && stored !== givenToken && !isExpired(stored)) {
    givenToken = stored;
    return stored;
  }

  if (document.visibilityState === "hidden") {
    isParked = true;
    // A disconnect during getToken makes the SDK drop this attempt and ignore the rejection below.
    loaded?.client.disconnect();
    throw new Error("Connection parked while the tab is hidden");
  }

  const outcome = await refreshAccessToken();
  if (outcome.type === "refreshed") {
    givenToken = outcome.accessToken;
    return outcome.accessToken;
  }

  if (outcome.type === "unavailable") {
    throw new Error("Session refresh unavailable");
  }

  emit("auth-required", undefined);
  throw new sdk.UnauthorizedError("Session ended");
}

function isExpired(token: string): boolean {
  const claims = decodeAccessTokenClaims(token);
  return claims === null || claims.exp * 1000 <= Date.now();
}

function attach({ sdk, client }: LoadedClient, channel: string, state: ChannelState): void {
  const subscription = client.newSubscription(channel, state.getToken ? { getToken: state.getToken } : {});
  subscription.on("publication", (context) => {
    state.listeners.forEach((listener) => listener.onPublication(context.data));
  });
  subscription.on("subscribed", () => {
    const isResubscribe = state.hasSubscribed;
    state.hasSubscribed = true;
    state.listeners.forEach((listener) => listener.onSubscribed?.({ isResubscribe }));
  });
  subscription.on("subscribing", (context) => {
    if (context.code === sdk.subscribingCodes.transportClosed) {
      state.listeners.forEach((listener) => listener.onInterrupted?.());
    }
  });
  subscription.subscribe();
  state.subscription = subscription;
}

function detach(state: ChannelState): void {
  if (state.subscription === null || loaded === null) {
    return;
  }

  state.subscription.unsubscribe();
  loaded.client.removeSubscription(state.subscription);
  state.subscription = null;
}
