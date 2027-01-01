import { useTranslation } from "react-i18next";

import {
  getAuthConfigOptions,
  getAuthConfigQueryKey,
  updateAuthConfigMutation,
  type AdminGetAuthConfigResponse,
} from "../../api/sdk";
import { ConfigPage, type ConfigEditorProps } from "../config-editor/ConfigPage";
import { ConfigSaveBar } from "../config-editor/ConfigSaveBar";
import { countChangedRules, ruleValue, withRuleValue } from "../config-editor/numberRules";
import { RuleRow } from "../config-editor/RuleRow";
import { useConfigDraft } from "../config-editor/useConfigDraft";
import { useInvalidFields } from "../config-editor/useInvalidFields";
import { VersionFacts } from "../config-editor/VersionFacts";
import { AUTH_RULE_GROUPS } from "./authConfigRules";

/** The server's cross-field rule: a pause as long as the code's life leaves the user without a code. */
const COOLDOWN_TOO_LONG_CODE = "auth.resend_cooldown_too_long";

/** Verification code, session and event settings. */
export function AuthConfigPage() {
  const { t } = useTranslation("admin");

  return (
    <ConfigPage title={t("sections.authConfig")} loadError={t("authConfig.loadError")} query={getAuthConfigOptions()}>
      {(editor) => <AuthConfigEditor {...editor} />}
    </ConfigPage>
  );
}

function AuthConfigEditor({ config, onNotice }: ConfigEditorProps<AdminGetAuthConfigResponse>) {
  const { t } = useTranslation("admin");
  const { invalidFields, trackValidity } = useInvalidFields();
  const { draft, changeDraft, discard, save, isSaving, errorToken, fieldErrorToken } = useConfigDraft({
    config,
    onNotice,
    mutation: updateAuthConfigMutation(),
    staleKeys: [getAuthConfigQueryKey()],
    fieldErrorCode: COOLDOWN_TOO_LONG_CODE,
  });

  return (
    <>
      <VersionFacts config={config} />

      {AUTH_RULE_GROUPS.map(({ group, rules }) => {
        const title = t(`authConfig.groups.${group}`);
        return (
          <section key={group} className="config-group" aria-label={title}>
            <h2 className="config-group__title">{title}</h2>
            <dl className="config-facts">
              {rules.map((rule) => (
                <RuleRow
                  key={rule.id}
                  label={t(`authConfig.rules.${rule.id}`)}
                  hint={t(`authConfig.hints.${rule.hint}`)}
                  unit={rule.unit}
                  savedValue={ruleValue(config.snapshot, rule)}
                  value={ruleValue(draft, rule)}
                  validate={rule.validate}
                  errorToken={rule.field === "resendCooldownSeconds" ? fieldErrorToken : null}
                  onChange={(value) => changeDraft((current) => withRuleValue(current, rule, value))}
                  onValidityChange={(isValid) => trackValidity(rule.id, isValid)}
                />
              ))}
            </dl>
          </section>
        );
      })}

      <ConfigSaveBar
        changedCount={countChangedRules(AUTH_RULE_GROUPS, config.snapshot, draft)}
        isSaving={isSaving}
        isSaveDisabled={invalidFields.size > 0}
        errorToken={errorToken}
        onDiscard={discard}
        onSave={() => void save()}
      />
    </>
  );
}
