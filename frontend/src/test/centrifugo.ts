/**
 * A controllable Centrifugo for tests of the realtime layer: records what the tab asked for and can publish,
 * drop the connection or reject a token. The default one in `handlers.ts` only accepts.
 */

import { WebSocketHandler, type WebSocketHandlerConnection } from "msw";

import { centrifugo, handlers, server } from "./handlers";

type Client = WebSocketHandlerConnection["client"];
type Command = Readonly<Record<string, unknown>> & { readonly id?: number };

/** Centrifugo's "token expired": the SDK asks for another token and reconnects. */
const TOKEN_EXPIRED_ERROR = { code: 109, message: "token expired" };

export interface CentrifugoServer {
  /** Tokens of every connect command, rejected ones included. */
  readonly connectTokens: readonly string[];
  /** Subscribe commands in order. */
  readonly subscriptions: readonly { readonly channel: string; readonly token: string | undefined }[];
  readonly unsubscribedChannels: readonly string[];
  readonly openConnections: () => number;
  readonly publish: (channel: string, data: unknown) => void;
  readonly dropConnections: () => void;
}

export interface CentrifugoOptions {
  /** Get "token expired" on connect. Read on every connect, so a test may add a token that expired meanwhile. */
  readonly rejectedTokens?: readonly string[];
  /** Tells the SDK the token expires this soon after connecting, so it asks for another one. */
  readonly tokenTtlSeconds?: number;
}

/** Replaces the default Centrifugo until the end of the test. */
export function installCentrifugo({
  rejectedTokens = [],
  tokenTtlSeconds,
}: CentrifugoOptions = {}): CentrifugoServer {
  const expiry = tokenTtlSeconds === undefined ? {} : { expires: true, ttl: tokenTtlSeconds };
  const connectTokens: string[] = [];
  const subscriptions: { channel: string; token: string | undefined }[] = [];
  const unsubscribedChannels: string[] = [];
  const clients = new Set<Client>();

  function reply({ id, ...body }: Command): Record<string, unknown> {
    if ("connect" in body) {
      const { token } = body.connect as { token: string };
      connectTokens.push(token);
      return rejectedTokens.includes(token)
        ? { id, error: TOKEN_EXPIRED_ERROR }
        : { id, connect: { client: "test-client", ...expiry } };
    }

    if ("subscribe" in body) {
      const { channel, token } = body.subscribe as { channel: string; token?: string };
      subscriptions.push({ channel, token });
      return { id, subscribe: {} };
    }

    if ("unsubscribe" in body) {
      unsubscribedChannels.push((body.unsubscribe as { channel: string }).channel);
      return { id, unsubscribe: {} };
    }

    throw new Error(`Unexpected Centrifugo command: ${JSON.stringify(body)}`);
  }

  const connection = centrifugo.addEventListener("connection", ({ client }) => {
    clients.add(client);
    client.addEventListener("close", () => clients.delete(client));
    client.addEventListener("message", (event) => {
      for (const line of String(event.data).split("\n")) {
        if (line !== "") {
          client.send(JSON.stringify(reply(JSON.parse(line) as Command)));
        }
      }
    });
  });

  // `server.use` would leave the default WebSocket handler answering as well: MSW runs every matching one.
  server.resetHandlers(connection, ...handlers.filter((handler) => !(handler instanceof WebSocketHandler)));

  return {
    connectTokens,
    subscriptions,
    unsubscribedChannels,
    openConnections: () => clients.size,
    publish: (channel, data) => {
      clients.forEach((client) => client.send(JSON.stringify({ push: { channel, pub: { data } } })));
    },
    dropConnections: () => {
      clients.forEach((client) => client.close(1001, "going away"));
      clients.clear();
    },
  };
}
