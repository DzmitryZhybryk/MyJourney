import { Loader, Text } from "@mantine/core";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useTranslation } from "react-i18next";

import { ApiError, errorCodeToken, resolveErrorToken } from "../../api/errors";
import {
  getAuthConfigOptions,
  getAuthConfigQueryKey,
  updateAuthConfigMutation,
  type AdminGetAuthConfigResponse,
  type AuthConfigSnapshot,
} from "../../api/sdk";
import { ConfigSaveBar } from "../config-editor/ConfigSaveBar";
import { CONFIG_VERSION_CONFLICT_CODE } from "../config-editor/configVersionConflict";
import { RuleNumber } from "../config-editor/RuleNumber";
import { useInvalidFields } from "../config-editor/useInvalidFields";
import { VersionFacts } from "../config-editor/VersionFacts";
import { countChangedRules, RULE_GROUPS, ruleValue, withRuleValue, type RuleSpec } from "./authConfigRules";
import "../config-editor/config-editor.css";

/** The server's cross-field rule: a pause as long as the code's life leaves the user without a code. */
const COOLDOWN_TOO_LONG_CODE = "auth.resend_cooldown_too_long";

/**
 * Verification code, session and event settings, edited as one draft and saved as one new config version.
 * Someone else's save in between makes the server answer 409: the newer version is loaded and the
 * draft is dropped, with a message saying so.
 */
export function AuthConfigPage() {
  const { t } = useTranslation("admin");
  // No background refetch: a newer version would remount the editor and drop the draft silently.
  const config = useQuery({ ...getAuthConfigOptions(), staleTime: Infinity });
  const [noticeToken, setNoticeToken] = useState<string | null>(null);

  return (
    <section className="config-card" aria-labelledby="auth-config-title">
      <h1 id="auth-config-title" className="config-title">
        {t("sections.authConfig")}
      </h1>
      {noticeToken !== null && (
        <Text size="sm" fw={500} c="var(--text-error)" role="alert" mt="sm">
          {resolveErrorToken(noticeToken)}
        </Text>
      )}
      {config.isSuccess && (
        // A new version remounts the editor, so its draft starts from what is saved now.
        <AuthConfigEditor key={config.data.version} config={config.data} onNotice={setNoticeToken} />
      )}
      {config.isError && (
        <Text size="sm" fw={500} c="var(--text-error)" role="alert" mt="md">
          {t("authConfig.loadError")}
        </Text>
      )}
      {config.isPending && <Loader className="config-card__loader" />}
    </section>
  );
}

interface AuthConfigEditorProps {
  config: AdminGetAuthConfigResponse;
  onNotice: (token: string | null) => void;
}

function AuthConfigEditor({ config, onNotice }: AuthConfigEditorProps) {
  const { t } = useTranslation("admin");
  const queryClient = useQueryClient();
  const [draft, setDraft] = useState<AuthConfigSnapshot>(config.snapshot);
  const [errorToken, setErrorToken] = useState<string | null>(null);
  const [cooldownErrorToken, setCooldownErrorToken] = useState<string | null>(null);
  const { invalidFields, trackValidity } = useInvalidFields();
  const update = useMutation(updateAuthConfigMutation());
  const changedCount = countChangedRules(config.snapshot, draft);

  const changeRule = (rule: RuleSpec, value: number) => {
    setCooldownErrorToken(null);
    setDraft((current) => withRuleValue(current, rule, value));
  };

  const discard = () => {
    setCooldownErrorToken(null);
    setDraft(config.snapshot);
  };

  const save = async () => {
    setErrorToken(null);
    setCooldownErrorToken(null);
    onNotice(null);
    try {
      await update.mutateAsync({ body: { editedVersion: config.version, snapshot: draft } });
      await queryClient.invalidateQueries({ queryKey: getAuthConfigQueryKey() });
    } catch (error) {
      if (error instanceof ApiError && error.code === CONFIG_VERSION_CONFLICT_CODE) {
        onNotice(errorCodeToken(CONFIG_VERSION_CONFLICT_CODE));
        await queryClient.invalidateQueries({ queryKey: getAuthConfigQueryKey() });
        return;
      }

      if (error instanceof ApiError && error.code === COOLDOWN_TOO_LONG_CODE) {
        setCooldownErrorToken(errorCodeToken(COOLDOWN_TOO_LONG_CODE));
        return;
      }

      setErrorToken(error instanceof ApiError ? errorCodeToken(error.code) : errorCodeToken("network"));
    }
  };

  return (
    <>
      <VersionFacts config={config} />

      {RULE_GROUPS.map((ruleGroup) => {
        const title = t(`authConfig.groups.${ruleGroup.group}`);
        return (
          <section key={ruleGroup.group} className="config-group" aria-label={title}>
            <h2 className="config-group__title">{title}</h2>
            <dl className="config-facts">
              {ruleGroup.rules.map((rule) => (
                <RuleRow
                  key={rule.id}
                  rule={rule}
                  savedValue={ruleValue(config.snapshot, rule)}
                  value={ruleValue(draft, rule)}
                  errorToken={rule.field === "resendCooldownSeconds" ? cooldownErrorToken : null}
                  onChange={(value) => changeRule(rule, value)}
                  onValidityChange={(isValid) => trackValidity(rule.id, isValid)}
                />
              ))}
            </dl>
          </section>
        );
      })}

      <ConfigSaveBar
        changedCount={changedCount}
        isSaving={update.isPending}
        isSaveDisabled={invalidFields.size > 0}
        errorToken={errorToken}
        onDiscard={discard}
        onSave={() => void save()}
      />
    </>
  );
}

interface RuleRowProps {
  rule: RuleSpec;
  savedValue: number;
  value: number;
  /** A server error about this value, as an error token. */
  errorToken: string | null;
  onChange: (value: number) => void;
  onValidityChange: (isValid: boolean) => void;
}

/** One value: the hint says when a change starts to apply, so it shows only while the value is changed. */
function RuleRow({ rule, savedValue, value, errorToken, onChange, onValidityChange }: RuleRowProps) {
  const { t } = useTranslation("admin");
  const label = t(`authConfig.rules.${rule.id}`);
  const isChanged = value !== savedValue;

  return (
    <div className="config-fact">
      <dt className="config-fact__term">{label}</dt>
      <dd className="config-fact__value">
        <RuleNumber
          label={label}
          value={value}
          unit={rule.unit === undefined ? undefined : t(`units.${rule.unit}`)}
          isInteger
          isChanged={isChanged}
          validate={rule.validate}
          onChange={onChange}
          onValidityChange={onValidityChange}
        />
        {isChanged && <span className="rule-hint">{t(`authConfig.hints.${rule.hint}`)}</span>}
        {errorToken !== null && (
          <Text size="sm" fw={500} c="var(--text-error)" role="alert" mt={4}>
            {resolveErrorToken(errorToken)}
          </Text>
        )}
      </dd>
    </div>
  );
}
