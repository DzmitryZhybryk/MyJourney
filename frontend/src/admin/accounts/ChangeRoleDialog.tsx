import { Button, Group, Modal, Stack, Text } from "@mantine/core";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import * as z from "zod/mini";

import { ApiError, errorCodeToken, resolveErrorToken } from "../../api/errors";
import { updateAccountRoleMutation, type UserRoleEnum } from "../../api/sdk";
import { useRoleLabel } from "./accountLabels";
import { writeAccountRole } from "./accountsCache";
import { ACCOUNT_VERSION_CONFLICT_CODE } from "./accountVersionConflict";

const conflictDetailsSchema = z.object({ role: z.string(), version: z.int() });

/** A role change the admin picked, with the version of the account the row showed at that moment. */
export interface RoleChange {
  userId: string;
  email: string;
  fromRole: string;
  toRole: UserRoleEnum;
  expectedVersion: number;
}

interface ChangeRoleDialogProps {
  opened: boolean;
  /** Kept after closing, so the text does not vanish while the dialog fades out. */
  change: RoleChange | null;
  onClose: () => void;
  /** The account changed after the row was loaded; its row now shows the current role. */
  onConflict: () => void;
}

/**
 * Confirmation before changing an account's role: a role grants rights, one misclick must not.
 *
 * Success and a version conflict both remember the role and version from the answer; the list
 * shows them over its own older rows, so the row is right even while the list still lags behind.
 */
export function ChangeRoleDialog({ opened, change, onClose, onConflict }: ChangeRoleDialogProps) {
  const { t } = useTranslation("admin");
  const roleLabel = useRoleLabel();
  const queryClient = useQueryClient();
  const [errorToken, setErrorToken] = useState<string | null>(null);
  const { mutateAsync, isPending } = useMutation(updateAccountRoleMutation());

  const handleConfirm = async (picked: RoleChange) => {
    setErrorToken(null);
    try {
      const result = await mutateAsync({
        path: { account_id: picked.userId },
        body: { role: picked.toRole, expectedVersion: picked.expectedVersion },
      });
      writeAccountRole(queryClient, picked.userId, { role: result.role, authVersion: result.version });
      onClose();
    } catch (err) {
      if (err instanceof ApiError && err.code === ACCOUNT_VERSION_CONFLICT_CODE) {
        const current = conflictDetailsSchema.safeParse(err.details);
        if (current.success) {
          writeAccountRole(queryClient, picked.userId, {
            role: current.data.role,
            authVersion: current.data.version,
          });
          onConflict();
          return;
        }
      }

      setErrorToken(errorCodeToken(err instanceof ApiError ? err.code : "network"));
    }
  };

  const handleClose = () => {
    if (!isPending) {
      setErrorToken(null);
      onClose();
    }
  };

  return (
    <Modal
      opened={opened}
      onClose={handleClose}
      centered
      radius="lg"
      title={
        // Modal wraps the title in its own <h2>: the content must not be a heading too.
        <Text size="h4" fw={700} style={{ color: "var(--text)" }}>
          {t("accounts.roleChange.title")}
        </Text>
      }
    >
      {change && (
        <Stack gap="md">
          <Text size="sm">
            {t("accounts.roleChange.body", {
              email: change.email,
              from: roleLabel(change.fromRole),
              to: roleLabel(change.toRole),
            })}
          </Text>
          <Text size="sm" c="var(--text-muted)">
            {t("accounts.roleChange.note")}
          </Text>
          {errorToken && (
            <Text size="sm" fw={500} c="var(--text-error)" role="alert">
              {resolveErrorToken(errorToken)}
            </Text>
          )}
          <Group justify="flex-end">
            <Button variant="default" onClick={handleClose} disabled={isPending}>
              {t("accounts.roleChange.cancel")}
            </Button>
            <Button onClick={() => void handleConfirm(change)} loading={isPending}>
              {t("accounts.roleChange.confirm")}
            </Button>
          </Group>
        </Stack>
      )}
    </Modal>
  );
}
