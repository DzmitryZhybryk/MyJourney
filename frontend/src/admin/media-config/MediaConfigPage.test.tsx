import { delay, http, HttpResponse } from "msw";
import { describe, expect, it } from "vitest";

import { type AdminUpdateMediaConfigRequest, getAccountsByIdsQueryKey } from "../../api/sdk";
import { server, TEST_ADMIN_ACCOUNT, TEST_MEDIA_CONFIG, TEST_UPLOAD_RULES } from "../../test/handlers";
import {
  createTestQueryClient,
  makeVerifiedAuthValue,
  renderWithProviders,
  returnToTab,
  screen,
  waitFor,
  within,
} from "../../test/render";
import { MediaConfigPage } from "./MediaConfigPage";

const MEGABYTE = 1024 * 1024;

function renderPage(queryClient = createTestQueryClient()) {
  return renderWithProviders(<MediaConfigPage />, {
    authValue: makeVerifiedAuthValue(),
    queryClient,
  });
}

function serveConfigSavedBy(accountId: string) {
  server.use(
    http.get("/v1/admin/media/config/", () => HttpResponse.json({ ...TEST_MEDIA_CONFIG, createdBy: accountId })),
  );
}

describe("MediaConfigPage", () => {
  it("показывает версию, автора деплоя и подпись стороны по оси из кода", async () => {
    renderPage();

    expect(await screen.findByText("Initial value")).toBeInTheDocument();
    expect(screen.getByText("Short side from")).toBeInTheDocument();
    expect(screen.getByText("Long side from")).toBeInTheDocument();
    expect(
      within(screen.getByRole("region", { name: "Avatar" })).getByRole("button", { name: "Size up to: 30 MB" }),
    ).toBeInTheDocument();
  });

  it("правка числа сразу даёт кнопку сохранения, а сохранение шлёт весь конфиг в байтах с версией", async () => {
    let sentBody: AdminUpdateMediaConfigRequest | null = null;
    server.use(
      http.put("/v1/admin/media/config/", async ({ request }) => {
        sentBody = (await request.json()) as AdminUpdateMediaConfigRequest;
        return new HttpResponse(null, { status: 204 });
      }),
    );
    const { user } = renderPage();

    const avatar = await screen.findByRole("region", { name: "Avatar" });
    await user.click(within(avatar).getByRole("button", { name: "Size up to: 30 MB" }));
    const field = within(avatar).getByRole("textbox", { name: "Size up to" });
    await user.clear(field);
    await user.type(field, "20");
    await user.click(screen.getByRole("button", { name: "Save" }));

    await waitFor(() => expect(sentBody).not.toBeNull());
    expect(sentBody).toEqual({
      editedVersion: 1,
      snapshot: {
        ...TEST_MEDIA_CONFIG.snapshot,
        avatar: { ...TEST_MEDIA_CONFIG.snapshot.avatar, maxSizeBytes: 20 * MEGABYTE },
      },
    });
  });

  it("пока поле пустое, сохранить нельзя — черновик держит прошлое значение, а не видимое", async () => {
    const { user } = renderPage();

    const avatar = await screen.findByRole("region", { name: "Avatar" });
    await user.click(within(avatar).getByRole("button", { name: "Size up to: 30 MB" }));
    const field = within(avatar).getByRole("textbox", { name: "Size up to" });
    await user.clear(field);
    await user.type(field, "5");
    await user.clear(field);

    expect(screen.getByRole("button", { name: "Save" })).toBeDisabled();

    await user.type(field, "6");

    expect(screen.getByRole("button", { name: "Save" })).toBeEnabled();
  });

  it("снятый формат попадает в черновик, «Discard» возвращает сохранённый конфиг", async () => {
    const { user } = renderPage();

    const [avatarPng] = await screen.findAllByRole("checkbox", { name: "PNG" });
    await user.click(avatarPng);

    expect(screen.getByText("1 change not saved")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Discard" }));

    expect(screen.queryByRole("button", { name: "Save" })).toBeNull();
    expect(screen.getAllByRole("checkbox", { name: "PNG" })[0]).toBeChecked();
  });

  it("последний формат вида снять нельзя", async () => {
    const { user } = renderPage();

    const [videoMp4] = await screen.findAllByRole("checkbox", { name: "MP4" });
    await user.click(videoMp4);

    expect(videoMp4).toBeChecked();
    expect(screen.queryByRole("button", { name: "Save" })).toBeNull();
  });

  it("на 409 сообщает, что новую версию уже сохранили, загружает её и сбрасывает черновик", async () => {
    let latest = TEST_MEDIA_CONFIG;
    server.use(
      http.get("/v1/admin/media/config/", () => HttpResponse.json(latest)),
      http.put("/v1/admin/media/config/", () => {
        latest = { ...TEST_MEDIA_CONFIG, version: 2 };
        return HttpResponse.json({ code: "config_version_conflict", message: "x" }, { status: 409 });
      }),
    );
    const { user } = renderPage();

    const [avatarPng] = await screen.findAllByRole("checkbox", { name: "PNG" });
    await user.click(avatarPng);
    await user.click(screen.getByRole("button", { name: "Save" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("Someone saved a new version while you were editing");
    expect(await screen.findByText("2")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Save" })).toBeNull();
    expect(screen.getAllByRole("checkbox", { name: "PNG" })[0]).toBeChecked();
  });

  it("сообщение о чужой версии остаётся после её загрузки и пропадает, как только начато новое сохранение", async () => {
    let latest = TEST_MEDIA_CONFIG;
    server.use(
      http.get("/v1/admin/media/config/", () => HttpResponse.json(latest)),
      http.put("/v1/admin/media/config/", async () => {
        if (latest.version === 2) await delay("infinite");
        latest = { ...TEST_MEDIA_CONFIG, version: 2 };
        return HttpResponse.json({ code: "config_version_conflict", message: "x" }, { status: 409 });
      }),
    );
    const { user } = renderPage();

    await user.click((await screen.findAllByRole("checkbox", { name: "PNG" }))[0]);
    await user.click(screen.getByRole("button", { name: "Save" }));
    await screen.findByText("2");

    expect(screen.getByRole("alert")).toHaveTextContent("Someone saved a new version while you were editing");

    await user.click(screen.getAllByRole("checkbox", { name: "PNG" })[0]);
    await user.click(screen.getByRole("button", { name: "Save" }));

    await waitFor(() => expect(screen.queryByRole("alert")).toBeNull());
  });

  it("возврат на вкладку не подменяет черновик версией, которую за это время сохранил другой", async () => {
    let latest = TEST_MEDIA_CONFIG;
    server.use(http.get("/v1/admin/media/config/", () => HttpResponse.json(latest)));
    const queryClient = createTestQueryClient({ refetchOnWindowFocus: true });
    const { user } = renderPage(queryClient);
    await user.click((await screen.findAllByRole("checkbox", { name: "PNG" }))[0]);
    latest = { ...TEST_MEDIA_CONFIG, version: 2 };

    await returnToTab();

    await waitFor(() => expect(queryClient.isFetching()).toBe(0));
    expect(screen.getAllByRole("checkbox", { name: "PNG" })[0]).not.toBeChecked();
    expect(screen.getByRole("button", { name: "Save" })).toBeEnabled();
  });

  it.each([
    { outcome: "сохранения", respond: () => new HttpResponse(null, { status: 204 }) },
    {
      outcome: "409",
      respond: () => HttpResponse.json({ code: "config_version_conflict", message: "x" }, { status: 409 }),
    },
  ])("после $outcome перечитывает публичные правила загрузки", async ({ respond }) => {
    let rulesRequests = 0;
    server.use(
      http.get("/v1/media/config/", () => {
        rulesRequests += 1;
        return HttpResponse.json(TEST_UPLOAD_RULES);
      }),
      http.put("/v1/admin/media/config/", respond),
    );
    const { user } = renderPage();
    await user.click((await screen.findAllByRole("checkbox", { name: "PNG" }))[0]);
    await screen.findByText("Short side from");
    expect(rulesRequests).toBe(1);

    await user.click(screen.getByRole("button", { name: "Save" }));

    await waitFor(() => expect(rulesRequests).toBe(2));
  });

  it("если конфиг не загрузился, просит обновить страницу", async () => {
    server.use(
      http.get("/v1/admin/media/config/", () =>
        HttpResponse.json({ code: "internal", message: "x" }, { status: 500 }),
      ),
    );
    renderPage();

    expect(await screen.findByRole("alert")).toHaveTextContent("Couldn't load the upload rules. Reload the page.");
  });

  it("после сохранения загружает новую версию, и следующее сохранение уходит уже с ней", async () => {
    let latest = TEST_MEDIA_CONFIG;
    const editedVersions: number[] = [];
    server.use(
      http.get("/v1/admin/media/config/", () => HttpResponse.json(latest)),
      http.put("/v1/admin/media/config/", async ({ request }) => {
        const { editedVersion, snapshot } = (await request.json()) as AdminUpdateMediaConfigRequest;
        editedVersions.push(editedVersion);
        latest = { ...latest, version: editedVersion + 1, snapshot };
        return new HttpResponse(null, { status: 204 });
      }),
    );
    const { user } = renderPage();

    await user.click((await screen.findAllByRole("checkbox", { name: "PNG" }))[0]);
    await user.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(screen.queryByRole("button", { name: "Save" })).toBeNull());
    await user.click(screen.getAllByRole("checkbox", { name: "PNG" })[0]);
    await user.click(screen.getByRole("button", { name: "Save" }));

    await waitFor(() => expect(editedVersions).toEqual([1, 2]));
  });

  it.each([
    {
      failure: "500",
      respond: () => HttpResponse.json({ code: "internal", message: "x" }, { status: 500 }),
      text: "Something went wrong. Please try again.",
    },
    { failure: "сбой сети", respond: () => HttpResponse.error(), text: "Network error. Please try again." },
  ])("не сохранилось ($failure) — показывает ошибку и оставляет черновик", async ({ respond, text }) => {
    server.use(http.put("/v1/admin/media/config/", respond));
    const { user } = renderPage();

    const [avatarPng] = await screen.findAllByRole("checkbox", { name: "PNG" });
    await user.click(avatarPng);
    await user.click(screen.getByRole("button", { name: "Save" }));

    expect(await screen.findByRole("alert")).toHaveTextContent(text);
    expect(avatarPng).not.toBeChecked();
    expect(screen.getByRole("button", { name: "Save" })).toBeEnabled();
  });

  it("автор версии показан email'ом, полный id — в подсказке", async () => {
    serveConfigSavedBy(TEST_ADMIN_ACCOUNT.id);
    renderPage();

    expect(await screen.findByText("admin@example.com")).toHaveAttribute("title", TEST_ADMIN_ACCOUNT.id);
  });

  it("удалённый автор показан email'ом с пометкой", async () => {
    serveConfigSavedBy(TEST_ADMIN_ACCOUNT.id);
    server.use(
      http.get("/v1/admin/auth/accounts/", () =>
        HttpResponse.json({ accounts: [{ ...TEST_ADMIN_ACCOUNT, isDeleted: true }] }),
      ),
    );
    renderPage();

    expect(await screen.findByText("admin@example.com (deleted)")).toBeInTheDocument();
  });

  it("автор, которого auth не знает, показан как удалённый аккаунт", async () => {
    const unknownId = "33333333-3333-4333-8333-333333333333";
    serveConfigSavedBy(unknownId);
    renderPage();

    expect(await screen.findByText("Deleted account")).toHaveAttribute("title", unknownId);
  });

  it("если auth не ответил, остаётся id автора, а не «удалённый аккаунт»", async () => {
    serveConfigSavedBy(TEST_ADMIN_ACCOUNT.id);
    server.use(
      http.get("/v1/admin/auth/accounts/", () =>
        HttpResponse.json({ code: "internal", message: "x" }, { status: 500 }),
      ),
    );
    const queryClient = createTestQueryClient();
    renderPage(queryClient);

    const accountsKey = getAccountsByIdsQueryKey({ query: { ids: [TEST_ADMIN_ACCOUNT.id] } });
    await waitFor(() => expect(queryClient.getQueryState(accountsKey)?.status).toBe("error"));
    expect(screen.getByText(TEST_ADMIN_ACCOUNT.id)).toBeInTheDocument();
    expect(screen.queryByText("Deleted account")).toBeNull();
  });
});
