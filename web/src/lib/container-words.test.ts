import { afterAll, beforeAll, describe, expect, it } from "vitest";
import titles from "@/i18n/job-titles.json";
import { jobTitle, stepTitle } from "@/i18n/jobs";
import branchCommands from "@/i18n/branch-commands";
import help from "@/i18n/help";
import instance from "@/i18n/instance";
import maintenance from "@/i18n/maintenance";
import odooUpdates from "@/i18n/odoo-updates";
import profiler from "@/i18n/profiler";
import resources from "@/i18n/resources";
import shell from "@/i18n/shell";
import upgrades from "@/i18n/upgrades";

// People never read how Odoo is packaged on the server: no "image", "Docker", "container" or "pull" (in that sense;
// a pull request is fine) on the pages of an instance, in English or in Arabic. These are the dictionaries of those
// pages, and the titles of the jobs and steps they show (job-titles.json, through jobs.ts).
const DICTIONARIES = {
  "branch-commands": branchCommands,
  help,
  instance,
  maintenance,
  "odoo-updates": odooUpdates,
  profiler,
  resources,
  shell,
  upgrades,
};

const ENGLISH = /\b(images?|docker|containers?|pull(?:ed|s|ing)?)\b(?! requests?)/i;
// صورة / صور: an image of a container in these pages; حاوية / حاويات: a container; دوكر: Docker spelt in Arabic
const ARABIC = /صورة|صور(?:ها|ة|ته)?(?=\s|$|[،.:])|حاوي|دوكر|docker/i;

/** Texts nobody but an administrator sees that cannot say it otherwise, each with its reason ("<dictionary>.<path>").
 *  None today: the engine's name ("Docker" in setup.ts, kubernetes.ts and the engine settings) is only on the setup
 *  and Settings pages, for administrators choosing the engine, not on instance pages. */
const ALLOWED: Record<string, string> = {};

/** Every text a dictionary entry can show: strings, and sentences called with sample values. */
function texts(value: unknown, path: string, out: [string, string][]): [string, string][] {
  if (typeof value === "string") out.push([path, value]);
  else if (typeof value === "function") {
    for (const sample of [
      ["19.0", "19.0", "19.0", "19.0"],
      [1, 2, 3, 4],
      [true, true],
      [false, false],
    ]) {
      try {
        texts((value as (...args: unknown[]) => unknown)(...sample), path, out);
      } catch {
        // a sentence that needs other values: its other samples are enough
      }
    }
  } else if (Array.isArray(value)) value.forEach((item, i) => texts(item, `${path}[${i}]`, out));
  else if (typeof value === "object" && value !== null && !("$$typeof" in value))
    for (const [key, item] of Object.entries(value)) texts(item, path ? `${path}.${key}` : key, out);
  return out;
}

describe("no container words on instance pages", () => {
  for (const [name, dictionary] of Object.entries(DICTIONARIES)) {
    for (const locale of ["en", "ar"] as const) {
      it(`${name} (${locale})`, () => {
        const found = texts(dictionary[locale], name, [])
          .filter(([path]) => !(path in ALLOWED))
          .filter(([, text]) => ENGLISH.test(text) || (locale === "ar" && ARABIC.test(text)))
          .map(([path, text]) => `${path}: ${text}`);
        expect(found).toEqual([]);
      });
    }
  }
});

describe("no container words in job and step titles", () => {
  const original = Object.getOwnPropertyDescriptor(globalThis, "document");
  let lang = "en";
  beforeAll(() => {
    Object.defineProperty(globalThis, "document", {
      value: {
        documentElement: {
          get lang() {
            return lang;
          },
        },
      },
      configurable: true,
    });
  });
  afterAll(() => {
    if (original) Object.defineProperty(globalThis, "document", original);
    else delete (globalThis as { document?: unknown }).document;
  });
  const fill = (title: string) => title.replaceAll("{#}", "7").replaceAll("{}", "shop-main");
  for (const locale of ["en", "ar"]) {
    it(`titles (${locale})`, () => {
      lang = locale;
      const shown = [...titles.jobs.map((t) => jobTitle(fill(t))), ...titles.steps.map((t) => stepTitle(fill(t)))];
      expect(shown.filter((text) => ENGLISH.test(text) || ARABIC.test(text))).toEqual([]);
    });
  }
});

describe("the checks find the words", () => {
  it("in English and Arabic", () => {
    expect(ENGLISH.test("A newer Odoo 19.0 image is on this server.")).toBe(true);
    expect(ENGLISH.test("Update Odoo and PostgreSQL images")).toBe(true);
    expect(ENGLISH.test("the Odoo container's shell")).toBe(true);
    expect(ENGLISH.test("Docker units")).toBe(true);
    expect(ENGLISH.test("pulled again")).toBe(true);
    expect(ENGLISH.test("Open a pull request")).toBe(false);
    expect(ARABIC.test("توجد على هذا الخادم صورة أحدث لـ Odoo")).toBe(true);
    expect(ARABIC.test("ذاكرة حاوية Odoo")).toBe(true);
    expect(ARABIC.test("تحديث صور Odoo وPostgreSQL")).toBe(true);
    expect(ARABIC.test("سيُحدَّث Odoo في نافذة الصيانة القادمة")).toBe(false);
  });
});
