import type { QueryClient } from "@tanstack/react-query";
import type { UserEvent } from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { describe, expect, it } from "vitest";

import { getAccountsQueryKey, type AdminGetAccountsResponse } from "../../api/sdk";
import { server, TEST_ACCOUNTS_PAGE } from "../../test/handlers";
import {
  act,
  createTestQueryClient,
  findMenuItem,
  makeVerifiedAuthValue,
  renderWithProviders,
  screen,
  waitFor,
  within,
} from "../../test/render";
import { AccountsPage } from "./AccountsPage";

const ROLE_PATH = "/v1/admin/auth/accounts/:accountId/role/";
const NEO = TEST_ACCOUNTS_PAGE.items[0];
const CONFLICT_NOTICE =
  "The account changed while you were viewing it. The row now shows its current role — try again if needed";

interface AccountRoleState {
  role: string;
  version: number;
}

interface RoleRequest {
  accountId: string;
  body: unknown;
}

/**
 * The source of accounts for one account, answering like the backend: a stale `expectedVersion`
 * gets 409 with the current state, a current one changes the role and bumps the version.
 */
function serveAccountRole(initial: AccountRoleState): RoleRequest[] {
  const requests: RoleRequest[] = [];
  let current = initial;
  server.use(
    http.patch(ROLE_PATH, async ({ request, params }) => {
      const body = (await request.json()) as { role: string; expectedVersion: number };
      requests.push({ accountId: String(params.accountId), body });
      if (body.expectedVersion !== current.version) {
        return HttpResponse.json(
          { code: "auth.account_version_conflict", message: "x", details: current },
          { status: 409 },
        );
      }
      current = { role: body.role, version: current.version + 1 };
      return HttpResponse.json(current);
    }),
  );
  return requests;
}

function renderPage({
  currentUserId = "55555555-5555-4555-8555-555555555555",
  queryClient,
}: { currentUserId?: string; queryClient?: QueryClient } = {}) {
  return renderWithProviders(<AccountsPage />, {
    route: "/admin/accounts",
    queryClient,
    authValue: makeVerifiedAuthValue({
      claims: { sub: currentUserId, email_verified: true, exp: 4_102_444_800, role: "admin" },
    }),
  });
}

async function findNeoRow(): Promise<HTMLElement> {
  return screen.findByRole("row", { name: /neo@example\.com/u });
}

async function openRoleDialog(user: UserEvent, fromLabel: string, toLabel: string): Promise<HTMLElement> {
  await user.click(within(await findNeoRow()).getByRole("button", { name: `Change role (now: ${fromLabel})` }));
  await user.click(await findMenuItem(toLabel));
  return screen.findByRole("dialog", { name: "Change role?" });
}

async function confirmRoleChange(user: UserEvent, dialog: HTMLElement): Promise<void> {
  await user.click(within(dialog).getByRole("button", { name: "Change role" }));
}

describe("AccountsPage: смена роли", () => {
  it("меняет роль чужого аккаунта после подтверждения и показывает новую роль в строке", async () => {
    const requests = serveAccountRole({ role: "admin", version: 4 });
    const { user } = renderPage();

    const dialog = await openRoleDialog(user, "Administrator", "User");

    expect(dialog).toHaveTextContent("The role of neo@example.com will change from “Administrator” to “User”.");

    await confirmRoleChange(user, dialog);

    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    expect(requests).toEqual([{ accountId: NEO.userId, body: { role: "user", expectedVersion: 4 } }]);
    expect(within(await findNeoRow()).getByRole("button", { name: "Change role (now: User)" })).toBeInTheDocument();
  });

  it("держит новую роль в строке после перезапроса списка и повторного открытия экрана, пока список отстаёт", async () => {
    serveAccountRole({ role: "admin", version: 4 });
    const queryClient = createTestQueryClient();
    const { user, unmount } = renderPage({ queryClient });
    await confirmRoleChange(user, await openRoleDialog(user, "Administrator", "User"));
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    const laggingPage: AdminGetAccountsResponse = {
      ...TEST_ACCOUNTS_PAGE,
      items: [{ ...NEO, displayName: "Mr. Anderson" }, TEST_ACCOUNTS_PAGE.items[1]],
    };
    server.use(http.get("/v1/admin/backoffice/accounts/", () => HttpResponse.json(laggingPage)));

    await act(() => queryClient.invalidateQueries({ queryKey: getAccountsQueryKey() }));
    await screen.findByText("Mr. Anderson");

    expect(within(await findNeoRow()).getByRole("button", { name: "Change role (now: User)" })).toBeInTheDocument();

    unmount();
    renderPage({ queryClient });

    expect(within(await findNeoRow()).getByRole("button", { name: "Change role (now: User)" })).toBeInTheDocument();
  });

  it("свою, удалённую и ещё не дошедшую из учётных записей строку показывает текстом", async () => {
    const page: AdminGetAccountsResponse = {
      items: [
        NEO,
        TEST_ACCOUNTS_PAGE.items[1],
        {
          ...NEO,
          userId: "66666666-6666-4666-8666-666666666666",
          email: "trinity@example.com",
          authVersion: null,
        },
      ],
      total: 3,
    };
    server.use(http.get("/v1/admin/backoffice/accounts/", () => HttpResponse.json(page)));
    renderPage({ currentUserId: NEO.userId });

    const table = await screen.findByRole("table");

    expect(within(table).getAllByRole("row")).toHaveLength(4);
    expect(within(table).queryByRole("button", { name: /^Change role/u })).not.toBeInTheDocument();
  });

  it("при конфликте версии показывает текущую роль и уведомление, а повтор уходит с версией из ответа", async () => {
    const requests = serveAccountRole({ role: "user", version: 9 });
    const { user } = renderPage();

    await confirmRoleChange(user, await openRoleDialog(user, "Administrator", "User"));

    expect(await screen.findByText(CONFLICT_NOTICE)).toBeInTheDocument();
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());

    const retryDialog = await openRoleDialog(user, "User", "Administrator");

    expect(screen.queryByText(CONFLICT_NOTICE)).not.toBeInTheDocument();

    await confirmRoleChange(user, retryDialog);

    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    expect(requests.map(({ body }) => body)).toEqual([
      { role: "user", expectedVersion: 4 },
      { role: "admin", expectedVersion: 9 },
    ]);
    expect(
      within(await findNeoRow()).getByRole("button", { name: "Change role (now: Administrator)" }),
    ).toBeInTheDocument();
  });

  it("другую ошибку показывает в диалоге и не трогает строку", async () => {
    server.use(
      http.patch(ROLE_PATH, () => HttpResponse.json({ code: "auth.account_deleted", message: "x" }, { status: 410 })),
    );
    const { user } = renderPage();

    const dialog = await openRoleDialog(user, "Administrator", "User");
    await confirmRoleChange(user, dialog);

    expect(await within(dialog).findByRole("alert")).toHaveTextContent("This account has been deleted");
    expect(
      within(await findNeoRow()).getByRole("button", { name: "Change role (now: Administrator)" }),
    ).toBeInTheDocument();
  });
});
