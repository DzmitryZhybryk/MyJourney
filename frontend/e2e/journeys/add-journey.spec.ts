import type { Page } from "@playwright/test";

import { expect, test } from "../fixtures";

/**
 * E2E: adding a journey through the form (flow J).
 *
 * The other journey specs create journeys via the API; here the real city search feeds the real form,
 * and the map redraws from what the backend stored. Field validation and server errors are covered by
 * the component tests `AddJourneyPage.*.test.tsx`.
 */

async function pickCity(page: Page, label: string, name: string): Promise<void> {
  await page.getByLabel(label, { exact: true }).fill(name);
  await page.getByRole("option", { name }).first().click();
}

async function pickOption(page: Page, placeholder: string, name: string): Promise<void> {
  await page.getByPlaceholder(placeholder).click();
  await page.getByRole("option", { name, exact: true }).click();
}

test.describe("Добавление поездки", () => {
  test("поездка из формы появляется на карте двумя городами", async ({ authedPage }) => {
    await authedPage.goto("/journeys/add");

    await pickCity(authedPage, "From", "Moscow");
    await pickCity(authedPage, "To", "London");
    await pickOption(authedPage, "Choose transport", "Air");
    await pickOption(authedPage, "Select year", "2020");
    await authedPage.getByRole("button", { name: "Add journey", exact: true }).click();

    await expect(authedPage).toHaveURL(/\/journeys$/u);
    await expect(authedPage.locator(".world-map__city-dot")).toHaveCount(2);
  });
});
