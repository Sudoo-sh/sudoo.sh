import { readFileSync, writeFileSync } from "node:fs";
import { afterAll, beforeAll, describe, expect, it } from "vitest";
import own from "./server-reasons.json";
import { notices, serverNotice, serverReason, texts, units } from "./server-reasons";

const ARABIC = /[؀-ۿ]/;
const TWIN = new URL("../../../src/sudoo/core/reasons_ar.json", import.meta.url);
const SAMPLE = new URL("../../../tests/server_reasons_ar.json", import.meta.url);
const WRITE = !!process.env.UPDATE_SERVER_REASONS;

const original = Object.getOwnPropertyDescriptor(globalThis, "document");
let lang = "ar";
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

/** Without the marks that keep a name left to right: what a person reads. */
const read = (text: string) => serverReason(text).replace(/[⁦-⁩]/g, "");

describe("a sentence of the server", () => {
  it("is Arabic in the Arabic panel and untouched in the English one", () => {
    const english = "The branch main does not exist in the code repository acme/shop.";
    lang = "en";
    expect(serverReason(english)).toBe(english);
    lang = "ar";
    expect(serverReason(english)).toBe("الفرع ⁦main⁩ غير موجود في مستودع الشيفرة ⁦acme/shop⁩.");
  });

  it("is translated one by one, with the step it names and what comes after", () => {
    expect(
      read(
        "The update to a1b2c3d failed at starting Odoo; the instance was put back to 9f8e7d6. " +
          "In the XML files something is wrong at line 3. It is tried again at the next check for new code.",
      ),
    ).toBe(
      "فشل التحديث إلى a1b2c3d عند تشغيل Odoo، وأُعيدت البيئة إلى 9f8e7d6. " +
        "In the XML files something is wrong at line 3. يُعاد عند الفحص التالي عن شيفرة جديدة.",
    );
    expect(
      read(
        'The step "Restarting Odoo" stopped because of an error the panel did not recognise. Try again; if it fails ' +
          "again, the error details show where it stopped.",
      ),
    ).toContain("«إعادة تشغيل Odoo»");
  });

  it("stays as it is when nothing of it has Arabic", () => {
    expect(serverReason("KeyError: 'partner_id' at line 3")).toBe("KeyError: 'partner_id' at line 3");
    expect(serverReason("")).toBe("");
  });

  it("counts in Arabic", () => {
    expect(read("No answer within 10 seconds")).toBe("لا إجابة خلال 10 ثوانٍ");
    expect(read("Latest backup 2 days ago: the daily backup is late")).toBe(
      "آخر نسخة احتياطية قبل يومين: النسخة اليومية متأخرة",
    );
    expect(read("HTTP 503 while modules are installed (3 of 12)")).toBe(
      "رمز الإجابة 503 أثناء تثبيت الوحدات (3 من 12)",
    );
    expect(read("No answer within 10 seconds while modules are installed (3 of 12)")).toBe(
      "لا إجابة خلال 10 ثوانٍ أثناء تثبيت الوحدات (3 من 12)",
    );
  });
});

/** An English sentence with something in each of its places. */
const fill = (english: string) =>
  english
    .replaceAll("{n}", "7")
    .replaceAll("{stage}", "staging")
    .replaceAll("{plugin}", "storage")
    .replaceAll("{month}", "December")
    .replaceAll("{raw}", "Traceback (most recent call last): line 3. End")
    .replaceAll("{step}", "Restarting Odoo")
    .replaceAll("{}", "acme/x-1.2");

describe("every sentence", () => {
  it.each(Object.keys(texts).map((english) => [english]))("%s", (english) => {
    const arabic = serverReason(fill(english));
    expect(arabic).toMatch(ARABIC);
    expect(arabic).not.toMatch(/[{}]|undefined|[٠-٩]/);
  });
});

describe("every title of an alert or a notification", () => {
  it.each(Object.keys(notices).map((english) => [english]))("%s", (english) => {
    const arabic = serverNotice(fill(english));
    expect(arabic).toMatch(ARABIC);
    expect(arabic).not.toMatch(/[{}]|undefined|[٠-٩]/);
  });
  it("is read as a title only: a line of a log that looks like one stays as it is", () => {
    for (const line of ["The database is down", "worker failed on start", "Project: acme", "service web was removed"])
      expect(serverReason(line)).toBe(line);
    expect(serverNotice("acme-main is down").replace(/[⁦-⁩]/g, "")).toBe("توقفت acme-main عن العمل");
  });
  it("names the stages and leaves a line of a log alone", () => {
    expect(serverNotice("shop moved from staging to production by sara.").replace(/[⁦-⁩]/g, "")).toBe(
      "نقل sara الفرع shop من التجهيز إلى الإنتاج.",
    );
    expect(serverNotice("Last line: The build failed.")).toBe("آخر سطر: ⁦The build failed.⁩");
    lang = "en";
    expect(serverNotice("acme-main is down")).toBe("acme-main is down");
    lang = "ar";
  });
});

// UPDATE_SERVER_REASONS=1 writes both files again.
describe("the Arabic e-mails", () => {
  it("have the same words", () => {
    const now = { units, words: own.words, notices, texts };
    if (WRITE) writeFileSync(TWIN, `${JSON.stringify(now, null, 2)}\n`);
    expect(JSON.parse(readFileSync(TWIN, "utf8"))).toEqual(now);
  });
  it("say the same as this module", () => {
    const before: Record<string, string> = JSON.parse(readFileSync(SAMPLE, "utf8"));
    const all = [...new Set([...Object.keys(before), ...Object.keys({ ...texts, ...notices }).map(fill)])].sort();
    const now = Object.fromEntries(all.map((english) => [english, serverNotice(english)]));
    if (WRITE) writeFileSync(SAMPLE, `${JSON.stringify(now, null, 2)}\n`);
    else expect(before).toEqual(now);
  });
});
