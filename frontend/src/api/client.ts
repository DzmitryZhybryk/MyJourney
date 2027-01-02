import { emit } from "../auth/events";
import { getAccessToken, setAccessToken } from "../auth/tokenStore";
import { refreshAcrossTabs, runUnderRefreshLock, type RefreshOutcome } from "./crossTabRefresh";
import { ApiError, type ApiErrorBody } from "./errors";
import { zErrorResponse, zRefreshResponse } from "./generated/zod.gen";

const INVALID_CREDENTIALS_CODE = "auth.invalid_credentials";
const PERMISSION_REQUIRED_CODE = "permission_required";
const REFRESH_PATH = "/v1/auth/refresh/";
const REFRESH_FAILED: RefreshOutcome = { type: "failed" };
const REFRESH_UNAVAILABLE: RefreshOutcome = { type: "unavailable" };
// Bounds a request holding the cross-tab refresh lock (refresh, logout). Contract with the backend: its reuse
// window covers two of these (an aborted request whose rotation committed, then the retry), and its wait for a
// database connection stays below one, so a starved request fails with a retryable 5xx instead of an abort.
const SESSION_REQUEST_TIMEOUT_MS = 15_000;

type RefreshAttempt = RefreshOutcome | { readonly type: "retryable" };

const REFRESH_RETRYABLE: RefreshAttempt = { type: "retryable" };

let pendingRefresh: Promise<RefreshOutcome> | null = null;

/**
 * A 403 for a missing permission is retried once too: the access token lives for minutes, so a
 * permission granted (or revoked) meanwhile reaches the client only with a fresh token.
 */
function shouldRetryAfterRefresh(status: number, code: string, pathname: string): boolean {
  if (pathname === REFRESH_PATH) {
    return false;
  }

  if (status === 403) {
    return code === PERMISSION_REQUIRED_CODE;
  }

  return status === 401 && code !== INVALID_CREDENTIALS_CODE;
}

/**
 * Transport of the generated SDK: the only path for every call to our API.
 *
 * The SDK parses and validates successful responses; this handles the session and failures:
 * Bearer from `tokenStore`, refresh cookie, single-flight refresh on 401 with a retry, and the
 * `auth-required` event. Throws `ApiError` on non-2xx.
 */
export async function appFetch(input: URL | RequestInfo, init?: RequestInit): Promise<Response> {
  const request = new Request(input, init);

  // A request body is a one-shot stream, so clone for the retry before the first send.
  const retryable = request.clone();
  const { pathname } = new URL(request.url);

  const response = await sendWithSession(request);
  if (response.ok) {
    return response;
  }

  const errorBody = await parseErrorBody(response);

  if (shouldRetryAfterRefresh(response.status, errorBody.code, pathname)) {
    const refreshed = await ensureRefreshed();
    if (refreshed) {
      const retryResponse = await sendWithSession(retryable);
      if (retryResponse.ok) {
        return retryResponse;
      }

      throw new ApiError(retryResponse.status, await parseErrorBody(retryResponse));
    }

    // A 403 came with a valid access token: a failed refresh (a network blip included) is no reason
    // to end the session. A dead session will surface as the next 401.
    if (response.status !== 403) {
      emit("auth-required", undefined);
    }
  }

  throw new ApiError(response.status, errorBody);
}

function sendWithSession(request: Request): Promise<Response> {
  const headers = withAuthorization(new Headers(request.headers));

  return fetch(new Request(request, { credentials: "include", headers }));
}

/**
 * Calls `/refresh/` directly: the SDK has no `refresh()` (excluded in `openapi-ts.config.ts`), so it
 * offers no way to the endpoint around the cross-tab queue of `refreshAccessToken`.
 *
 * The path is a string, not a `Request`: outside a browser (jsdom + undici) a relative URL in
 * the `Request` constructor fails with "Failed to parse URL".
 */
function sendRefreshRequest(): Promise<Response> {
  return fetch(REFRESH_PATH, {
    method: "POST",
    credentials: "include",
    headers: withAuthorization(new Headers()),
    signal: AbortSignal.timeout(SESSION_REQUEST_TIMEOUT_MS),
  });
}

async function requestAccessToken(): Promise<RefreshOutcome> {
  const attempt = await attemptRefresh();
  if (attempt.type !== "retryable") {
    return attempt;
  }

  const retry = await attemptRefresh();
  return retry.type === "retryable" ? REFRESH_UNAVAILABLE : retry;
}

/**
 * A thrown request (network, timeout) or a 5xx may come after the backend committed the rotation: the
 * cookie it set is lost, and only an immediate retry, forgiven by the reuse window, keeps the session.
 * A readable body of the wrong shape is a broken contract, not a blip: a retry would rotate again for the same body.
 */
async function attemptRefresh(): Promise<RefreshAttempt> {
  try {
    const response = await sendRefreshRequest();
    if (response.status >= 500) {
      return REFRESH_RETRYABLE;
    }

    if (!response.ok) {
      return REFRESH_FAILED;
    }

    const parsed = zRefreshResponse.safeParse(await response.json());
    return parsed.success ? { type: "refreshed", accessToken: parsed.data.accessToken } : REFRESH_FAILED;
  } catch {
    return REFRESH_RETRYABLE;
  }
}

function withAuthorization(headers: Headers): Headers {
  const token = getAccessToken();
  if (token !== null && !headers.has("Authorization")) {
    headers.set("Authorization", `Bearer ${token}`);
  }

  return headers;
}

async function parseErrorBody(response: Response): Promise<ApiErrorBody> {
  const parsed = zErrorResponse.safeParse(await response.json().catch(() => null));
  return parsed.success ? parsed.data : { code: "unknown_error", message: "Unexpected server response" };
}

/**
 * The only way to `/refresh/`: single-flight inside the tab, queued across tabs by
 * `refreshAcrossTabs`. Concurrent callers share one pending promise: 401 retries from `appFetch`,
 * the `AuthContext` bootstrap (including the double effect run under StrictMode), the email
 * verification dialog, the realtime connection's token getter. Critical because the backend rotates refresh
 * tokens with reuse detection: a `/refresh/` with a cookie another call has just rotated ends this browser's
 * session unless the backend's reuse window forgives it, and an operator may turn that window off.
 *
 * On `refreshed` the token is already in `tokenStore`. `unavailable` means the backend was not reached, so the
 * session may still be alive: a caller that can wait retries instead of ending it.
 */
export function refreshAccessToken(): Promise<RefreshOutcome> {
  if (pendingRefresh !== null) {
    return pendingRefresh;
  }

  pendingRefresh = (async () => {
    try {
      const outcome = await refreshAcrossTabs(requestAccessToken);
      if (outcome.type === "refreshed") {
        setAccessToken(outcome.accessToken);
      }

      return outcome;
    } catch {
      return REFRESH_UNAVAILABLE;
    } finally {
      pendingRefresh = null;
    }
  })();

  return pendingRefresh;
}

/** `refreshAccessToken` for callers that only need to know whether a session exists now. */
export async function ensureRefreshed(): Promise<boolean> {
  const outcome = await refreshAccessToken();
  return outcome.type === "refreshed";
}

/**
 * Sends a request that revokes the refresh cookie itself (logout) once no refresh is in flight in any
 * tab: it presents the cookie the last refresh left behind, and that refresh's token is stored before
 * the request settles, so it cannot bring back a session the request has ended.
 */
export async function runBetweenRefreshes<T>(request: (signal: AbortSignal) => Promise<T>): Promise<T> {
  // Awaited before the lock is asked for, never under it: a refresh this tab starts later queues behind
  // the request, and awaiting that one under the lock would deadlock.
  if (pendingRefresh !== null) {
    await pendingRefresh;
  }

  return runUnderRefreshLock(() => request(AbortSignal.timeout(SESSION_REQUEST_TIMEOUT_MS)));
}
