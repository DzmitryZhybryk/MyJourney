import { describe, expect, it } from "vitest";

import { breakStorage } from "../../../test/storage";
import { readControlsPosition, saveControlsPosition } from "./controlsPosition";

describe("controlsPosition", () => {
  it("испорченная запись читается как «не сохранено»", () => {
    localStorage.setItem("journeys-movements-controls-position", "{not json");
    expect(readControlsPosition()).toBeNull();

    localStorage.setItem("journeys-movements-controls-position", JSON.stringify({ left: "a", top: 1 }));
    expect(readControlsPosition()).toBeNull();
  });

  it("недоступный localStorage не ломает карточку: читается как «не сохранено», запись молча пропускается", () => {
    breakStorage("getItem");
    breakStorage("setItem");

    expect(readControlsPosition()).toBeNull();
    expect(() => saveControlsPosition({ left: 1, top: 2 })).not.toThrow();
  });
});
