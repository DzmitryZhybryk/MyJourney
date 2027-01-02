import { Text } from "@mantine/core";
import { useTranslation } from "react-i18next";

import { resolveErrorToken } from "../../api/errors";
import type { FieldValidator } from "./fieldErrors";
import { RuleNumber } from "./RuleNumber";

interface RuleRowProps {
  label: string;
  /** When a changed value starts to apply; shown only while the value is changed. */
  hint: string;
  /** Key under `units`; omitted for a plain count. */
  unit?: string;
  savedValue: number;
  value: number;
  validate: FieldValidator;
  /** A server error about this value, as an error token. */
  errorToken?: string | null;
  onChange: (value: number) => void;
  onValidityChange: (isValid: boolean) => void;
}

/** One whole number of a config: its name, the value edited in place and what belongs under it. */
export function RuleRow({
  label,
  hint,
  unit,
  savedValue,
  value,
  validate,
  errorToken = null,
  onChange,
  onValidityChange,
}: RuleRowProps) {
  const { t } = useTranslation("admin");
  const isChanged = value !== savedValue;

  return (
    <div className="config-fact">
      <dt className="config-fact__term">{label}</dt>
      <dd className="config-fact__value">
        <RuleNumber
          label={label}
          value={value}
          unit={unit === undefined ? undefined : t(`units.${unit}`)}
          isInteger
          isChanged={isChanged}
          validate={validate}
          onChange={onChange}
          onValidityChange={onValidityChange}
        />
        {isChanged && <span className="rule-hint">{hint}</span>}
        {errorToken !== null && (
          <Text size="sm" fw={500} c="var(--text-error)" role="alert" mt={4}>
            {resolveErrorToken(errorToken)}
          </Text>
        )}
      </dd>
    </div>
  );
}
