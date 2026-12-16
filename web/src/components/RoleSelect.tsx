// The role an approved access request is invited with (pages/Accounts.tsx). SelectBox reads <option> children only:
// every role is one of them, and nothing is chosen until the administrator picks a role.
import type { RoleInfo } from "@/api/types";
import { SelectBox } from "@/components/app/select";

export function RoleSelect({
  roles,
  labels = {},
  value,
  onValueChange,
  placeholder,
  label,
}: {
  roles: RoleInfo[];
  /** each role's name in the page's language (common.roles); the server's label otherwise */
  labels?: Record<string, string>;
  value: string;
  onValueChange: (role: string) => void;
  placeholder?: string;
  label: string;
}) {
  return (
    <SelectBox value={value} onValueChange={onValueChange} aria-label={label}>
      {placeholder !== undefined && (
        <option value="" disabled>
          {placeholder}
        </option>
      )}
      {roles.map((role) => (
        <option key={role.name} value={role.name}>
          {labels[role.name] ?? role.label}
        </option>
      ))}
    </SelectBox>
  );
}
