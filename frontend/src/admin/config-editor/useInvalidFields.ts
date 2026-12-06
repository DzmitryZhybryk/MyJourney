import { useCallback, useState } from "react";

/**
 * Fields whose input cannot be saved right now, by a key the page chooses. The draft keeps the last
 * valid value of such a field, so the page blocks Save while the set is not empty.
 */
export function useInvalidFields(): {
  invalidFields: ReadonlySet<string>;
  trackValidity: (field: string, isValid: boolean) => void;
} {
  const [invalidFields, setInvalidFields] = useState<ReadonlySet<string>>(new Set());

  const trackValidity = useCallback((field: string, isValid: boolean) => {
    setInvalidFields((current) => {
      if (isValid === !current.has(field)) return current;
      const next = new Set(current);
      if (isValid) next.delete(field);
      else next.add(field);
      return next;
    });
  }, []);

  return { invalidFields, trackValidity };
}
