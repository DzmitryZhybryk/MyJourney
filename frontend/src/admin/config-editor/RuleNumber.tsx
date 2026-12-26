import { NumberInput, Text } from "@mantine/core";
import { useEffect, useRef, useState } from "react";

import { resolveErrorToken } from "../../api/errors";
import { EditableValue } from "../../components/EditableValue";
import type { FieldError, FieldValidator } from "./fieldErrors";

interface RuleNumberProps {
  label: string;
  value: number;
  /** Omitted for a plain count. */
  unit?: string;
  /** Whole numbers only (pixels, minutes); sizes in megabytes allow one decimal. */
  isInteger: boolean;
  isChanged: boolean;
  /** The page decides which values can be saved; the field only shows the answer. */
  validate: FieldValidator;
  onChange: (value: number) => void;
  /** The draft keeps the last valid value, so the page must not save while the field shows something else. */
  onValidityChange: (isValid: boolean) => void;
}

/**
 * A number edited in place: the value turns into a field of the same size. Every valid keystroke goes
 * to the draft at once, so Save is reachable without leaving the field; Enter or leaving it closes the
 * field, Escape restores the value it opened with. Nothing is sent until the whole config is saved.
 */
export function RuleNumber({
  label,
  value,
  unit,
  isInteger,
  isChanged,
  validate,
  onChange,
  onValidityChange,
}: RuleNumberProps) {
  const [isEditing, setIsEditing] = useState(false);
  const [input, setInput] = useState<string | number>(value);
  const [initialValue, setInitialValue] = useState(value);
  const [error, setError] = useState<FieldError | null>(null);
  const inputRef = useRef<HTMLInputElement>(null);
  const valueRef = useRef<HTMLButtonElement>(null);
  const hasEditedRef = useRef(false);
  const shownValue = unit === undefined ? `${value}` : `${value} ${unit}`;

  // The field and the value replace each other, so focus follows whichever is shown; the first
  // render must not steal focus.
  useEffect(() => {
    if (isEditing) {
      hasEditedRef.current = true;
      inputRef.current?.select();
    } else if (hasEditedRef.current) {
      valueRef.current?.focus();
    }
  }, [isEditing]);

  const startEditing = () => {
    setInput(value);
    setInitialValue(value);
    setError(null);
    setIsEditing(true);
  };

  const changeInput = (next: string | number) => {
    setInput(next);
    const parsed = parseNumber(next);
    const nextError = validate(parsed);
    onValidityChange(nextError === null);
    if (nextError === null && parsed !== null) {
      setError(null);
      onChange(parsed);
    }
  };

  const close = () => {
    const closeError = validate(parseNumber(input));
    if (closeError !== null) {
      setError(closeError);
      return;
    }

    setIsEditing(false);
  };

  const cancel = () => {
    onChange(initialValue);
    onValidityChange(true);
    setIsEditing(false);
  };

  if (!isEditing) {
    return (
      <EditableValue
        ref={valueRef}
        onClick={startEditing}
        aria-label={`${label}: ${shownValue}`}
        className={isChanged ? "rule-value rule-value--changed" : "rule-value"}
      >
        {shownValue}
      </EditableValue>
    );
  }

  return (
    <div className="rule-number">
      <NumberInput
        ref={inputRef}
        value={input}
        onChange={changeInput}
        onBlur={close}
        onKeyDown={(event) => {
          if (event.key === "Enter") {
            // Closing moves focus to the value button before the keypress, which would click it and reopen the field.
            event.preventDefault();
            close();
          }
          if (event.key === "Escape") cancel();
        }}
        aria-label={label}
        min={0}
        decimalScale={isInteger ? 0 : 1}
        allowNegative={false}
        hideControls
        rightSection={unit === undefined ? undefined : <span className="rule-number__unit">{unit}</span>}
        classNames={{ input: "rule-number__input" }}
      />
      {error !== null && (
        <Text size="sm" fw={500} c="var(--text-error)" role="alert" mt={4}>
          {resolveErrorToken(error.token, error.params)}
        </Text>
      )}
    </div>
  );
}

/** The field's value as a number, or `null` while it is empty or not a number. */
function parseNumber(input: string | number): number | null {
  const parsed = typeof input === "number" ? input : Number.parseFloat(input);
  return Number.isFinite(parsed) ? parsed : null;
}
