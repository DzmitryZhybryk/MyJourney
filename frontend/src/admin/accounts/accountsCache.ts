import type { QueryClient } from "@tanstack/react-query";

import { getAccountsQueryKey, type AdminGetAccountsResponse } from "../../api/sdk";

export interface AccountRoleState {
  role: string;
  authVersion: number;
}

/**
 * Writes an account's role and version, as the source of accounts reports them, into every loaded
 * page of the list without a request. The list is a copy updated a moment after the change, so a
 * refetch right now would bring the old role back. A row already holding a newer version is kept.
 */
export function writeAccountRole(queryClient: QueryClient, userId: string, state: AccountRoleState): void {
  queryClient.setQueriesData<AdminGetAccountsResponse>(
    { queryKey: getAccountsQueryKey() },
    (page) =>
      page && {
        ...page,
        items: page.items.map((account) =>
          account.userId === userId && (account.authVersion === null || account.authVersion < state.authVersion)
            ? { ...account, role: state.role, authVersion: state.authVersion }
            : account,
        ),
      },
  );
}
