import { useRef } from "react";

import { ensureRefreshed } from "../api/client";
import { zTokenStaleSignal } from "../api/generated/zod.gen";
import { useSignal } from "../realtime/useSignal";
import { getAccessToken, getAccessTokenAgeMs } from "./tokenStore";

/** Long enough for a page load to subscribe with the token it has just received, without a second refresh. */
const MAX_TOKEN_AGE_ON_SUBSCRIBE_MS = 5000;

/**
 * Refreshes the access token when the account changes elsewhere (email verification, a role
 * change), so the claims-driven UI follows without a reload. A signal sent while the tab was not subscribed is
 * lost, so a subscription refreshes to catch up if the token is the one held at the drop or is not recent.
 */
export function useTokenStaleRefresh(): void {
  const tokenAtInterruptionRef = useRef<string | null>(null);

  useSignal(zTokenStaleSignal, {
    onSignal: () => {
      void ensureRefreshed();
    },
    onInterrupted: () => {
      tokenAtInterruptionRef.current = getAccessToken();
    },
    onSubscribed: ({ isResubscribe }) => {
      const isTokenFromBeforeDrop = isResubscribe && getAccessToken() === tokenAtInterruptionRef.current;
      if (isTokenFromBeforeDrop || getAccessTokenAgeMs() > MAX_TOKEN_AGE_ON_SUBSCRIBE_MS) {
        void ensureRefreshed();
      }
    },
  });
}
