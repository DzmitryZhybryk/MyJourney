import { expect, test } from "../fixtures";

/**
 * E2E: the email verification reminder (block F), a real-stack slice that MSW component tests
 * cannot reach.
 *
 * `EmailVerificationBanner.test.tsx` already covers render/dismiss in one jsdom context. Here is
 * only what needs a real browser and backend: a real JWT with `email_verified=false` raises the
 * banner, and the dismiss survives a reload of the tab.
 *
 * Successful verification (enter code -> 204 -> banner disappears, F6/G3) is deliberately NOT in
 * e2e: the code is stored encrypted with a backend-only key (unreachable) and the flow is covered by
 * `VerifyEmailDialog.test.tsx`.
 *
 * F7 relies on the code registration mails by itself: "Send code" right after it hits the real resend
 * pause, so the 429 -> code stage -> countdown path runs against the real error contract.
 */

const BANNER_NAME = "Email verification reminder";
const PROFILE_BUTTON_NAME = "Open profile menu";
const DISMISS_BUTTON_NAME = "Dismiss reminder for this session";
const DIALOG_NAME = "Verify your email";

test.describe("Баннер подтверждения email", () => {
  test("F4: dismiss (×) скрывает баннер и переживает reload той же вкладки", async ({ authedPage }) => {
    const banner = authedPage.getByRole("region", { name: BANNER_NAME });
    await expect(banner).toBeVisible();

    await authedPage.getByRole("button", { name: DISMISS_BUTTON_NAME }).click();
    await expect(banner).toBeHidden();

    // Both the access token and the dismiss flag live in sessionStorage, which survives a tab reload:
    // the session continues without a new login, and only a login resets the flag.
    await authedPage.reload();
    await expect(authedPage.getByRole("button", { name: PROFILE_BUTTON_NAME })).toBeVisible();
    await expect(authedPage.getByRole("region", { name: BANNER_NAME })).toBeHidden();
  });
});

test.describe("Диалог подтверждения email", () => {
  test("F7: «Send code» сразу после регистрации ведёт на ввод кода с остатком паузы на кнопке", async ({
    authedPage,
  }) => {
    await authedPage
      .getByRole("region", { name: BANNER_NAME })
      .getByRole("button", { name: "Verify now" })
      .click();
    const dialog = authedPage.getByRole("dialog", { name: DIALOG_NAME });

    await dialog.getByRole("button", { name: "Send code" }).click();

    await expect(
      dialog.getByText("A code was already sent to your email. Enter the 6 digits below."),
    ).toBeVisible();
    await expect(dialog.getByRole("button", { name: /^New code in \d+:\d{2}$/u })).toBeDisabled();
    await expect(dialog.getByRole("alert")).toBeHidden();
  });
});
