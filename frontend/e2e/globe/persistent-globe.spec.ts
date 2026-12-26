import type { Locator, Page } from "@playwright/test";

import { expect, test } from "../fixtures";
import { FIREFOX_LINUX_WEBGL_REASON, GLOBE_CHUNK } from "../helpers/globe";
import { submitLoginForm } from "../helpers/users";

async function hitsGlobeAtCenter(page: Page, locator: Locator): Promise<boolean> {
  await expect(locator, `${locator} должен быть подключён к DOM для проверки центра`).toBeAttached();
  // An empty flex slot may have zero width: height is enough for its center.
  await expect
    .poll(async () => (await locator.boundingBox())?.height ?? 0, {
      message: `${locator} должен иметь положительную высоту для проверки центра`,
    })
    .toBeGreaterThan(0);
  const box = await locator.boundingBox();
  if (!box) {
    throw new Error(`Не удалось определить boundingBox для ${locator}`);
  }

  return page.evaluate(
    ([x, y]) => (document.elementFromPoint(x, y)?.closest(".persistent-globe") ?? null) !== null,
    [box.x + box.width / 2, box.y + box.height / 2],
  );
}

/**
 * E2E: the app-global globe background (flow W).
 *
 * The only test that runs the real WebGL globe: Vitest mocks its renderer, and a failure is silent in the
 * app because a boundary inside the host swallows it. Waiting for `GLOBE_CHUNK` also guards `blockGlobe`:
 * once the pattern stops matching the chunk, blocking would turn off unnoticed.
 */
test.describe("Настоящий глобус", () => {
  test.use({ hasGlobe: true });
  test.skip(
    ({ browserName }) => browserName === "firefox" && process.platform === "linux",
    FIREFOX_LINUX_WEBGL_REASON,
  );

  test("глобус рисуется на /login и переживает вход: на /home тот же canvas", async ({ page, freshUser }) => {
    const globe = page.locator(".persistent-globe");
    const canvas = globe.locator("canvas");
    const chunkRequest = page.waitForRequest(GLOBE_CHUNK);

    await page.goto("/login");
    await chunkRequest;
    await expect(globe).toHaveAttribute("data-screen", "login");
    await expect(canvas).toBeVisible();
    const canvasNode = await canvas.elementHandle();

    await submitLoginForm(page, { login: freshUser.username, password: freshUser.password });

    await expect(globe).toHaveAttribute("data-screen", "home");
    await expect(canvas).toBeVisible();
    expect(await canvasNode?.evaluate((node) => node.isConnected)).toBe(true);
  });
});

/**
 * E2E: the host of the globe (flow W): its face follows the route, and events pass through the page to it.
 *
 * The globe itself is blocked: the host's CSS layer (framing + scrim) must work without WebGL.
 */
test.describe("Хост глобуса", () => {
  test("форма поездки — грань того же глобуса: уход на дашборд перелетает, а не пересоздаёт его", async ({
    authedPage,
  }) => {
    const globe = authedPage.locator(".persistent-globe");

    // The projects' desktop viewport (>=992px): the globe column beside the form is visible, with its own face.
    await authedPage.goto("/journeys/add");
    await expect(globe).toHaveAttribute("data-screen", "journeyAdd");
    await expect(globe).toHaveAttribute("data-visible", "true");
    const hostNode = await globe.elementHandle();

    await authedPage.getByRole("link", { name: "MyJourney" }).click();

    await expect(globe).toHaveAttribute("data-screen", "home");
    await expect(globe).toHaveAttribute("data-visible", "true");
    // The same DOM node as on the form: a remounted host would reload WebGL instead of flying.
    expect(await hostNode?.evaluate((node) => node.isConnected)).toBe(true);
  });

  test("дашборд пропускает события через слот к глобусу, а шапка сохраняет их", async ({ authedPage }) => {
    const globe = authedPage.locator(".persistent-globe");

    await authedPage.goto("/home");
    await expect(globe, "На /home глобус должен переключиться на грань home").toHaveAttribute("data-screen", "home");
    await expect(globe, "На /home глобус должен принимать события указателя").toHaveAttribute("data-interactive", "true");

    expect(
      await hitsGlobeAtCenter(authedPage, authedPage.locator(".home-stage")),
      "Центр слота дашборда должен пропускать события к .persistent-globe",
    ).toBe(true);
    expect(
      await hitsGlobeAtCenter(authedPage, authedPage.getByRole("link", { name: "MyJourney" })),
      "Ссылка MyJourney в шапке должна сохранять события, не пропуская их к глобусу",
    ).toBe(false);
  });

  test("форма поездки пропускает события через слот к глобусу, а заголовок сохраняет их", async ({ authedPage }) => {
    const globe = authedPage.locator(".persistent-globe");

    await authedPage.goto("/journeys/add");
    await expect(globe, "На /journeys/add глобус должен переключиться на грань journeyAdd").toHaveAttribute(
      "data-screen",
      "journeyAdd",
    );
    await expect(globe, "На /journeys/add глобус должен принимать события указателя").toHaveAttribute(
      "data-interactive",
      "true",
    );

    expect(
      await hitsGlobeAtCenter(authedPage, authedPage.locator(".add-journey__globe-col")),
      "Центр колонки глобуса на форме поездки должен пропускать события к .persistent-globe",
    ).toBe(true);
    expect(
      await hitsGlobeAtCenter(authedPage, authedPage.getByRole("heading", { level: 1, name: "New journey" })),
      "Заголовок New journey должен сохранять события в колонке формы, не пропуская их к глобусу",
    ).toBe(false);
  });
});
