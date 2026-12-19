import { describe, expect, it } from "vitest";

import { TEST_ACCOUNTS_PAGE } from "../../test/handlers";
import { withKnownRoles } from "./accountsCache";

const [NEO, SMITH] = TEST_ACCOUNTS_PAGE.items;

describe("withKnownRoles", () => {
  it("показывает известную роль и версию в строке со старой версией, не трогая другие строки", () => {
    const page = withKnownRoles(TEST_ACCOUNTS_PAGE, new Map([[NEO.userId, { role: "user", authVersion: 5 }]]));

    expect(page).toEqual({ ...TEST_ACCOUNTS_PAGE, items: [{ ...NEO, role: "user", authVersion: 5 }, SMITH] });
  });

  it.each([
    { name: "та же версия", authVersion: 4 },
    { name: "версия новее известной", authVersion: 5 },
  ])("оставляет строку как есть, когда в ней $name", ({ authVersion }) => {
    const row = { ...NEO, authVersion };

    const page = withKnownRoles({ items: [row], total: 1 }, new Map([[NEO.userId, { role: "user", authVersion: 4 }]]));

    expect(page.items).toEqual([row]);
  });

  it("строку без версии показывает с известной ролью", () => {
    const page = withKnownRoles(
      { items: [{ ...NEO, authVersion: null }], total: 1 },
      new Map([[NEO.userId, { role: "user", authVersion: 1 }]]),
    );

    expect(page.items).toEqual([{ ...NEO, role: "user", authVersion: 1 }]);
  });
});
