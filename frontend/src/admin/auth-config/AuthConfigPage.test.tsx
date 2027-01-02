import type { UserEvent } from "@testing-library/user-event";
import { delay, http, HttpResponse } from "msw";
import { describe, expect, it } from "vitest";

import type { AdminUpdateAuthConfigRequest } from "../../api/sdk";
import { server, TEST_AUTH_CONFIG } from "../../test/handlers";
import {
  createTestQueryClient,
  makeVerifiedAuthValue,
  renderWithProviders,
  returnToTab,
  screen,
  waitFor,
  within,
} from "../../test/render";
import { AuthConfigPage } from "./AuthConfigPage";

function renderPage(queryClient = createTestQueryClient()) {
  return renderWithProviders(<AuthConfigPage />, { authValue: makeVerifiedAuthValue(), queryClient });
}

/** Saves a pause the server rejects as longer than the code's life; returns once the error is shown. */
async function saveTooLongCooldown(user: UserEvent): Promise<void> {
  server.use(
    http.put("/v1/admin/auth/config/", () =>
      HttpResponse.json({ code: "auth.resend_cooldown_too_long", message: "x" }, { status: 400 }),
    ),
  );
  await user.click(await screen.findByRole("button", { name: "Resend allowed after: 60 s" }));
  const field = screen.getByRole("textbox", { name: "Resend allowed after" });
  await user.clear(field);
  await user.type(field, "600");
  await user.click(screen.getByRole("button", { name: "Save" }));

  expect(await screen.findByRole("alert")).toHaveTextContent("The pause must be shorter than the code's lifetime");
}

describe("AuthConfigPage", () => {
  it("показывает все группы со значениями и единицами, у числа попыток единицы нет", async () => {
    renderPage();

    const code = await screen.findByRole("region", { name: "Email verification code" });
    const sessions = screen.getByRole("region", { name: "Sessions" });
    const events = screen.getByRole("region", { name: "Auth events for other modules" });

    expect(screen.getByText("Initial value")).toBeInTheDocument();
    expect(within(code).getByRole("button", { name: "Code is valid for: 15 min" })).toBeInTheDocument();
    expect(within(code).getByRole("button", { name: "Entry attempts: 5" })).toBeInTheDocument();
    expect(within(code).getByRole("button", { name: "Resend allowed after: 60 s" })).toBeInTheDocument();
    expect(within(sessions).getByRole("button", { name: "Idle session lasts: 30 d" })).toBeInTheDocument();
    expect(within(sessions).getByRole("button", { name: "Token replay forgiven within: 30 s" })).toBeInTheDocument();
    expect(within(events).getByRole("button", { name: "Sent event kept for: 7 d" })).toBeInTheDocument();
  });

  it("срок хранения событий принимает пять лет, а сохранение шлёт весь конфиг с версией", async () => {
    let sentBody: AdminUpdateAuthConfigRequest | null = null;
    server.use(
      http.put("/v1/admin/auth/config/", async ({ request }) => {
        sentBody = (await request.json()) as AdminUpdateAuthConfigRequest;
        return new HttpResponse(null, { status: 204 });
      }),
    );
    const { user } = renderPage();

    await user.click(await screen.findByRole("button", { name: "Sent event kept for: 7 d" }));
    const field = screen.getByRole("textbox", { name: "Sent event kept for" });
    await user.clear(field);
    await user.type(field, "1825");
    await user.click(screen.getByRole("button", { name: "Save" }));

    await waitFor(() => expect(sentBody).not.toBeNull());
    expect(sentBody).toEqual({
      editedVersion: 1,
      snapshot: { ...TEST_AUTH_CONFIG.snapshot, outboxEvent: { retentionDays: 1825 } },
    });
  });

  it.each(["Expired code kept for", "Expired session kept for", "Sent event kept for"])(
    "ноль дней в поле «%s» — ошибка, и сохранить его нельзя",
    async (label) => {
      const { user } = renderPage();

      await user.click(await screen.findByRole("button", { name: `${label}: 7 d` }));
      const field = screen.getByRole("textbox", { name: label });
      await user.clear(field);
      await user.type(field, "0{Enter}");

      expect(await screen.findByRole("alert")).toHaveTextContent("At least 1");
      expect(screen.queryByRole("button", { name: "Save" })).toBeNull();
    },
  );

  it("подсказка «когда подействует» видна только под изменённым значением", async () => {
    const { user } = renderPage();

    await user.click(await screen.findByRole("button", { name: "Entry attempts: 5" }));
    expect(screen.queryByText("Right away, codes already sent included")).toBeNull();

    const field = screen.getByRole("textbox", { name: "Entry attempts" });
    await user.clear(field);
    await user.type(field, "3");

    expect(screen.getByText("Right away, codes already sent included")).toBeInTheDocument();
    expect(screen.getByText("1 change not saved")).toBeInTheDocument();
  });

  it("Enter закрывает поле с новым значением, фокус — на значении", async () => {
    const { user } = renderPage();
    await user.click(await screen.findByRole("button", { name: "Entry attempts: 5" }));

    await user.type(screen.getByRole("textbox", { name: "Entry attempts" }), "{Backspace}4{Enter}");

    expect(screen.queryByRole("textbox", { name: "Entry attempts" })).toBeNull();
    expect(screen.getByRole("button", { name: "Entry attempts: 4" })).toHaveFocus();
  });

  it("значение за пределом показывает границу из схемы и не даёт сохранить", async () => {
    const { user } = renderPage();

    await user.click(await screen.findByRole("button", { name: "Code is valid for: 15 min" }));
    const field = screen.getByRole("textbox", { name: "Code is valid for" });
    await user.clear(field);
    await user.type(field, "61{Enter}");

    expect(await screen.findByRole("alert")).toHaveTextContent("At most 60");
    expect(screen.getByRole("button", { name: "Save" })).toBeDisabled();
  });

  it("400 о слишком длинной паузе показывается под паузой и пропадает при следующей правке", async () => {
    const { user } = renderPage();
    await saveTooLongCooldown(user);

    const row = screen.getByRole("button", { name: "Resend allowed after: 600 s" }).closest("dd");
    expect(row).toContainElement(screen.getByRole("alert"));

    await user.click(screen.getByRole("button", { name: "Resend allowed after: 600 s" }));
    await user.type(screen.getByRole("textbox", { name: "Resend allowed after" }), "{Backspace}");

    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("ошибка о длинной паузе пропадает вместе с отменённым черновиком", async () => {
    const { user } = renderPage();
    await saveTooLongCooldown(user);

    await user.click(screen.getByRole("button", { name: "Discard" }));

    expect(screen.queryByRole("alert")).toBeNull();
    expect(screen.getByRole("button", { name: "Resend allowed after: 60 s" })).toBeInTheDocument();
  });

  it("ошибка о длинной паузе пропадает, как только начато новое сохранение", async () => {
    const { user } = renderPage();
    await saveTooLongCooldown(user);
    server.use(
      http.put("/v1/admin/auth/config/", async () => {
        await delay("infinite");
      }),
    );

    await user.click(screen.getByRole("button", { name: "Save" }));

    await waitFor(() => expect(screen.queryByRole("alert")).toBeNull());
  });

  it("на 409 сообщает, что новую версию уже сохранили, загружает её и сбрасывает черновик", async () => {
    let latest = TEST_AUTH_CONFIG;
    server.use(
      http.get("/v1/admin/auth/config/", () => HttpResponse.json(latest)),
      http.put("/v1/admin/auth/config/", () => {
        latest = { ...TEST_AUTH_CONFIG, version: 2 };
        return HttpResponse.json({ code: "config_version_conflict", message: "x" }, { status: 409 });
      }),
    );
    const { user } = renderPage();

    await user.click(await screen.findByRole("button", { name: "Entry attempts: 5" }));
    const field = screen.getByRole("textbox", { name: "Entry attempts" });
    await user.clear(field);
    await user.type(field, "4{Enter}");
    await user.click(screen.getByRole("button", { name: "Save" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("Someone saved a new version while you were editing");
    expect(await screen.findByText("2")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Save" })).toBeNull();
    expect(screen.getByRole("button", { name: "Entry attempts: 5" })).toBeInTheDocument();
  });

  it("сообщение о чужой версии остаётся после её загрузки и пропадает, как только начато новое сохранение", async () => {
    let latest = TEST_AUTH_CONFIG;
    server.use(
      http.get("/v1/admin/auth/config/", () => HttpResponse.json(latest)),
      http.put("/v1/admin/auth/config/", async () => {
        if (latest.version === 2) await delay("infinite");
        latest = { ...TEST_AUTH_CONFIG, version: 2 };
        return HttpResponse.json({ code: "config_version_conflict", message: "x" }, { status: 409 });
      }),
    );
    const { user } = renderPage();

    await user.click(await screen.findByRole("button", { name: "Entry attempts: 5" }));
    await user.type(screen.getByRole("textbox", { name: "Entry attempts" }), "{Backspace}4");
    await user.click(screen.getByRole("button", { name: "Save" }));
    await screen.findByText("2");

    expect(screen.getByRole("alert")).toHaveTextContent("Someone saved a new version while you were editing");

    await user.click(screen.getByRole("button", { name: "Entry attempts: 5" }));
    await user.type(screen.getByRole("textbox", { name: "Entry attempts" }), "{Backspace}3");
    await user.click(screen.getByRole("button", { name: "Save" }));

    await waitFor(() => expect(screen.queryByRole("alert")).toBeNull());
  });

  it("возврат на вкладку не подменяет черновик версией, которую за это время сохранил другой", async () => {
    let latest = TEST_AUTH_CONFIG;
    server.use(http.get("/v1/admin/auth/config/", () => HttpResponse.json(latest)));
    const queryClient = createTestQueryClient({ refetchOnWindowFocus: true });
    const { user } = renderPage(queryClient);
    await user.click(await screen.findByRole("button", { name: "Entry attempts: 5" }));
    await user.type(screen.getByRole("textbox", { name: "Entry attempts" }), "{Backspace}4{Enter}");
    latest = { ...TEST_AUTH_CONFIG, version: 2 };

    await returnToTab();

    await waitFor(() => expect(queryClient.isFetching()).toBe(0));
    expect(screen.getByRole("button", { name: "Entry attempts: 4" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Save" })).toBeEnabled();
  });

  it("после сохранения загружает новую версию, и следующее сохранение уходит уже с ней", async () => {
    let latest = TEST_AUTH_CONFIG;
    const editedVersions: number[] = [];
    server.use(
      http.get("/v1/admin/auth/config/", () => HttpResponse.json(latest)),
      http.put("/v1/admin/auth/config/", async ({ request }) => {
        const { editedVersion, snapshot } = (await request.json()) as AdminUpdateAuthConfigRequest;
        editedVersions.push(editedVersion);
        latest = { ...latest, version: editedVersion + 1, snapshot };
        return new HttpResponse(null, { status: 204 });
      }),
    );
    const { user } = renderPage();

    await user.click(await screen.findByRole("button", { name: "Entry attempts: 5" }));
    await user.type(screen.getByRole("textbox", { name: "Entry attempts" }), "{Backspace}4");
    await user.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(screen.queryByRole("button", { name: "Save" })).toBeNull());
    await user.click(screen.getByRole("button", { name: "Entry attempts: 4" }));
    await user.type(screen.getByRole("textbox", { name: "Entry attempts" }), "{Backspace}3");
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
    server.use(http.put("/v1/admin/auth/config/", respond));
    const { user } = renderPage();

    await user.click(await screen.findByRole("button", { name: "Entry attempts: 5" }));
    await user.type(screen.getByRole("textbox", { name: "Entry attempts" }), "{Backspace}4");
    await user.click(screen.getByRole("button", { name: "Save" }));

    expect(await screen.findByRole("alert")).toHaveTextContent(text);
    expect(screen.getByRole("button", { name: "Entry attempts: 4" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Save" })).toBeEnabled();
  });

  it("если конфиг не загрузился, просит обновить страницу", async () => {
    server.use(
      http.get("/v1/admin/auth/config/", () => HttpResponse.json({ code: "internal", message: "x" }, { status: 500 })),
    );
    renderPage();

    expect(await screen.findByRole("alert")).toHaveTextContent("Couldn't load the settings. Reload the page.");
  });
});
