import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";
import type { OdooApp } from "@/api/types";

vi.mock("@/i18n", async () => {
  const words = (await import("@/i18n/modules")).default;
  return { useT: () => words.en, words: () => words.en };
});

import { ModulePicker, type ModuleChoice } from "./ModulePicker";

const app = (name: string, over: Partial<OdooApp> = {}): OdooApp => ({
  name,
  title: name.toUpperCase(),
  enterprise: false,
  ...over,
});
const choice = (over: Partial<ModuleChoice> = {}): ModuleChoice => ({
  apps: [],
  loading: false,
  selected: [],
  max: 200,
  tooMany: false,
  toggle: () => {},
  add: () => {},
  none: () => {},
  request: { modules: [] },
  needEnterprise: [],
  ...over,
});

describe("the module picker follows the edition and the versions", () => {
  it("marks an Enterprise app and says which versions lack an app", () => {
    const html = renderToStaticMarkup(
      <ModulePicker
        choice={choice({
          apps: [app("crm"), app("note", { missing_in: ["18.0"] }), app("helpdesk", { enterprise: true })],
        })}
      />,
    );
    expect(html).toContain("Not in 18.0");
    expect(html).toContain("Enterprise");
    expect(html.match(/Not in/g)).toHaveLength(1);
  });

  it("flags a chosen Enterprise app under Community with the reason", () => {
    const html = renderToStaticMarkup(
      <ModulePicker choice={choice({ selected: ["crm", "helpdesk"], needEnterprise: ["helpdesk"] })} />,
    );
    expect(html).toContain("helpdesk is an Enterprise module and needs an Enterprise instance.");
    expect(html).toContain('data-flagged="true"');
    expect(renderToStaticMarkup(<ModulePicker choice={choice({ selected: ["crm"] })} />)).not.toContain("data-flagged");
  });
});
