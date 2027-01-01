import { useTranslation } from "react-i18next";

import { AccountLabel } from "../AccountLabel";
import { useAccountsByIds } from "../useAccountsByIds";

/** The stored version a config screen edits; every admin config response carries these fields. */
export interface ConfigVersion {
  version: number;
  createdAt: string;
  createdBy: string | null;
}

interface VersionFactsProps {
  config: ConfigVersion;
}

/** Which version is on screen, when and by whom it was saved; a deploy-written version has no author. */
export function VersionFacts({ config }: VersionFactsProps) {
  const { t, i18n } = useTranslation("admin");
  const findAccount = useAccountsByIds(config.createdBy === null ? [] : [config.createdBy]);
  const savedAt = new Intl.DateTimeFormat(i18n.language, { dateStyle: "long", timeStyle: "short" }).format(
    new Date(config.createdAt),
  );

  return (
    <dl className="config-facts">
      <div className="config-fact">
        <dt className="config-fact__term">{t("version.number")}</dt>
        <dd className="config-fact__value">{config.version}</dd>
      </div>
      <div className="config-fact">
        <dt className="config-fact__term">{t("version.savedAt")}</dt>
        <dd className="config-fact__value">{savedAt}</dd>
      </div>
      <div className="config-fact">
        <dt className="config-fact__term">{t("version.savedBy")}</dt>
        <dd className="config-fact__value">
          {config.createdBy === null ? (
            t("version.initial")
          ) : (
            <AccountLabel accountId={config.createdBy} account={findAccount(config.createdBy)} />
          )}
        </dd>
      </div>
    </dl>
  );
}
