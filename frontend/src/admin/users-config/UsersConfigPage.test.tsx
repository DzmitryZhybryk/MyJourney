import type { UserEvent } from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { describe, expect, it } from "vitest";

import type { AdminUpdateUsersConfigRequest } from "../../api/sdk";
import { server, TEST_USERS_CONFIG } from "../../test/handlers";
import { makeVerifiedAuthValue, renderWithProviders, screen, waitFor, within } from "../../test/render";
import { UsersConfigPage } from "./UsersConfigPage";

function renderPage() {
  return renderWithProviders(<UsersConfigPage />, { authValue: makeVerifiedAuthValue() });
}

/** Opens the field showing `from` days and types `to` in it, without closing it. */
async function changeRetention(user: UserEvent, { from, to }: { from: number; to: string }): Promise<void> {
  await user.click(await screen.findByRole("button", { name: `Sent event kept for: ${from} d` }));
  const field = screen.getByRole("textbox", { name: "Sent event kept for" });
  await user.clear(field);
  await user.type(field, to);
}

describe("UsersConfigPage", () => {
  it("показывает заголовок раздела, сведения о версии и срок хранения событий users", async () => {
    renderPage();

    const events = await screen.findByRole("region", { name: "Users events for other modules" });

    expect(screen.getByRole("heading", { name: "Profile events" })).toBeInTheDocument();
    expect(screen.getByText("Initial value")).toBeInTheDocument();
    expect(within(events).getByRole("button", { name: "Sent event kept for: 7 d" })).toBeInTheDocument();
  });

  it("сохраняет изменённый срок с версией, которую правили, а следующую правку — уже с новой", async () => {
    let latest = TEST_USERS_CONFIG;
    const sentBodies: AdminUpdateUsersConfigRequest[] = [];
    server.use(
      http.get("/v1/admin/users/config/", () => HttpResponse.json(latest)),
      http.put("/v1/admin/users/config/", async ({ request }) => {
        const body = (await request.json()) as AdminUpdateUsersConfigRequest;
        sentBodies.push(body);
        latest = { ...latest, version: body.editedVersion + 1, snapshot: body.snapshot };
        return new HttpResponse(null, { status: 204 });
      }),
    );
    const { user } = renderPage();

    await changeRetention(user, { from: 7, to: "30" });
    expect(screen.getByText("From the nightly cleanup")).toBeInTheDocument();
    expect(screen.getByText("1 change not saved")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(screen.queryByRole("button", { name: "Save" })).toBeNull());
    await changeRetention(user, { from: 30, to: "1825" });
    await user.click(screen.getByRole("button", { name: "Save" }));

    await waitFor(() =>
      expect(sentBodies).toEqual([
        { editedVersion: 1, snapshot: { outboxEvent: { retentionDays: 30 } } },
        { editedVersion: 2, snapshot: { outboxEvent: { retentionDays: 1825 } } },
      ]),
    );
  });

  it("срок больше пяти лет показывает границу из схемы и не даёт сохранить", async () => {
    const { user } = renderPage();

    await changeRetention(user, { from: 7, to: "1826{Enter}" });

    expect(await screen.findByRole("alert")).toHaveTextContent("At most 1825");
    expect(screen.getByRole("button", { name: "Save" })).toBeDisabled();
  });

  it("«Отменить» возвращает сохранённый срок", async () => {
    const { user } = renderPage();
    await changeRetention(user, { from: 7, to: "30{Enter}" });

    await user.click(screen.getByRole("button", { name: "Discard" }));

    expect(screen.getByRole("button", { name: "Sent event kept for: 7 d" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Save" })).toBeNull();
  });

  it("на 409 сообщает, что новую версию уже сохранили, и показывает её вместо черновика", async () => {
    let latest = TEST_USERS_CONFIG;
    server.use(
      http.get("/v1/admin/users/config/", () => HttpResponse.json(latest)),
      http.put("/v1/admin/users/config/", () => {
        latest = { ...TEST_USERS_CONFIG, version: 2, snapshot: { outboxEvent: { retentionDays: 14 } } };
        return HttpResponse.json({ code: "config_version_conflict", message: "x" }, { status: 409 });
      }),
    );
    const { user } = renderPage();

    await changeRetention(user, { from: 7, to: "30" });
    await user.click(screen.getByRole("button", { name: "Save" }));

    expect(await screen.findByRole("button", { name: "Sent event kept for: 14 d" })).toBeInTheDocument();
    expect(screen.getByRole("alert")).toHaveTextContent("Someone saved a new version while you were editing");
  });

  it.each([
    { title: "с кодом", status: 500, body: { code: "internal", message: "x" } },
    { title: "без кода", status: 404, body: { detail: "Not Found" } },
  ])("не сохранилось, ответ $title — показывает ошибку и оставляет черновик", async ({ status, body }) => {
    server.use(http.put("/v1/admin/users/config/", () => HttpResponse.json(body, { status })));
    const { user } = renderPage();

    await changeRetention(user, { from: 7, to: "30" });
    await user.click(screen.getByRole("button", { name: "Save" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("Something went wrong. Please try again.");
    expect(screen.getByRole("button", { name: "Sent event kept for: 30 d" })).toBeInTheDocument();
  });

  it("«Отменить» после неудачного сохранения убирает и сообщение об ошибке", async () => {
    server.use(
      http.put("/v1/admin/users/config/", () =>
        HttpResponse.json({ code: "internal", message: "x" }, { status: 500 }),
      ),
    );
    const { user } = renderPage();
    await changeRetention(user, { from: 7, to: "30" });
    await user.click(screen.getByRole("button", { name: "Save" }));
    await screen.findByRole("alert");

    await user.click(screen.getByRole("button", { name: "Discard" }));

    expect(screen.getByRole("button", { name: "Sent event kept for: 7 d" })).toBeInTheDocument();
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("если конфиг не загрузился, просит обновить страницу", async () => {
    server.use(
      http.get("/v1/admin/users/config/", () =>
        HttpResponse.json({ code: "internal", message: "x" }, { status: 500 }),
      ),
    );
    renderPage();

    expect(await screen.findByRole("alert")).toHaveTextContent("Couldn't load the settings. Reload the page.");
  });
});
