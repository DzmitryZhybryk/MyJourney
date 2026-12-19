import { Menu } from "@mantine/core";
import { useTranslation } from "react-i18next";

import type { UserRoleEnum } from "../../api/sdk";
import { EditableValue } from "../../components/EditableValue";
import { useRoleLabel } from "./accountLabels";

interface AccountRoleCellProps {
  role: string;
  /** Roles the current one may change into, in declaration order; never empty. */
  targetRoles: readonly UserRoleEnum[];
  onPick: (role: UserRoleEnum) => void;
}

/** The role of an account the admin may change; picking a role only opens the confirmation. */
export function AccountRoleCell({ role, targetRoles, onPick }: AccountRoleCellProps) {
  const { t } = useTranslation("admin");
  const roleLabel = useRoleLabel();

  return (
    <Menu position="bottom-start" shadow="md" radius="md">
      <Menu.Target>
        <EditableValue aria-label={t("accounts.roleChange.trigger", { role: roleLabel(role) })}>
          {roleLabel(role)}
        </EditableValue>
      </Menu.Target>
      <Menu.Dropdown>
        <Menu.Label>{t("accounts.roleChange.menuLabel")}</Menu.Label>
        {targetRoles.map((targetRole) => (
          <Menu.Item key={targetRole} onClick={() => onPick(targetRole)}>
            {roleLabel(targetRole)}
          </Menu.Item>
        ))}
      </Menu.Dropdown>
    </Menu>
  );
}
