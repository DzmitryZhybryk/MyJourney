import { type UsersConfigSnapshot, zUsersOutboxEventRules } from "../../api/sdk";
import { schemaFieldError } from "../config-editor/fieldErrors";
import type { RuleGroup } from "../config-editor/numberRules";

/** Every editable value in screen order; `id` and `hint` are keys under `usersConfig.rules` and `usersConfig.hints`. */
export const USERS_RULE_GROUPS: readonly RuleGroup<UsersConfigSnapshot>[] = [
  {
    group: "outboxEvent",
    rules: [
      {
        group: "outboxEvent",
        field: "retentionDays",
        id: "eventRetention",
        unit: "days",
        hint: "retention",
        validate: schemaFieldError(zUsersOutboxEventRules.shape.retentionDays),
      },
    ],
  },
];
