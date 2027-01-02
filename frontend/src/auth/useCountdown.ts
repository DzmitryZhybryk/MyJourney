import { useCallback, useEffect, useState } from "react";

const MS_PER_SECOND = 1000;

type CountdownState = Readonly<{ deadline: number; now: number }>;

export interface Countdown {
  secondsLeft: number;
  start: (seconds: number) => void;
  reset: () => void;
}

/**
 * Whole seconds left until a deadline set by `start`, re-rendering once a second while it runs.
 * Each tick reads the clock instead of decrementing: browsers throttle timers in background tabs.
 */
export function useCountdown(): Countdown {
  const [state, setState] = useState<CountdownState | null>(null);
  const deadline = state?.deadline ?? null;

  useEffect(() => {
    if (deadline === null) {
      return undefined;
    }

    const intervalId = window.setInterval(() => {
      const now = Date.now();
      setState((current) => (current === null ? current : { ...current, now }));
      if (now >= deadline) {
        window.clearInterval(intervalId);
      }
    }, MS_PER_SECOND);
    return () => window.clearInterval(intervalId);
  }, [deadline]);

  const start = useCallback((seconds: number) => {
    const now = Date.now();
    setState({ deadline: now + seconds * MS_PER_SECOND, now });
  }, []);
  const reset = useCallback(() => setState(null), []);

  const secondsLeft = state === null ? 0 : Math.max(0, Math.ceil((state.deadline - state.now) / MS_PER_SECOND));
  return { secondsLeft, start, reset };
}
