import { useEffect, useRef } from "react";
import * as z from "zod/mini";

import { subscribeToPersonalSignals } from "./connection";

export interface SignalHandlers<T> {
  readonly onSignal: (signal: T) => void;
  readonly onSubscribed?: (context: { readonly isResubscribe: boolean }) => void;
  readonly onInterrupted?: () => void;
}

/**
 * Listens for one signal type on the current account's signals channel. A message that does not match
 * `schema` belongs to another listener and is skipped.
 *
 * The account comes from the connection layer, not from `useAuth`: the `AuthProvider` body that mounts
 * listeners sits outside its own context.
 */
export function useSignal<S extends z.ZodMiniType>(schema: S, handlers: SignalHandlers<z.infer<S>>): void {
  const handlersRef = useRef(handlers);
  useEffect(() => {
    handlersRef.current = handlers;
  });

  useEffect(
    () =>
      subscribeToPersonalSignals({
        onPublication: (data) => {
          const parsed = z.safeParse(schema, data);
          if (parsed.success) {
            handlersRef.current.onSignal(parsed.data);
          }
        },
        onSubscribed: (context) => handlersRef.current.onSubscribed?.(context),
        onInterrupted: () => handlersRef.current.onInterrupted?.(),
      }),
    [schema],
  );
}
