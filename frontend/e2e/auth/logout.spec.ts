import { expect, test } from "../fixtures";
import { getRefreshCookie, getStoredAccessToken, WEBKIT_SECURE_COOKIE_REASON } from "../helpers/session";

/**
 * E2E: logout (flow C).
 *
 * Real stack: a real `POST /v1/auth/logout/` (204) clears both the server HttpOnly cookie and the
 * local token. The menu item's presence (C1) is checked indirectly by clicking it.
 */
test.describe("Выход", () => {
  test.skip(({ browserName }) => browserName === "webkit", WEBKIT_SECURE_COOKIE_REASON);

  test("logout из меню профиля ведёт на /login и чистит сессию", async ({ authedPage, context }) => {
    // The refresh cookie is set at login; record "before" so the "after" assertion is meaningful.
    expect(await getRefreshCookie(context)).toBeDefined();

    await authedPage.getByRole("button", { name: "Open profile menu" }).click();
    await authedPage.getByRole("menuitem", { name: "Logout" }).click();

    await expect(authedPage).toHaveURL(/\/login$/u);

    expect(await getStoredAccessToken(authedPage)).toBeNull();
    expect(await getRefreshCookie(context)).toBeUndefined();
  });
});
