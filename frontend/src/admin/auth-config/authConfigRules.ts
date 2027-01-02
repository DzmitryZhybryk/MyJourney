import {
  type AuthConfigSnapshot,
  zEmailVerificationRules,
  zOutboxEventRules,
  zRefreshTokenRules,
} from "../../api/sdk";
import { schemaFieldError } from "../config-editor/fieldErrors";
import type { RuleGroup } from "../config-editor/numberRules";

/** Every editable value in screen order; `id` and `hint` are keys under `authConfig.rules` and `authConfig.hints`. */
export const AUTH_RULE_GROUPS: readonly RuleGroup<AuthConfigSnapshot>[] = [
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
