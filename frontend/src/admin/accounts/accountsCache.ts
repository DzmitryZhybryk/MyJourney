import { useQuery, useQueryClient, type QueryClient } from "@tanstack/react-query";

import type { AdminGetAccountsResponse } from "../../api/sdk";

export interface AccountRoleState {
  role: string;
  authVersion: number;
}

/** Each account's role and version as the source of accounts last answered them, by user id. */
export type KnownAccountRoles = ReadonlyMap<string, AccountRoleState>;

const KNOWN_ROLES_KEY = ["admin", "accounts", "knownRoles"] as const;
const NO_KNOWN_ROLES: KnownAccountRoles = new Map();

function readKnownRoles(queryClient: QueryClient): KnownAccountRoles {
  return queryClient.getQueryData<KnownAccountRoles>(KNOWN_ROLES_KEY) ?? NO_KNOWN_ROLES;
}

/**
 * Remembers an account's role and version from the source's answer, without a request. Kept apart
 * from the list pages: the list is a copy updated a moment after the change, so any list response
 * until then, a refetch or a page not loaded yet, still carries the old role.
 */
export function writeAccountRole(queryClient: QueryClient, userId: string, state: AccountRoleState): void {
  queryClient.setQueryData<KnownAccountRoles>(KNOWN_ROLES_KEY, new Map(readKnownRoles(queryClient)).set(userId, state));
}

/**
 * The roles written so far. They live until logout clears the cache, so a screen reopened while the
 * list still lags shows them too; the query reads back its own entry, so an invalidation keeps them.
 */
export function useKnownAccountRoles(): KnownAccountRoles {
  const queryClient = useQueryClient();
  return useQuery({
    queryKey: KNOWN_ROLES_KEY,
    queryFn: () => readKnownRoles(queryClient),
    initialData: () => readKnownRoles(queryClient),
    staleTime: Infinity,
    gcTime: Infinity,
  }).data;
}

/** The page with each row older than a known answer showing that answer's role and version. */
export function withKnownRoles(page: AdminGetAccountsResponse, known: KnownAccountRoles): AdminGetAccountsResponse {
  return {
    ...page,
    items: page.items.map((account) => {
      const state = known.get(account.userId);
      return state !== undefined && (account.authVersion === null || account.authVersion < state.authVersion)
        ? { ...account, role: state.role, authVersion: state.authVersion }
        : account;
    }),
  };
}
