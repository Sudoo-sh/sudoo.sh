// The New instance page where an administrator turned ERPNext on (FRAPPE_ENABLED): it is a choice beside Odoo, and
// says before anything is filled in when the server cannot make one. Where it is off, the page does not know it.

// @vitest-environment jsdom
import { beforeAll, describe, expect, it, vi } from "vitest";
import type { FrameworkInfo, ServerProblem } from "@/api/types";
import words from "@/i18n/new-instance";
import { projects } from "@/demo/backend/projects";
import { settings } from "@/demo/backend/state";
import { setLocale } from "@/i18n";
import { renderPage, startDemo } from "@/test/demo-page";
import { CannotNow } from "@/components/NewInstanceParts";
import { NewInstancePage } from "./NewInstance";

const GIB = 1024 ** 3;
let offered = true;
const erpnext = (problem: ServerProblem | null = null): FrameworkInfo => ({
  id: "frappe",
  name: "ERPNext",
  runs_on: "Frappe",
  offered,
  problem,
  versions: ["15", "16"],
  editions: [],
  capabilities: [],
});

beforeAll(() => {
  startDemo();
  const demo = globalThis.fetch;
  vi.stubGlobal("fetch", async (input: RequestInfo | URL, init?: RequestInit) =>
    new URL(String(input), "http://panel.test/").pathname === "/api/v1/frameworks"
      ? Response.json({ data: [erpnext()] })
      : demo(input, init),
  );
});

const text = (html: string) => {
  const page = document.createElement("div");
  page.innerHTML = html;
  return page.textContent ?? "";
};
const draw = async (path = "/new") => text(await renderPage(path, <NewInstancePage />));
const problem = (code: string): ServerProblem => ({
  code,
  detail: "The server's own words.",
  needed_bytes: 4 * GIB,
  free_bytes: GIB,
});
const cannot = async (code: string) =>
  text(await renderPage("/new", <CannotNow framework={erpnext(problem(code))} onRetry={() => {}} />));

describe("ERPNext on the New instance page", () => {
  it.each(["en", "ar"] as const)("is a choice beside Odoo: %s", async (locale) => {
    setLocale(locale, false);
    try {
      const page = await draw();
      expect(page).toContain(words[locale].runs);
      expect(page).toContain(`ERPNext${words[locale].runsApps("Frappe")}`);
    } finally {
      setLocale("en", false);
    }
  });

  it("starts with it from the page of one of its projects, in that project", async () => {
    const id = [...projects.keys()].find((one) => projects.get(one)!.plain)!;
    const demo = globalThis.fetch;
    vi.stubGlobal("fetch", async (input: RequestInfo | URL, init?: RequestInit) => {
      const reply = await demo(input, init);
      if (!/\/projects$/.test(new URL(String(input), "http://panel.test/").pathname)) return reply;
      const body = (await reply.json()) as { data: { id: string }[] };
      const data = body.data.map((one) => (one.id === id ? { ...one, framework: "frappe", odoo: null } : one));
      return Response.json({ ...body, data });
    });
    try {
      const page = await draw(`/new?project=${id}`);
      expect(page).toContain(words.en.appsText);
      expect(page).not.toContain(words.en.runs);
      expect(page).not.toContain(words.en.projectNewName);
    } finally {
      vi.stubGlobal("fetch", demo);
    }
  });

  it("is not there while it is switched off", async () => {
    offered = false;
    try {
      const page = await draw();
      expect(page).not.toMatch(/ERPNext|Frappe/);
      expect(page).not.toContain(words.en.runs);
    } finally {
      offered = true;
    }
  });

  it.each(["en", "ar"] as const)("is where the page starts when Odoo is switched off: %s", async (locale) => {
    const odoo = settings.find((one) => one.key === "odoo_enabled")!;
    odoo.value = false;
    setLocale(locale, false);
    try {
      const page = await draw();
      expect(page).toContain(words[locale].appsText);
      expect(page).not.toContain(words[locale].runs); // nothing to choose
      expect(page).not.toContain(words[locale].fromRepositoryText); // the form for Odoo
    } finally {
      odoo.value = true;
      setLocale("en", false);
    }
  });

  it.each([
    ["server_version", "software is too old"],
    ["build_tool", "cannot build instances now"],
    ["memory", "4.0 GB are needed, 1.0 GB are free"],
    ["disk", "4.0 GB are needed, 1.0 GB are free"],
    ["another", "The server's own words."],
  ])("says why the server cannot make one: %s", async (code, said) => {
    const shown = await cannot(code);
    expect(shown).toContain(words.en.cannotNow("ERPNext"));
    expect(shown.replace(/[\u2066-\u2069]/g, "")).toContain(said);
    expect(shown).toContain(words.en.tryAgain);
  });

  it.each(["en", "ar"] as const)("has its own words for each, without a tool of the server: %s", async (locale) => {
    setLocale(locale, false);
    try {
      const codes = Object.keys(words[locale].serverProblem);
      expect(codes.sort()).toEqual(["build_tool", "disk", "memory", "server_version"]);
      for (const code of codes) {
        const shown = await cannot(code);
        expect(shown).not.toContain("The server's own words.");
        expect(shown).not.toMatch(/docker|buildx|container|github|حاوي|دوكر/i);
        const setting = { memory: "FRAPPE_BUILD_MEMORY", disk: "FRAPPE_BUILD_DISK_GB" }[code];
        if (setting) expect(shown).toContain(setting); // what lowers the amount
      }
    } finally {
      setLocale("en", false);
    }
  });
});
