import { useTranslation } from "react-i18next";

import {
  getUsersConfigOptions,
  getUsersConfigQueryKey,
  updateUsersConfigMutation,
  type AdminGetUsersConfigResponse,
} from "../../api/sdk";
import { ConfigPage, type ConfigEditorProps } from "../config-editor/ConfigPage";
import { ConfigSaveBar } from "../config-editor/ConfigSaveBar";
import { countChangedRules } from "../config-editor/numberRules";
import { RuleGroups } from "../config-editor/RuleGroups";
import { useConfigDraft } from "../config-editor/useConfigDraft";
import { useInvalidFields } from "../config-editor/useInvalidFields";
import { VersionFacts } from "../config-editor/VersionFacts";
import { USERS_RULE_GROUPS } from "./usersConfigRules";

/** Settings of the `users` domain an admin edits; not a person's own preferences. */
export function UsersConfigPage() {
  const { t } = useTranslation("admin");

  return (
    <ConfigPage title={t("sections.usersConfig")} loadError={t("usersConfig.loadError")} query={getUsersConfigOptions()}>
      {(editor) => <UsersConfigEditor {...editor} />}
    </ConfigPage>
  );
}

function UsersConfigEditor({ config, onNotice }: ConfigEditorProps<AdminGetUsersConfigResponse>) {
  const { invalidFields, trackValidity } = useInvalidFields();
  const { draft, changeDraft, discard, save, isSaving, errorToken } = useConfigDraft({
    config,
    onNotice,
    mutation: updateUsersConfigMutation(),
    staleKeys: [getUsersConfigQueryKey()],
  });

  return (
    <>
      <VersionFacts config={config} />

      <RuleGroups
        groups={USERS_RULE_GROUPS}
        textsKey="usersConfig"
        saved={config.snapshot}
        draft={draft}
        onDraftChange={changeDraft}
        onValidityChange={trackValidity}
      />

      <ConfigSaveBar
        changedCount={countChangedRules(USERS_RULE_GROUPS, config.snapshot, draft)}
        isSaving={isSaving}
        isSaveDisabled={invalidFields.size > 0}
        errorToken={errorToken}
        onDiscard={discard}
        onSave={() => void save()}
      />
    </>
  );
}
