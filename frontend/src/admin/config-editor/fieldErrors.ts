import type * as z from "zod/mini";

import type { ErrorParams } from "../../api/errors";

/** Why a field's value cannot be saved: an i18n token and the numbers its text needs. */
export interface FieldError {
  token: string;
  params?: ErrorParams;
}

/** Decides whether a field's value can be saved; `value` is `null` while the field is empty or not a number. */
export type FieldValidator = (value: number | null) => FieldError | null;

export const positiveNumberError: FieldValidator = (value) =>
  value !== null && value > 0 ? null : { token: "admin:rules.positiveNumber" };

/**
 * A validator from the generated request schema of one field, so the edit limits live only in the
 * backend: the violated bound comes from the zod issue, not from a copy on the frontend.
 */
export function schemaFieldError(schema: z.ZodMiniType<number>): FieldValidator {
  return (value): FieldError | null => {
    if (value === null) return { token: "admin:rules.wholeNumber" };

    const result = schema.safeParse(value);
    if (result.success) return null;

    const issue = result.error.issues[0];
    if (issue?.code === "too_small") return { token: "admin:rules.atLeast", params: { min: Number(issue.minimum) } };
    if (issue?.code === "too_big") return { token: "admin:rules.atMost", params: { max: Number(issue.maximum) } };
    return { token: "admin:rules.wholeNumber" };
  };
}
