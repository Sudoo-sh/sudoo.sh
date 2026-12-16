import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

import type { RoleInfo } from "@/api/types";

vi.mock("@/i18n", () => ({ useT: () => ({}) }));

import { RoleSelect } from "./RoleSelect";

const role = (name: RoleInfo["name"], label: string): RoleInfo => ({ name, label, description: "", permissions: [] });
const ROLES = [role("admin", "Administrator"), role("viewer", "Viewer"), role("client", "Client")];
const LABELS = { admin: "مسؤول", viewer: "مشاهد", client: "عميل" } as Record<string, string>;

describe("RoleSelect (the role an approved access request is invited with)", () => {
  it("offers every role, the client role included", () => {
    const html = renderToStaticMarkup(
      <RoleSelect roles={ROLES} value="" onValueChange={() => {}} placeholder="Choose a role" label="Role" />,
    );
    for (const label of ["Administrator", "Viewer", "Client"]) expect(html).toContain(label);
  });

  it("starts with no role chosen: never Viewer by itself", () => {
    const html = renderToStaticMarkup(
      <RoleSelect roles={ROLES} value="" onValueChange={() => {}} placeholder="Choose a role" label="Role" />,
    );
    expect(html).toContain("Choose a role");
  });

  it("shows the roles in the page's language", () => {
    const html = renderToStaticMarkup(
      <RoleSelect roles={ROLES} labels={LABELS} value="client" onValueChange={() => {}} label="الدور" />,
    );
    expect(html).toContain("عميل");
    expect(html).toContain("مشاهد");
  });
});
