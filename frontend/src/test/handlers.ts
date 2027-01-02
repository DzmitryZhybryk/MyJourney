/**
 * Reusable MSW handlers: the frontend's "API fakes".
 *
 * Default happy-path responses for all `/v1/auth/*` routes. A specific test overrides the case it
 * needs via `server.use(...)` (errors, conflicts) without touching the rest. The server starts and
 * stops in `src/test/setup.ts`.
 *
 * The WebSocket of the realtime layer goes to `centrifugo`: any component with a session in the tree opens
 * it, and an unhandled frame fails the test.
 *
 * Unit tests do not use these: they install their own `fetch` mock via `vi.stubGlobal` and bypass
 * MSW (see `api/client.test.ts`). MSW works only at the component layer, where `fetch` is not replaced.
 */

import { http, HttpResponse, ws } from "msw";
import { setupServer } from "msw/node";

import type { AccessTokenClaims } from "../auth/jwt";
import type {
  AccountItem,
  AdminGetAccountsResponse,
  AdminGetAuthConfigResponse,
  AdminGetMediaConfigResponse,
  AdminGetUsersConfigResponse,
  CitySearchItem,
  GetCurrentAccountResponse,
  GetCurrentUserResponse,
  GetMovementsMapResponse,
  GetUploadRulesResponse,
  JourneyFeedEntry,
  UpdateCurrentUserRequest,
} from "../api/sdk";

const MEGABYTE = 1024 * 1024;

/** Media config version 1, as the deploy seed writes it (no author). */
export const TEST_MEDIA_CONFIG: AdminGetMediaConfigResponse = {
  version: 1,
  createdAt: "2026-11-19T11:00:00Z",
  createdBy: null,
  snapshot: {
    avatar: { maxSizeBytes: 30 * MEGABYTE, formats: ["image/jpeg", "image/png"], minSide: 512 },
    journeyPhoto: { maxSizeBytes: 30 * MEGABYTE, formats: ["image/jpeg"], minSide: 1280 },
    journeyVideo: { maxSizeBytes: 200 * MEGABYTE, formats: ["video/mp4"] },
  },
};

/** Auth config version 1 with the deploy defaults (no author). */
export const TEST_AUTH_CONFIG: AdminGetAuthConfigResponse = {
  version: 1,
  createdAt: "2026-12-05T09:00:00Z",
  createdBy: null,
  snapshot: {
    emailVerification: { ttlMinutes: 15, maxAttempts: 5, resendCooldownSeconds: 60, retentionDays: 7 },
    refreshToken: { ttlDays: 30, retentionDays: 7, reuseWindowSeconds: 30 },
    outboxEvent: { retentionDays: 7 },
  },
};

/** Users config version 1 with the deploy defaults (no author). */
export const TEST_USERS_CONFIG: AdminGetUsersConfigResponse = {
  version: 1,
  createdAt: "2027-01-01T09:00:00Z",
  createdBy: null,
  snapshot: { outboxEvent: { retentionDays: 7 } },
};

/** The admin account the accounts-by-ids handler knows; any other id is omitted, like the backend. */
export const TEST_ADMIN_ACCOUNT: AccountItem = {
  id: "22222222-2222-4222-8222-222222222222",
  email: "admin@example.com",
  isDeleted: false,
};

/**
 * One page of the admin account list: a full row, and a deleted row whose profile has not reached the
 * read model yet (profile fields null).
 */
export const TEST_ACCOUNTS_PAGE: AdminGetAccountsResponse = {
  items: [
    {
      userId: "33333333-3333-4333-8333-333333333333",
      email: "neo@example.com",
      username: "neo",
      role: "admin",
      plan: "premium",
      emailVerifiedAt: "2026-11-02T10:00:00Z",
      registeredAt: "2026-11-01T10:00:00Z",
      deletedAt: null,
      authVersion: 4,
      displayName: "Neo",
      marketingEmailsConsent: true,
      termsAcceptedAt: "2026-11-01T10:00:00Z",
    },
    {
      userId: "44444444-4444-4444-8444-444444444444",
      email: "smith@example.com",
      username: "smith",
      role: "user",
      plan: "free",
      emailVerifiedAt: null,
      registeredAt: "2026-10-20T10:00:00Z",
      deletedAt: "2026-11-21T10:00:00Z",
      authVersion: 2,
      displayName: null,
      marketingEmailsConsent: null,
      termsAcceptedAt: null,
    },
  ],
  total: 2,
};

/** Public upload rules matching `TEST_MEDIA_CONFIG`, with the side axis from backend code. */
export const TEST_UPLOAD_RULES: GetUploadRulesResponse = {
  avatar: { ...TEST_MEDIA_CONFIG.snapshot.avatar, minSideAxis: "short" },
  journeyPhoto: { ...TEST_MEDIA_CONFIG.snapshot.journeyPhoto, minSideAxis: "long" },
  journeyVideo: TEST_MEDIA_CONFIG.snapshot.journeyVideo,
};

/**
 * Minimal gazetteer for autocomplete component tests (`/v1/geo/cities/search/`). Names are already
 * "resolved" (the backend returns them per language); the handler filters by prefix like the real
 * search. A test overrides the results via `server.use(...)` for an empty/error case.
 */
export const GEO_CITIES: readonly CitySearchItem[] = [
  // cityId must be a UUID: the SDK validates the response with the generated schema (`z.uuid()`)
  // and a "speaking" identifier from the fixture fails it.
  {
    cityId: "11111111-1111-4111-8111-111111111111",
    name: "Moscow",
    countryCode: "RU",
    latitude: 55.75,
    longitude: 37.62,
    population: 10_000_000,
  },
  {
    cityId: "22222222-2222-4222-8222-222222222222",
    name: "London",
    countryCode: "GB",
    latitude: 51.5,
    longitude: -0.12,
    population: 9_000_000,
  },
  {
    cityId: "33333333-3333-4333-8333-333333333333",
    name: "Paris",
    countryCode: "FR",
    latitude: 48.85,
    longitude: 2.35,
    population: 2_000_000,
  },
];

/** base64url encoding of a JWT payload segment (`+/` -> `-_`, no padding). */
export function base64Url(value: string): string {
  return btoa(value)
    .replace(/\+/gu, "-")
    .replace(/\//gu, "_")
    .replace(/=+$/u, "");
}

/**
 * A `header.<payload>.signature` token with an arbitrary payload. The signature is not checked: the
 * frontend decodes the payload without verification, see `jwt.ts`.
 */
export function makeToken(payload: Readonly<Record<string, unknown>>): string {
  return `header.${base64Url(JSON.stringify(payload))}.signature`;
}

/**
 * Decoded access token claims. `email_verified: true` by default so a successful login does not open
 * the verify dialog in tests that do not check it.
 */
export function makeClaims(overrides: Partial<AccessTokenClaims> = {}): AccessTokenClaims {
  return {
    sub: "user-test",
    email_verified: true,
    role: "user",
    exp: 4_102_444_800, // 2100-01-01, safely in the future
    ...overrides,
  };
}

/** An access token with the given claims over the defaults of `makeClaims`. */
export function makeAccessToken(claims: Partial<AccessTokenClaims> = {}): string {
  return makeToken(makeClaims(claims));
}

/** Default token for successful login/register responses. */
export const TEST_ACCESS_TOKEN = makeAccessToken();

/**
 * Current user profile (`/v1/users/me/`). A test with another name or an error overrides the
 * response via `server.use(...)`.
 */
export const TEST_CURRENT_USER: GetCurrentUserResponse = {
  displayName: "traveler",
  marketingEmailsConsent: false,
};

/**
 * Current account (`/v1/auth/me/`). Agrees with the default claims of `makeAccessToken`: under the real
 * `AuthProvider` a difference sends the tab to `/refresh/`.
 */
export const TEST_CURRENT_ACCOUNT: GetCurrentAccountResponse = {
  email: "traveler@example.com",
  username: "traveler_42",
  emailVerified: true,
  role: "user",
};

const successTokenBody = { accessToken: TEST_ACCESS_TOKEN, tokenType: "bearer" };

const [MOSCOW_POINT, LONDON_POINT, PARIS_POINT] = GEO_CITIES.map(({ cityId, latitude, longitude }) => ({
  cityId,
  latitude,
  longitude,
}));

/**
 * Movements map without a transport filter: Moscow -> London in 2019 and 2021, back in 2020 (one
 * arc, arrows at both ends) and London -> Paris in 2022: journeys from 2019 to 2022.
 */
export const MOVEMENTS_RESPONSE: GetMovementsMapResponse = {
  firstYear: 2019,
  lastYear: 2022,
  connections: [
    { origin: MOSCOW_POINT, destination: LONDON_POINT, years: [2019, 2021] },
    { origin: LONDON_POINT, destination: MOSCOW_POINT, years: [2020] },
    { origin: LONDON_POINT, destination: PARIS_POINT, years: [2022] },
  ],
};

const [MOSCOW_CITY, LONDON_CITY, PARIS_CITY] = GEO_CITIES.map(({ cityId, countryCode, latitude, longitude }) => ({
  cityId,
  countryCode,
  latitude,
  longitude,
}));

/**
 * Journey feed in one page: in 2021 Moscow -> London and London -> Paris, in 2019 Paris -> Moscow.
 * Years for the chips are `FEED_YEARS`.
 */
export const FEED_JOURNEYS: readonly JourneyFeedEntry[] = [
  {
    journeyId: "aaaaaaaa-0000-4000-8000-000000000001",
    origin: MOSCOW_CITY,
    destination: LONDON_CITY,
    transportType: "air",
    traveledYear: 2021,
    distanceKm: 2500,
  },
  {
    journeyId: "aaaaaaaa-0000-4000-8000-000000000002",
    origin: LONDON_CITY,
    destination: PARIS_CITY,
    transportType: "land",
    traveledYear: 2021,
    distanceKm: 344,
  },
  {
    journeyId: "aaaaaaaa-0000-4000-8000-000000000003",
    origin: PARIS_CITY,
    destination: MOSCOW_CITY,
    transportType: "air",
    traveledYear: 2019,
    distanceKm: 2480,
  },
];

export const FEED_YEARS: readonly number[] = [2019, 2021];

/** What the distance preview handler answers for any pair. */
export const ESTIMATED_DISTANCE_KM = 1234;

/** Centrifugo of component tests: accepts the connection and every subscription, publishes nothing. */
export const centrifugo = ws.link(`ws://${location.host}/connection/websocket`);

/**
 * A reply to one command of the Centrifugo JSON protocol: the same `id`, an empty result under the command's
 * own key. A connect reply without `ping` keeps the SDK from waiting for server pings.
 */
function replyToCentrifugoCommand(command: Readonly<Record<string, unknown>>): Record<string, unknown> {
  const { id, ...body } = command;
  const method = Object.keys(body)[0];
  return { id, [method]: method === "connect" ? { client: "test-client" } : {} };
}

export const handlers = [
  http.post("/v1/auth/register/", () => HttpResponse.json(successTokenBody, { status: 201 })),
  http.post("/v1/auth/login/", () => HttpResponse.json(successTokenBody, { status: 200 })),
  http.post("/v1/auth/logout/", () => new HttpResponse(null, { status: 204 })),
  // Default: no session, so the bootstrap refresh in `AuthProvider` deterministically ends "not
  // logged in". A logged-in user test overrides it with 200.
  http.post("/v1/auth/refresh/", () =>
    HttpResponse.json(
      { code: "auth.invalid_refresh_token", message: "no session" },
      { status: 401 },
    ),
  ),
  // The body must stay: the generated client returns `{}` for an empty 2xx without running
  // `responseValidator`, so an empty mock would let the countdown read `undefined` with no error.
  http.post("/v1/auth/email/send-verification/", () =>
    HttpResponse.json({ resendAfterSeconds: 60 }, { status: 202 }),
  ),
  http.post("/v1/auth/email/verify/", () => new HttpResponse(null, { status: 204 })),
  // Geo autocomplete: prefix filtering of the fixture by searchText (mirrors the real search).
  http.get("/v1/geo/cities/search/", ({ request }) => {
    const query = (new URL(request.url).searchParams.get("searchText") ?? "").trim().toLowerCase();
    const items = GEO_CITIES.filter((city) => city.name.toLowerCase().startsWith(query));
    return HttpResponse.json({ items });
  }),
  // City names by id: knows only fixture cities and omits unknown ids, like the backend.
  http.post("/v1/geo/cities/resolve/", async ({ request }) => {
    const { cityIds } = (await request.json()) as { cityIds: string[] };
    const items = GEO_CITIES.filter((city) => cityIds.includes(city.cityId)).map((city) => ({
      cityId: city.cityId,
      name: city.name,
    }));
    return HttpResponse.json({ items });
  }),
  // Journey creation: 201 with no body (as the backend returns it).
  http.post("/v1/journeys/", () => new HttpResponse(null, { status: 201 })),
  // Journey map: the aggregate of visited countries (feeds WorldMap). A test overrides it with an
  // empty/error response via server.use(...).
  http.get("/v1/journeys/map/", () =>
    HttpResponse.json({
      countries: [
        {
          countryCode: "RU",
          cities: [{ cityId: GEO_CITIES[0].cityId, latitude: 55.75, longitude: 37.62, years: [2020, 2022] }],
        },
        {
          countryCode: "GB",
          cities: [{ cityId: GEO_CITIES[1].cityId, latitude: 51.5, longitude: -0.12, years: [2021] }],
        },
      ],
    }),
  ),
  // Cities for the globe: the same cities as the map, without countries and years.
  http.get("/v1/journeys/globe/", () =>
    HttpResponse.json({
      cities: [
        { cityId: GEO_CITIES[0].cityId, latitude: 55.75, longitude: 37.62 },
        { cityId: GEO_CITIES[1].cityId, latitude: 51.5, longitude: -0.12 },
      ],
    }),
  ),
  // Movements map without filters. A test overrides it with an empty/error/filtered response via
  // server.use(...).
  http.get("/v1/journeys/movements/", () => HttpResponse.json(MOVEMENTS_RESPONSE)),
  // The feed in one page and years for the chips. A test overrides pages, filters and errors via
  // server.use(...).
  http.get("/v1/journeys/", () => HttpResponse.json({ items: FEED_JOURNEYS, nextCursor: null })),
  http.get("/v1/journeys/years/", () => HttpResponse.json({ years: FEED_YEARS })),
  // Edit and delete: 204 with no body; move returns the neighbour's year (a test sets its own via server.use).
  http.get("/v1/journeys/distance/", () => HttpResponse.json({ distanceKm: ESTIMATED_DISTANCE_KM })),
  http.put("/v1/journeys/:journeyId/", () => new HttpResponse(null, { status: 204 })),
  http.delete("/v1/journeys/:journeyId/", () => new HttpResponse(null, { status: 204 })),
  http.post("/v1/journeys/:journeyId/move/", () => HttpResponse.json({ traveledYear: 2021 })),
  // Current user profile: feeds CurrentUserProvider on any logged-in render.
  http.get("/v1/users/me/", () => HttpResponse.json(TEST_CURRENT_USER)),
  // Profile edit, like the backend: fields absent from the body keep their value.
  http.patch("/v1/users/me/", async ({ request }) => {
    const body = (await request.json()) as UpdateCurrentUserRequest;
    return HttpResponse.json({ ...TEST_CURRENT_USER, ...body });
  }),
  http.get("/v1/auth/me/", () => HttpResponse.json(TEST_CURRENT_ACCOUNT)),
  // Media config: the admin reads version 1 written by deploy; a save is 204 (a test overrides for 409).
  http.get("/v1/admin/media/config/", () => HttpResponse.json(TEST_MEDIA_CONFIG)),
  http.put("/v1/admin/media/config/", () => new HttpResponse(null, { status: 204 })),
  http.get("/v1/media/config/", () => HttpResponse.json(TEST_UPLOAD_RULES)),
  http.get("/v1/admin/auth/config/", () => HttpResponse.json(TEST_AUTH_CONFIG)),
  http.put("/v1/admin/auth/config/", () => new HttpResponse(null, { status: 204 })),
  http.get("/v1/admin/users/config/", () => HttpResponse.json(TEST_USERS_CONFIG)),
  http.put("/v1/admin/users/config/", () => new HttpResponse(null, { status: 204 })),
  http.get("/v1/admin/auth/accounts/", ({ request }) => {
    const ids = new URL(request.url).searchParams.getAll("ids");
    return HttpResponse.json({ accounts: ids.includes(TEST_ADMIN_ACCOUNT.id) ? [TEST_ADMIN_ACCOUNT] : [] });
  }),
  http.get("/v1/admin/auth/account-options/", () =>
    HttpResponse.json({
      roles: ["user", "admin"],
      plans: ["free", "premium"],
      roleTransitions: { user: ["admin"], admin: ["user"] },
    }),
  ),
  // A role change succeeds and bumps the version, like the backend; a test overrides for 409 and other errors.
  http.patch("/v1/admin/auth/accounts/:accountId/role/", async ({ request }) => {
    const body = (await request.json()) as { role: string; expectedVersion: number };
    return HttpResponse.json({ role: body.role, version: body.expectedVersion + 1 });
  }),
  // The account list ignores the query: a test that checks what the page asks for captures the request.
  http.get("/v1/admin/backoffice/accounts/", () => HttpResponse.json(TEST_ACCOUNTS_PAGE)),
  centrifugo.addEventListener("connection", ({ client }) => {
    // The SDK batches commands into one frame, one JSON object per line.
    client.addEventListener("message", (event) => {
      for (const line of String(event.data).split("\n")) {
        if (line !== "") {
          const command = JSON.parse(line) as Readonly<Record<string, unknown>>;
          client.send(JSON.stringify(replyToCentrifugoCommand(command)));
        }
      }
    });
  }),
];

export const server = setupServer(...handlers);
