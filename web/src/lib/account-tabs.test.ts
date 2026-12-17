import { describe, expect, it } from "vitest";
import { accountTab, firstTab, shownTabs, tabCounts, tabOf, withoutRequiredFactor } from "./account-tabs";

describe("account tabs", () => {
  it("lists sub-addresses, active or disabled, under Sub-addresses", () => {
    const users = [{ sub_address: true }, { sub_address: true, disabled: true }, { sub_address: false }, {}];
    expect(tabCounts(users, [], []).sub_addresses).toBe(2);
    expect(users.filter((u) => tabOf(u, "sub_addresses"))).toEqual(users.slice(0, 2));
    expect(users.filter((u) => tabOf(u, "active"))).toEqual([users[0], users[2], users[3]]);
  });

  it("shows the Sub-addresses tab only when there are some, or it is open", () => {
    const none = { pending: 0, active: 3, invited: 0, disabled: 0, sub_addresses: 0 };
    expect(shownTabs(none, "active")).toEqual(["pending", "active", "invited", "disabled"]);
    expect(shownTabs({ ...none, sub_addresses: 1 }, "active")).toContain("sub_addresses");
    expect(shownTabs(none, "sub_addresses")).toContain("sub_addresses");
  });

  it("puts a disabled account under Disabled and every other under Active", () => {
    expect(accountTab({ disabled: true })).toBe("disabled");
    expect(accountTab({ disabled: false })).toBe("active");
    expect(accountTab({})).toBe("active");
  });

  it("counts each tab, and only pending requests count as waiting", () => {
    const counts = tabCounts(
      [{}, { disabled: true }, { disabled: false }],
      [1, 2],
      [{ status: "pending" }, { status: "rejected" }, { status: "approved" }],
    );
    expect(counts).toEqual({ pending: 1, active: 2, invited: 2, disabled: 1, sub_addresses: 0 });
  });

  it("opens Pending approval only when someone waits", () => {
    expect(firstTab({ pending: 2, active: 5, invited: 0, disabled: 0, sub_addresses: 0 })).toBe("pending");
    expect(firstTab({ pending: 0, active: 5, invited: 1, disabled: 0, sub_addresses: 0 })).toBe("active");
  });

  it("lists active accounts that must have a second factor and have none", () => {
    const users = [
      { name: "a", second_factor_required: true, second_factors: [] },
      { name: "b", second_factor_required: true, second_factors: ["totp"] },
      { name: "c", second_factor_required: false, second_factors: [] },
      { name: "d", second_factor_required: true, second_factors: [], disabled: true },
      { name: "e", second_factors: [] },
    ];
    expect(withoutRequiredFactor(users).map((u) => u.name)).toEqual(["a"]);
  });
});
