/** The tabs of the Accounts page: who is in each. Pending approval and Invited come from their own lists;
 *  Sub-addresses lists the accounts whose address is (or was marked as) a sub-address (sub_address.py), active or
 *  disabled, for review. */
export type AccountTab = "pending" | "active" | "invited" | "disabled" | "sub_addresses";

export const ACCOUNT_TABS: AccountTab[] = ["pending", "active", "invited", "disabled", "sub_addresses"];

/** The tab of an account: Disabled when it is, Active otherwise. */
export const accountTab = (user: { disabled?: boolean }): "active" | "disabled" =>
  user.disabled ? "disabled" : "active";

/** Whether an account is listed under `tab`. */
export const tabOf = (user: { disabled?: boolean; sub_address?: boolean }, tab: AccountTab): boolean =>
  tab === "sub_addresses" ? !!user.sub_address : accountTab(user) === tab;

export function tabCounts(
  users: { disabled?: boolean; sub_address?: boolean }[],
  invitations: unknown[],
  requests: { status: string }[],
): Record<AccountTab, number> {
  return {
    pending: requests.filter((r) => r.status === "pending").length,
    active: users.filter((u) => accountTab(u) === "active").length,
    invited: invitations.length,
    disabled: users.filter((u) => accountTab(u) === "disabled").length,
    sub_addresses: users.filter((u) => u.sub_address).length,
  };
}

/** The tabs shown: Sub-addresses only when there are some (or it is the open one). */
export const shownTabs = (counts: Record<AccountTab, number>, current: AccountTab): AccountTab[] =>
  ACCOUNT_TABS.filter((tab) => tab !== "sub_addresses" || counts.sub_addresses > 0 || current === tab);

/** The tab to open first: Pending approval when someone waits, else Active. */
export const firstTab = (counts: Record<AccountTab, number>): AccountTab => (counts.pending > 0 ? "pending" : "active");

/** Active accounts that must use a second factor (REQUIRE_SECOND_FACTOR) and have none: they can only set one up. */
export const withoutRequiredFactor = <
  T extends { disabled?: boolean; second_factor_required?: boolean; second_factors: string[] },
>(
  users: T[],
): T[] => users.filter((u) => !u.disabled && u.second_factor_required && u.second_factors.length === 0);
