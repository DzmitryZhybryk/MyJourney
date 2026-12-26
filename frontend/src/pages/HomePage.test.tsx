import { http, HttpResponse } from "msw";
import { afterEach, describe, expect, it, vi } from "vitest";

import {
  holdRefreshLockAsAnotherTab,
  installWebLocks,
  queuedForRefreshLock,
  uninstallWebLocks,
} from "../test/crossTab";
import { server } from "../test/handlers";
import { findMenuItem, makeAuthValue, makeVerifiedAuthValue, renderRoutes, screen } from "../test/render";
import type { AuthContextValue } from "../auth/useAuth";
import { useCurrentUser } from "../user/useCurrentUser";
import { HomePage } from "./HomePage";

const BANNER_MESSAGE =
  "Your email isn't verified yet. Some features may be limited until you confirm it.";

function renderHome(authValue: AuthContextValue) {
  return renderRoutes({
    element: <HomePage />,
    path: "/",
    landings: [{ path: "/login", label: "login-landing" }],
    authValue,
  });
}

function ProfileStatus() {
  return <span>{`profile: ${useCurrentUser().status}`}</span>;
}

afterEach(() => {
  uninstallWebLocks();
});

describe("HomePage", () => {
  it("логотип ведёт сразу на /home, без хопа через редирект с корня", () => {
    renderHome(makeVerifiedAuthValue());

    expect(screen.getByRole("link", { name: "MyJourney" })).toHaveAttribute("href", "/home");
  });

  it("logout: меню → Logout → очищает сессию и уводит на /login", async () => {
    const authValue = makeVerifiedAuthValue();
    const { user } = renderHome(authValue);

    await user.click(screen.getByRole("button", { name: "Open profile menu" }));
    await user.click(await findMenuItem("Logout"));

    expect(await screen.findByText("login-landing")).toBeInTheDocument();
    expect(authValue.clearSession).toHaveBeenCalledOnce();
  });

  it("logout ждёт, пока другая вкладка обновит токен, и выходит после неё", async () => {
    installWebLocks();
    const release = await holdRefreshLockAsAnotherTab();
    const authValue = makeVerifiedAuthValue();
    const { user } = renderHome(authValue);

    await user.click(screen.getByRole("button", { name: "Open profile menu" }));
    await user.click(await findMenuItem("Logout"));
    await vi.waitFor(async () => expect(await queuedForRefreshLock()).toBe(1));
    expect(authValue.clearSession).not.toHaveBeenCalled();
    release();

    expect(await screen.findByText("login-landing")).toBeInTheDocument();
    expect(authValue.clearSession).toHaveBeenCalledOnce();
  });

  it("logout идемпотентен: при сетевой ошибке под Web Lock всё равно очищает сессию и уводит на /login", async () => {
    installWebLocks();
    server.use(http.post("/v1/auth/logout/", () => HttpResponse.error()));
    const authValue = makeVerifiedAuthValue();
    const { user } = renderHome(authValue);

    await user.click(screen.getByRole("button", { name: "Open profile menu" }));
    await user.click(await findMenuItem("Logout"));

    expect(await screen.findByText("login-landing")).toBeInTheDocument();
    expect(authValue.clearSession).toHaveBeenCalledOnce();
  });

  it("неверифицированный email: показывает баннер и пункт Verify email открывает диалог", async () => {
    const authValue = makeAuthValue({ isAuthenticated: true, emailVerified: false });
    const { user } = renderHome(authValue);

    expect(screen.getByText(BANNER_MESSAGE)).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Open profile menu" }));
    await user.click(await findMenuItem("Verify email"));

    expect(authValue.openVerifyDialog).toHaveBeenCalled();
  });

  it("дата видна сразу, приветствие с displayName появляется после загрузки профиля", async () => {
    renderHome(makeVerifiedAuthValue());

    // The date does not depend on the network and is there from the first render; the greeting line is not yet.
    expect(screen.getByText(/^[A-Za-z]+ · [A-Za-z]+ \d{4}$/u)).toBeInTheDocument();
    expect(screen.queryByText(/Hello,/u)).not.toBeInTheDocument();

    expect(await screen.findByText("Hello, traveler")).toBeInTheDocument();
  });

  it("ошибка загрузки профиля: дата остаётся, строка приветствия так и не появляется", async () => {
    server.use(
      http.get("/v1/users/me/", () =>
        HttpResponse.json({ code: "internal_error", message: "boom" }, { status: 500 }),
      ),
    );

    // The page looks the same while loading and after the failure: the probe shows when the failure arrived.
    renderRoutes({
      element: (
        <>
          <HomePage />
          <ProfileStatus />
        </>
      ),
      path: "/",
      authValue: makeVerifiedAuthValue(),
    });

    expect(await screen.findByText("profile: error")).toBeInTheDocument();
    expect(screen.getByText(/^[A-Za-z]+ · [A-Za-z]+ \d{4}$/u)).toBeInTheDocument();
    expect(screen.queryByText(/Hello,/u)).not.toBeInTheDocument();
  });

  it("верифицированный email: нет баннера и нет пункта Verify email", async () => {
    const authValue = makeVerifiedAuthValue();
    const { user } = renderHome(authValue);

    expect(screen.queryByText(BANNER_MESSAGE)).not.toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Open profile menu" }));
    // Grab all items at once and check by text that Verify email is not among them.
    const names = (await screen.findAllByRole("menuitem")).map((item) => item.textContent);
    expect(names).toContain("Logout");
    expect(names).not.toContain("Verify email");
  });
});
