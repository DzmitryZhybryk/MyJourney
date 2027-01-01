import {
  type AuthConfigSnapshot,
  zEmailVerificationRules,
  zOutboxEventRules,
  zRefreshTokenRules,
} from "../../api/sdk";
import { type FieldValidator, schemaFieldError } from "../config-editor/fieldErrors";

export type GroupKey = keyof AuthConfigSnapshot;

type RuleKey = {
  [G in GroupKey]: { group: G; field: keyof AuthConfigSnapshot[G] & string };
}[GroupKey];

export type RuleSpec = RuleKey & {
  /** Key of the label under `authConfig.rules`. */
  id: string;
  /** Key under `units`; omitted for a plain count. */
  unit?: "minutes" | "seconds" | "days";
  /** Key under `authConfig.hints`: when a changed value starts to apply. */
  hint: string;
  validate: FieldValidator;
};

export interface RuleGroup {
  group: GroupKey;
  rules: readonly RuleSpec[];
}

/** Every editable value in screen order, one group per part of the config. */
export const RULE_GROUPS: readonly RuleGroup[] = [
  {
    group: "emailVerification",
    rules: [
      {
        group: "emailVerification",
        field: "ttlMinutes",
        id: "codeTtl",
        unit: "minutes",
        hint: "codeTtl",
        validate: schemaFieldError(zEmailVerificationRules.shape.ttlMinutes),
      },
      {
        group: "emailVerification",
        field: "maxAttempts",
        id: "maxAttempts",
        hint: "maxAttempts",
        validate: schemaFieldError(zEmailVerificationRules.shape.maxAttempts),
      },
      {
        group: "emailVerification",
        field: "resendCooldownSeconds",
        id: "resendCooldown",
        unit: "seconds",
        hint: "resendCooldown",
        validate: schemaFieldError(zEmailVerificationRules.shape.resendCooldownSeconds),
      },
      {
        group: "emailVerification",
        field: "retentionDays",
        id: "codeRetention",
        unit: "days",
        hint: "retention",
        validate: schemaFieldError(zEmailVerificationRules.shape.retentionDays),
      },
    ],
  },
  {
    group: "refreshToken",
    rules: [
      {
        group: "refreshToken",
        field: "ttlDays",
        id: "sessionTtl",
        unit: "days",
        hint: "sessionTtl",
        validate: schemaFieldError(zRefreshTokenRules.shape.ttlDays),
      },
      {
        group: "refreshToken",
        field: "retentionDays",
        id: "sessionRetention",
        unit: "days",
        hint: "retention",
        validate: schemaFieldError(zRefreshTokenRules.shape.retentionDays),
      },
      {
        group: "refreshToken",
        field: "reuseWindowSeconds",
        id: "reuseWindow",
        unit: "seconds",
        hint: "reuseWindow",
        validate: schemaFieldError(zRefreshTokenRules.shape.reuseWindowSeconds),
      },
    ],
  },
  {
    group: "outboxEvent",
    rules: [
      {
        group: "outboxEvent",
        field: "retentionDays",
        id: "eventRetention",
        unit: "days",
        hint: "retention",
        validate: schemaFieldError(zOutboxEventRules.shape.retentionDays),
      },
    ],
  },
];

export function ruleValue(snapshot: AuthConfigSnapshot, rule: RuleKey): number {
  const group: Readonly<Record<string, number>> = snapshot[rule.group];
  return group[rule.field];
}

export function withRuleValue(snapshot: AuthConfigSnapshot, rule: RuleKey, value: number): AuthConfigSnapshot {
  return { ...snapshot, [rule.group]: { ...snapshot[rule.group], [rule.field]: value } };
}

/** How many values the draft changes against the saved config. */
export function countChangedRules(saved: AuthConfigSnapshot, draft: AuthConfigSnapshot): number {
  return RULE_GROUPS.flatMap((group) => group.rules).filter(
    (rule) => ruleValue(saved, rule) !== ruleValue(draft, rule),
  ).length;
}
