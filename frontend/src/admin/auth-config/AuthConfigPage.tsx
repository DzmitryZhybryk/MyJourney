import { useTranslation } from "react-i18next";

import {
  getAuthConfigOptions,
  getAuthConfigQueryKey,
  updateAuthConfigMutation,
  type AdminGetAuthConfigResponse,
} from "../../api/sdk";
import { ConfigPage, type ConfigEditorProps } from "../config-editor/ConfigPage";
import { ConfigSaveBar } from "../config-editor/ConfigSaveBar";
import { countChangedRules } from "../config-editor/numberRules";
import { RuleGroups } from "../config-editor/RuleGroups";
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

      <RuleGroups
        groups={AUTH_RULE_GROUPS}
        textsKey="authConfig"
        saved={config.snapshot}
        draft={draft}
        errorTokens={{ resendCooldown: fieldErrorToken }}
        onDraftChange={changeDraft}
        onValidityChange={trackValidity}
      />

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
