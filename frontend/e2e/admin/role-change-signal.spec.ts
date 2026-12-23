import type { BrowserContext, Page, WebSocket } from "@playwright/test";

import { expect, test } from "../fixtures";
import { E2E_ADMIN, HAS_E2E_ADMIN } from "../helpers/admin";
import { WEBKIT_SECURE_COOKIE_REASON } from "../helpers/session";
import { loginViaUi } from "../helpers/users";

/**
 * E2E: a role change reaches the open tab of its user (flow N).
 *
 * The only test of the whole signal path: backend -> task -> worker -> Centrifugo -> tab -> `/refresh/`.
 */

const REALTIME_PATH = "/connection/websocket";

/** Resolves once the server has confirmed the tab's subscription: a signal sent earlier is lost by design. */
async function waitForSignalsSubscription(page: Page): Promise<void> {
  const isRealtime = (socket: WebSocket): boolean => new URL(socket.url()).pathname === REALTIME_PATH;
  const socket = await page.waitForEvent("websocket", isRealtime);
  await socket.waitForEvent("framereceived", ({ payload }) => String(payload).includes('"subscribe"'));
}

/** Two pages drawing the WebGL globe in software take most of a CI runner's CPU and of the test's timeout. */
async function blockGlobe(context: BrowserContext): Promise<void> {
  await context.route(/\/GlobeCanvas\.tsx/u, (route) => route.abort());
}

test.describe("Сигнал о смене роли", () => {
  test.skip(!HAS_E2E_ADMIN, "only the throwaway stack (make test-e2e) has the e2e admin");
  test.skip(({ browserName }) => browserName === "webkit", WEBKIT_SECURE_COOKIE_REASON);

  test("админ меняет роль — в открытой вкладке пользователя появляется пункт Admin без перезагрузки", async ({
    page,
    browser,
    freshUser,
  }) => {
    await blockGlobe(page.context());
    const subscribed = waitForSignalsSubscription(page);
    await loginViaUi(page, { login: freshUser.username, password: freshUser.password });
    await subscribed;
    await page.getByRole("button", { name: "Open profile menu" }).click();
    await expect(page.getByRole("menuitem", { name: "Profile" })).toBeVisible();
    await expect(page.getByRole("menuitem", { name: "Admin" })).toBeHidden();

    const adminContext = await browser.newContext();
    await blockGlobe(adminContext);
    const adminPage = await adminContext.newPage();
    await loginViaUi(adminPage, E2E_ADMIN);
    await adminPage.goto(`/admin/accounts?email=${encodeURIComponent(freshUser.email)}`);
    await adminPage.getByRole("button", { name: "Change role (now: User)" }).click();
    await adminPage.getByRole("menuitem", { name: "Administrator" }).click();
    await adminPage.getByRole("dialog").getByRole("button", { name: "Change role" }).click();
    await expect(adminPage.getByRole("button", { name: "Change role (now: Administrator)" })).toBeVisible();

    // The menu stays open: the item appears in it with no action from the user.
    await expect(page.getByRole("menuitem", { name: "Admin" })).toBeVisible();
    await adminContext.close();
  });
});
