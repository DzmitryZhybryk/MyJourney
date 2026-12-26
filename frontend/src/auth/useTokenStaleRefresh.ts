import { useQuery, useQueryClient, type QueryClient } from "@tanstack/react-query";
import { useEffect } from "react";

import { ensureRefreshed } from "../api/client";
import { zTokenStaleSignal } from "../api/generated/zod.gen";
import { getCurrentAccountOptions, getCurrentAccountQueryKey, type GetCurrentAccountResponse } from "../api/sdk";
import { useSignal } from "../realtime/useSignal";
import { decodeAccessTokenClaims } from "./jwt";
import { getAccessToken } from "./tokenStore";

/**
 * Refreshes the access token when the account changes elsewhere (email verification, a role change), so the
 * claims-driven UI follows without a reload. A signal sent while the tab was not subscribed is lost, so every
 * subscription re-reads the account, and a token that disagrees with the account is refreshed.
 */
export function useTokenStaleRefresh(isAuthenticated: boolean): void {
  const queryClient = useQueryClient();
  const { data: account, dataUpdatedAt } = useQuery({ ...getCurrentAccountOptions(), enabled: isAuthenticated });

  useSignal(zTokenStaleSignal, {
    onSignal: () => {
      void ensureRefreshed();
    },
    onSubscribed: () => {
      void rereadAccount(queryClient);
    },
  });

  // `dataUpdatedAt` repeats the check on an unchanged answer: the refresh it asked for last time may have failed.
  // The token is not a dependency: a new one would be compared with an account read before it was issued.
  useEffect(() => {
    if (account !== undefined && isTokenBehind(account)) {
      void ensureRefreshed();
    }
  }, [account, dataUpdatedAt]);
}

/** `invalidateQueries` alone would join a first read still in flight, which may predate the missed change. */
async function rereadAccount(queryClient: QueryClient): Promise<void> {
  const queryKey = getCurrentAccountQueryKey();
  await queryClient.cancelQueries({ queryKey });
  await queryClient.invalidateQueries({ queryKey });
}

function isTokenBehind(account: GetCurrentAccountResponse): boolean {
  const token = getAccessToken();
  const claims = token === null ? null : decodeAccessTokenClaims(token);
  return claims !== null && (claims.role !== account.role || claims.email_verified !== account.emailVerified);
}
