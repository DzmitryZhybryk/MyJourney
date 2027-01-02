import { useTranslation } from "react-i18next";

import { type NumberConfig, type RuleGroup, ruleValue, withRuleValue } from "./numberRules";
import { RuleRow } from "./RuleRow";

interface RuleGroupsProps<TSnapshot extends NumberConfig> {
  groups: readonly RuleGroup<TSnapshot>[];
  /** Key of the page's texts: `groups`, `rules` and `hints` under it name what is shown here. */
  textsKey: string;
  saved: TSnapshot;
  draft: TSnapshot;
  /** Server errors about single values, as error tokens by rule id. */
  errorTokens?: Readonly<Record<string, string | null>>;
  onDraftChange: (change: (current: TSnapshot) => TSnapshot) => void;
  onValidityChange: (ruleId: string, isValid: boolean) => void;
}

/** Every value of a number-only config: one titled section per group, one row per value. */
export function RuleGroups<TSnapshot extends NumberConfig>({
  groups,
  textsKey,
  saved,
  draft,
  errorTokens = {},
  onDraftChange,
  onValidityChange,
}: RuleGroupsProps<TSnapshot>) {
  const { t } = useTranslation("admin");

  return groups.map(({ group, rules }) => {
    const titleKey: string = `${textsKey}.groups.${group}`;
    const title = t(titleKey);
    return (
      <section key={group} className="config-group" aria-label={title}>
        <h2 className="config-group__title">{title}</h2>
        <dl className="config-facts">
          {rules.map((rule) => (
            <RuleRow
              key={rule.id}
              label={t(`${textsKey}.rules.${rule.id}`)}
              hint={t(`${textsKey}.hints.${rule.hint}`)}
              unit={rule.unit}
              savedValue={ruleValue(saved, rule)}
              value={ruleValue(draft, rule)}
              validate={rule.validate}
              errorToken={errorTokens[rule.id]}
              onChange={(value) => onDraftChange((current) => withRuleValue(current, rule, value))}
              onValidityChange={(isValid) => onValidityChange(rule.id, isValid)}
            />
          ))}
        </dl>
      </section>
    );
  });
}
