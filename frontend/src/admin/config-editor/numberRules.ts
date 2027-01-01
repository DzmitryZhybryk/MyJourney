import type { FieldValidator } from "./fieldErrors";

/** A config of numbers only, in named groups. */
export type NumberConfig = Readonly<Record<string, Readonly<Record<string, number>>>>;

type RuleKey<TSnapshot extends NumberConfig> = {
  [G in keyof TSnapshot & string]: { group: G; field: keyof TSnapshot[G] & string };
}[keyof TSnapshot & string];

export type RuleSpec<TSnapshot extends NumberConfig> = RuleKey<TSnapshot> & {
  /** Key of the label among the page's texts. */
  id: string;
  /** Key under `units`; omitted for a plain count. */
  unit?: "minutes" | "seconds" | "days";
  /** Key of the text that says when a changed value starts to apply. */
  hint: string;
  validate: FieldValidator;
};

export interface RuleGroup<TSnapshot extends NumberConfig> {
  group: keyof TSnapshot & string;
  rules: readonly RuleSpec<TSnapshot>[];
}

export function ruleValue<TSnapshot extends NumberConfig>(snapshot: TSnapshot, rule: RuleKey<TSnapshot>): number {
  return snapshot[rule.group][rule.field];
}

export function withRuleValue<TSnapshot extends NumberConfig>(
  snapshot: TSnapshot,
  rule: RuleKey<TSnapshot>,
  value: number,
): TSnapshot {
  return { ...snapshot, [rule.group]: { ...snapshot[rule.group], [rule.field]: value } };
}

/** How many values the draft changes against the saved config. */
export function countChangedRules<TSnapshot extends NumberConfig>(
  groups: readonly RuleGroup<TSnapshot>[],
  saved: TSnapshot,
  draft: TSnapshot,
): number {
  return groups
    .flatMap((group) => group.rules)
    .filter((rule) => ruleValue(saved, rule) !== ruleValue(draft, rule)).length;
}
