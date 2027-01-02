import { describe, expect, it } from "vitest";

import { breakStorage } from "../../test/storage";
import { isLegendCollapsed, setLegendCollapsed } from "./legendStorage";

const KEY = "journeys-legend-collapsed";

describe("legendStorage", () => {
  it("любое значение кроме \"1\" считается развёрнутым", () => {
    localStorage.setItem(KEY, "0");
    expect(isLegendCollapsed()).toBe(false);
  });

  it("недоступный localStorage при чтении → false (без исключения)", () => {
    breakStorage("getItem");
    expect(isLegendCollapsed()).toBe(false);
  });

  it("недоступный localStorage при записи → тихо проглатываем", () => {
    breakStorage("setItem");
    expect(() => setLegendCollapsed(true)).not.toThrow();
  });
});
