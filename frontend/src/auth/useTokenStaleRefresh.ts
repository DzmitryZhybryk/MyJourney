import { useRef } from "react";

import { ensureRefreshed } from "../api/client";
import { zTokenStaleSignal } from "../api/generated/zod.gen";
import { useSignal } from "../realtime/useSignal";
import { getAccessToken } from "./tokenStore";

/**
 * Refreshes the access token when the account changes elsewhere (registration, email verification, a role
 * change), so the claims-driven UI follows without a reload. A signal sent while the connection was down is
 * lost: a resubscribe still holding the token of the moment of the drop refreshes to catch up.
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
      if (isResubscribe && getAccessToken() === tokenAtInterruptionRef.current) {
        void ensureRefreshed();
      }
    },
  });
}
