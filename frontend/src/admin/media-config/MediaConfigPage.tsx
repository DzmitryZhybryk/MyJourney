import { Chip, Group } from "@mantine/core";
import { useQuery } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";

import {
  getMediaConfigOptions,
  getMediaConfigQueryKey,
  getUploadRulesOptions,
  getUploadRulesQueryKey,
  updateMediaConfigMutation,
  type AdminGetMediaConfigResponse,
  type GetUploadRulesResponse,
  type MediaConfigSnapshot,
  type SideAxisEnum,
} from "../../api/sdk";
import { ConfigPage, type ConfigEditorProps } from "../config-editor/ConfigPage";
import { ConfigSaveBar } from "../config-editor/ConfigSaveBar";
import { positiveNumberError } from "../config-editor/fieldErrors";
import { RuleNumber } from "../config-editor/RuleNumber";
import { useConfigDraft } from "../config-editor/useConfigDraft";
import { useInvalidFields } from "../config-editor/useInvalidFields";
import { VersionFacts } from "../config-editor/VersionFacts";
import {
  bytesToMegabytes,
  countChangedRules,
  FORMAT_LABELS,
  IMAGE_FORMATS,
  isRuleChanged,
  megabytesToBytes,
  VIDEO_FORMATS,
  type KindRules,
  type MediaFormat,
} from "./mediaConfigRules";
import "./media-config.css";

type KindKey = keyof MediaConfigSnapshot;

/** Upload rules of every file kind. */
export function MediaConfigPage() {
  const { t } = useTranslation("admin");
  // Only for the side axis: which side `minSide` is compared with is fixed in backend code.
  const uploadRules = useQuery(getUploadRulesOptions());

  return (
    <ConfigPage title={t("sections.mediaConfig")} loadError={t("loadError")} query={getMediaConfigOptions()}>
      {(editor) => <MediaConfigEditor {...editor} uploadRules={uploadRules.data} />}
    </ConfigPage>
  );
}

interface MediaConfigEditorProps extends ConfigEditorProps<AdminGetMediaConfigResponse> {
  uploadRules: GetUploadRulesResponse | undefined;
}

function MediaConfigEditor({ config, uploadRules, onNotice }: MediaConfigEditorProps) {
  const { t } = useTranslation("admin");
  const { invalidFields, trackValidity } = useInvalidFields();
  const { draft, changeDraft, discard, save, isSaving, errorToken } = useConfigDraft({
    config,
    onNotice,
    mutation: updateMediaConfigMutation(),
    staleKeys: [getMediaConfigQueryKey(), getUploadRulesQueryKey()],
  });

  const updateKind = <K extends KindKey>(kind: K, rules: MediaConfigSnapshot[K]) => {
    changeDraft((current) => ({ ...current, [kind]: rules }));
  };

  return (
    <>
      <VersionFacts config={config} />

      <KindSection
        title={t("kinds.avatar")}
        saved={config.snapshot.avatar}
        draft={draft.avatar}
        formats={IMAGE_FORMATS}
        sideAxis={uploadRules?.avatar.minSideAxis}
        onValidityChange={(field, isValid) => trackValidity(`avatar.${field}`, isValid)}
        onChange={(rules) => updateKind("avatar", rules as MediaConfigSnapshot["avatar"])}
      />
      <KindSection
        title={t("kinds.journeyPhoto")}
        saved={config.snapshot.journeyPhoto}
        draft={draft.journeyPhoto}
        formats={IMAGE_FORMATS}
        sideAxis={uploadRules?.journeyPhoto.minSideAxis}
        onValidityChange={(field, isValid) => trackValidity(`journeyPhoto.${field}`, isValid)}
        onChange={(rules) => updateKind("journeyPhoto", rules as MediaConfigSnapshot["journeyPhoto"])}
      />
      <KindSection
        title={t("kinds.journeyVideo")}
        saved={config.snapshot.journeyVideo}
        draft={draft.journeyVideo}
        formats={VIDEO_FORMATS}
        sideAxis={undefined}
        onValidityChange={(field, isValid) => trackValidity(`journeyVideo.${field}`, isValid)}
        onChange={(rules) => updateKind("journeyVideo", rules as MediaConfigSnapshot["journeyVideo"])}
      />

      <ConfigSaveBar
        changedCount={countChangedRules(config.snapshot, draft)}
        isSaving={isSaving}
        isSaveDisabled={invalidFields.size > 0}
        errorToken={errorToken}
        onDiscard={discard}
        onSave={() => void save()}
      />
    </>
  );
}

interface KindSectionProps {
  title: string;
  saved: KindRules;
  draft: KindRules;
  formats: readonly MediaFormat[];
  sideAxis: SideAxisEnum | undefined;
  onChange: (rules: KindRules) => void;
  onValidityChange: (field: "maxSizeBytes" | "minSide", isValid: boolean) => void;
}

function KindSection({ title, saved, draft, formats, sideAxis, onChange, onValidityChange }: KindSectionProps) {
  const { t } = useTranslation("admin");
  const sizeLabel = t("rules.maxSize");
  const sideLabel = t(sideAxis === undefined ? "rules.minSide.any" : `rules.minSide.${sideAxis}`);

  const changeFormats = (selected: string[]) => {
    // At least one format must stay allowed: the server rejects an empty list.
    if (selected.length === 0) return;
    const allowed = formats.filter((format) => selected.includes(format));
    onChange({ ...draft, formats: allowed } as KindRules);
  };

  return (
    <section className="config-group" aria-label={title}>
      <h2 className="config-group__title">{title}</h2>
      <dl className="config-facts">
        <div className="config-fact">
          <dt className="config-fact__term">{sizeLabel}</dt>
          <dd className="config-fact__value">
            <RuleNumber
              label={sizeLabel}
              value={bytesToMegabytes(draft.maxSizeBytes)}
              unit={t("units.megabytes")}
              isInteger={false}
              isChanged={isRuleChanged(saved, draft, "maxSizeBytes")}
              validate={positiveNumberError}
              onChange={(megabytes) => onChange({ ...draft, maxSizeBytes: megabytesToBytes(megabytes) })}
              onValidityChange={(isValid) => onValidityChange("maxSizeBytes", isValid)}
            />
          </dd>
        </div>
        <div className="config-fact">
          <dt className="config-fact__term">{t("rules.formats")}</dt>
          <dd className="config-fact__value">
            <Chip.Group multiple value={[...draft.formats]} onChange={changeFormats}>
              <Group
                gap={6}
                className={
                  isRuleChanged(saved, draft, "formats") ? "rule-formats rule-formats--changed" : "rule-formats"
                }
              >
                {formats.map((format) => (
                  <Chip key={format} value={format} size="xs" variant="outline">
                    {FORMAT_LABELS[format]}
                  </Chip>
                ))}
              </Group>
            </Chip.Group>
          </dd>
        </div>
        {"minSide" in draft && (
          <div className="config-fact">
            <dt className="config-fact__term">{sideLabel}</dt>
            <dd className="config-fact__value">
              <RuleNumber
                label={sideLabel}
                value={draft.minSide}
                unit={t("units.pixels")}
                isInteger
                isChanged={isRuleChanged(saved, draft, "minSide")}
                validate={positiveNumberError}
                onChange={(minSide) => onChange({ ...draft, minSide })}
                onValidityChange={(isValid) => onValidityChange("minSide", isValid)}
              />
            </dd>
          </div>
        )}
      </dl>
    </section>
  );
}
