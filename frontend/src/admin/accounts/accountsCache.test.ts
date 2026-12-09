import { QueryClient } from "@tanstack/react-query";
import { describe, expect, it } from "vitest";

import { getAccountsQueryKey, type AdminGetAccountsResponse } from "../../api/sdk";
import { TEST_ACCOUNTS_PAGE } from "../../test/handlers";
import { writeAccountRole } from "./accountsCache";

const [NEO, SMITH] = TEST_ACCOUNTS_PAGE.items;
const FIRST_PAGE_KEY = getAccountsQueryKey({ query: { page: 1 } });
const SECOND_PAGE_KEY = getAccountsQueryKey({ query: { page: 2 } });

function seed(): QueryClient {
  const queryClient = new QueryClient();
  queryClient.setQueryData<AdminGetAccountsResponse>(FIRST_PAGE_KEY, TEST_ACCOUNTS_PAGE);
  queryClient.setQueryData<AdminGetAccountsResponse>(SECOND_PAGE_KEY, { items: [NEO], total: 2 });
  return queryClient;
}

function rowsOf(queryClient: QueryClient, userId: string) {
  return [FIRST_PAGE_KEY, SECOND_PAGE_KEY].flatMap(
    (key) => queryClient.getQueryData<AdminGetAccountsResponse>(key)?.items.filter((row) => row.userId === userId) ?? [],
  );
}

describe("writeAccountRole", () => {
  it("пишет роль и версию в строку аккаунта на каждой загруженной странице, не трогая другие строки", () => {
    const queryClient = seed();

    writeAccountRole(queryClient, NEO.userId, { role: "user", authVersion: 5 });

    expect(rowsOf(queryClient, NEO.userId).map(({ role, authVersion }) => ({ role, authVersion }))).toEqual([
      { role: "user", authVersion: 5 },
      { role: "user", authVersion: 5 },
    ]);
    expect(rowsOf(queryClient, SMITH.userId)).toEqual([SMITH]);
  });

  it.each([
    { name: "та же версия", authVersion: 4 },
    { name: "старая версия", authVersion: 3 },
  ])("не перезаписывает строку, когда пришла $name", ({ authVersion }) => {
    const queryClient = seed();

    writeAccountRole(queryClient, NEO.userId, { role: "user", authVersion });

    expect(rowsOf(queryClient, NEO.userId)).toEqual([NEO, NEO]);
  });

  it("строку без версии перезаписывает любой версией", () => {
    const queryClient = new QueryClient();
    queryClient.setQueryData<AdminGetAccountsResponse>(FIRST_PAGE_KEY, {
      items: [{ ...NEO, authVersion: null }],
      total: 1,
    });

    writeAccountRole(queryClient, NEO.userId, { role: "user", authVersion: 1 });

    expect(rowsOf(queryClient, NEO.userId)).toEqual([{ ...NEO, role: "user", authVersion: 1 }]);
  });
});
