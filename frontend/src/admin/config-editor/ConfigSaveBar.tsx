import { Button, Group, Text } from "@mantine/core";
import { useTranslation } from "react-i18next";

import { resolveErrorToken } from "../../api/errors";

interface ConfigSaveBarProps {
  changedCount: number;
  isSaving: boolean;
  /** A field shows a value that cannot be saved. */
  isSaveDisabled: boolean;
  /** Why the last save failed, as an error token; `null` when it did not. */
  errorToken: string | null;
  onDiscard: () => void;
  onSave: () => void;
}

/** Shown only while the draft differs from the saved config; the save error sits next to the action. */
export function ConfigSaveBar({
  changedCount,
  isSaving,
  isSaveDisabled,
  errorToken,
  onDiscard,
  onSave,
}: ConfigSaveBarProps) {
  const { t } = useTranslation("admin");

  return (
    <>
      {changedCount > 0 && (
        <section className="config-savebar" aria-label={t("save.region")}>
          <span className="config-savebar__count">{t("save.pending", { count: changedCount })}</span>
          <Group gap="sm">
            <Button variant="default" onClick={onDiscard} disabled={isSaving}>
              {t("save.discard")}
            </Button>
            <Button onClick={onSave} loading={isSaving} disabled={isSaveDisabled}>
              {t("save.submit")}
            </Button>
          </Group>
        </section>
      )}
      {errorToken !== null && (
        <Text size="sm" fw={500} c="var(--text-error)" role="alert" mt="xs" ta="right">
          {resolveErrorToken(errorToken)}
        </Text>
      )}
    </>
  );
}
