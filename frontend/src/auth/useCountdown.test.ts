import { act, renderHook } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { useCountdown } from "./useCountdown";

describe("useCountdown", () => {
  beforeEach(() => {
    vi.useFakeTimers({ toFake: ["setInterval", "clearInterval", "Date"] });
  });

  afterEach(() => {
    vi.useRealTimers();
  });

  it("до старта показывает ноль", () => {
    const { result } = renderHook(() => useCountdown());

    expect(result.current.secondsLeft).toBe(0);
  });

  it("каждую секунду уменьшает остаток и останавливается на нуле", () => {
    const { result } = renderHook(() => useCountdown());

    act(() => result.current.start(3));
    expect(result.current.secondsLeft).toBe(3);

    act(() => vi.advanceTimersByTime(1000));
    expect(result.current.secondsLeft).toBe(2);

    act(() => vi.advanceTimersByTime(5000));
    expect(result.current.secondsLeft).toBe(0);
  });

  it("дробный остаток округляет вверх: полсекунды до конца — ещё не ноль", () => {
    const { result } = renderHook(() => useCountdown());
    act(() => result.current.start(60));

    act(() => vi.setSystemTime(Date.now() + 500));
    act(() => vi.advanceTimersByTime(59_000));

    expect(result.current.secondsLeft).toBe(1);
  });

  it("после простоя фоновой вкладки показывает настоящий остаток, а не вычитает по секунде", () => {
    const { result } = renderHook(() => useCountdown());
    act(() => result.current.start(60));

    act(() => vi.setSystemTime(Date.now() + 30_000));
    act(() => vi.advanceTimersByTime(1000));

    expect(result.current.secondsLeft).toBe(29);
  });

  it("повторный start перезапускает отсчёт с нового числа", () => {
    const { result } = renderHook(() => useCountdown());
    act(() => result.current.start(60));
    act(() => vi.advanceTimersByTime(50_000));

    act(() => result.current.start(40));

    expect(result.current.secondsLeft).toBe(40);
  });

  it("reset обнуляет идущий отсчёт", () => {
    const { result } = renderHook(() => useCountdown());
    act(() => result.current.start(60));

    act(() => result.current.reset());

    expect(result.current.secondsLeft).toBe(0);
  });
});
