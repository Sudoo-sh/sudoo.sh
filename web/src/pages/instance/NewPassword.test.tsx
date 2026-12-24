import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";
import type { Instance } from "@/api/types";

vi.mock("@tanstack/react-query", () => ({ useQuery: () => ({ data: undefined }), useQueryClient: () => ({}) }));
vi.mock("@/api/queries", () => ({
  keys: { job: (id: string) => ["job", id] },
  useAccount: () => ({ data: { role: "admin" } }),
  useCredentials: () => ({ data: { login: "Administrator", ports: {}, admin_password_state: "uncertain" } }),
}));
vi.mock("@/components/app/overlay", () => ({ Modal: () => null, useToast: () => () => {} }));
vi.mock("@/i18n", () => ({ useT: (dict: { en: unknown }) => dict.en, getLocale: () => "en" }));

import credential from "@/i18n/credential";
import { AccessTab } from "./AccessTab";

const draw = (odoo: unknown, name = "ERPNext") =>
  renderToStaticMarkup(
    <AccessTab
      instance={{ name: "books", url: null, odoo, runtime: odoo ? null : { name } } as unknown as Instance}
      openJob={() => {}}
    />,
  );

describe("The administrator's password", () => {
  it("can be changed where the panel offers it, and the page stays as it is for Odoo", () => {
    expect(draw(null)).toContain(credential.en.change.button);
    expect(draw({ version: "19.0" })).not.toContain(credential.en.change.button);
  });
  it("names what the instance runs when a change may not have arrived", () => {
    expect(draw(null)).toContain("reached ERPNext");
    expect(draw({ version: "19.0" })).toContain("reached Odoo");
  });
});
