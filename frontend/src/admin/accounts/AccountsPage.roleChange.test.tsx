import { http, HttpResponse } from "msw";
import { describe, expect, it } from "vitest";

import type { AdminGetAccountsResponse } from "../../api/sdk";
import { server, TEST_ACCOUNTS_PAGE } from "../../test/handlers";
import { findMenuItem, makeVerifiedAuthValue, renderWithProviders, screen, waitFor, within } from "../../test/render";
import { AccountsPage } from "./AccountsPage";

const ROLE_PATH = "/v1/admin/auth/accounts/:accountId/role/";
const NEO = TEST_ACCOUNTS_PAGE.items[0];
const CONFLICT_NOTICE =
  "The account changed while you were viewing it. The row now shows its current role — try again if needed";

function renderPage(currentUserId = "55555555-5555-4555-8555-555555555555") {
  return renderWithProviders(<AccountsPage />, {
    route: "/admin/accounts",
    authValue: makeVerifiedAuthValue({
      claims: { sub: currentUserId, email_verified: true, exp: 4_102_444_800, role: "admin" },
    }),
  });
}

async function findNeoRow(): Promise<HTMLElement> {
  return screen.findByRole("row", { name: /neo@example\.com/u });
}

describe("AccountsPage: смена роли", () => {
  it("меняет роль чужого аккаунта после подтверждения и показывает новую роль в строке", async () => {
    const requests: { accountId: string; body: unknown }[] = [];
    server.use(
      http.patch(ROLE_PATH, async ({ request, params }) => {
        requests.push({ accountId: String(params.accountId), body: await request.json() });
        return HttpResponse.json({ role: "user", version: 5 });
      }),
    );
    const { user } = renderPage();

    await user.click(
      within(await findNeoRow()).getByRole("button", { name: "Change role (now: Administrator)" }),
    );
    await user.click(await findMenuItem("User"));
    const dialog = await screen.findByRole("dialog", { name: "Change role?" });

    expect(dialog).toHaveTextContent("The role of neo@example.com will change from “Administrator” to “User”.");

    await user.click(within(dialog).getByRole("button", { name: "Change role" }));

    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    expect(requests).toEqual([{ accountId: NEO.userId, body: { role: "user", expectedVersion: 4 } }]);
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
    renderPage(NEO.userId);

    const table = await screen.findByRole("table");

    expect(within(table).getAllByRole("row")).toHaveLength(4);
    expect(within(table).queryByRole("button", { name: /^Change role/u })).not.toBeInTheDocument();
  });

  it("при конфликте версии пишет в строку текущую роль, закрывает диалог и показывает уведомление до следующего выбора", async () => {
    server.use(
      http.patch(ROLE_PATH, () =>
        HttpResponse.json(
          { code: "auth.account_version_conflict", message: "x", details: { role: "user", version: 9 } },
          { status: 409 },
        ),
      ),
    );
    const { user } = renderPage();

    await user.click(
      within(await findNeoRow()).getByRole("button", { name: "Change role (now: Administrator)" }),
    );
    await user.click(await findMenuItem("User"));
    const dialog = await screen.findByRole("dialog", { name: "Change role?" });
    await user.click(within(dialog).getByRole("button", { name: "Change role" }));

    expect(await screen.findByText(CONFLICT_NOTICE)).toBeInTheDocument();
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    const neoRow = await findNeoRow();
    expect(within(neoRow).getByRole("button", { name: "Change role (now: User)" })).toBeInTheDocument();

    await user.click(within(neoRow).getByRole("button", { name: "Change role (now: User)" }));
    await user.click(await findMenuItem("Administrator"));

    expect(screen.queryByText(CONFLICT_NOTICE)).not.toBeInTheDocument();
  });

  it("другую ошибку показывает в диалоге и не трогает строку", async () => {
    server.use(
      http.patch(ROLE_PATH, () => HttpResponse.json({ code: "auth.account_deleted", message: "x" }, { status: 410 })),
    );
    const { user } = renderPage();

    await user.click(
      within(await findNeoRow()).getByRole("button", { name: "Change role (now: Administrator)" }),
    );
    await user.click(await findMenuItem("User"));
    const dialog = await screen.findByRole("dialog", { name: "Change role?" });
    await user.click(within(dialog).getByRole("button", { name: "Change role" }));

    expect(await within(dialog).findByRole("alert")).toHaveTextContent("This account has been deleted");
    expect(
      within(await findNeoRow()).getByRole("button", { name: "Change role (now: Administrator)" }),
    ).toBeInTheDocument();
  });
});
