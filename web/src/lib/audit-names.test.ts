import { afterAll, beforeAll, describe, expect, it } from "vitest";
import actions from "@/i18n/audit-actions.json";
import { auditAction, upgradeEvent } from "./audit-names";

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

/** Names that are the same in both languages. */
const NAMES =
  /API|GitHub|Kubernetes|Odoo(?:\.sh)?|Sudoo\.sh|app\.sudoo\.sh|SSH|MCP|Sandbox|Enterprise|OpenUpgrade|PostgreSQL/g;
/** What is left of the English in an Arabic name: not a value, not the name of a product. */
const english = (text: string) => text.replace(/⁦[^⁩]*⁩/g, "").replace(NAMES, "");

describe("every action the server writes", () => {
  it.each(actions.map((name) => [name]))("%s", (name) => {
    lang = "ar";
    // the first value of these is a right, as in "projects.manage in project acme"
    const right = /^refused: \{\} (?:in project|in job|on the copy|products of)/.test(name);
    const shown = auditAction((right ? name.replace("{}", "projects.manage") : name).replaceAll("{}", "my-value_1.2"));
    expect(shown, `no Arabic for "${name}": add it to audit-names.json`).toMatch(/[؀-ۿ]/);
    // what stays as it was written may only be the value: anything more is English nobody translated
    for (const [, kept] of shown.matchAll(/⁦([^⁩]*)⁩/g)) expect(kept).toMatch(/^\S*my-value_1\.2\S*$/);
    expect(english(shown)).not.toMatch(/[A-Za-z{}]|undefined|null|[٠-٩]/);
  });
});

describe("an action's name", () => {
  it("stays as it is in the English panel", () => {
    lang = "en";
    expect(auditAction("API token created")).toBe("API token created");
    lang = "ar";
    expect(auditAction("API token created")).toBe("أُنشئ رمز API");
  });
  it("is put together from the action and the reason when it was refused", () => {
    lang = "ar";
    expect(auditAction("delete this backup refused: wrong password")).toBe(
      "رُفض: حذف هذه النسخة الاحتياطية (كلمة المرور خاطئة)",
    );
    expect(auditAction("refused: change the access of acme (plan)")).toBe("رُفض: تغيير الوصول إلى ⁦acme⁩ (الخطة)");
    expect(auditAction("instance creation refused (keep the data of shop-dev)")).toBe(
      "رُفض: إنشاء بيئة (الاحتفاظ ببيانات ⁦shop-dev⁩)",
    );
  });
  it("names a right as the roles page does", () => {
    lang = "ar";
    expect(auditAction("refused: projects.manage in project acme")).toBe(
      "رُفض: إعدادات المشروع ومراحله في المشروع ⁦acme⁩",
    );
  });
  it("says a value that is a word in Arabic, and keeps a name", () => {
    lang = "ar";
    expect(auditAction("language set to ar")).toBe("ضُبطت اللغة على العربية");
    expect(auditAction("change of MAX_INSTANCES, SMTP_HOST refused: not confirmed")).toBe(
      "رُفض: تغيير ⁦MAX_INSTANCES⁩، ⁦SMTP_HOST⁩ (لم يُؤكَّد)",
    );
    expect(auditAction("refused: /api/v1/users")).toBe("رُفض: ⁦/api/v1/users⁩");
  });
  it.each(["app", "shell", "logs", "name", "role", "en", "production"])(
    "keeps the name of an instance called %s",
    (name) => {
      lang = "ar";
      expect(auditAction(`delete ${name} refused: wrong password`)).toBe(`رُفض: حذف ⁦${name}⁩ (كلمة المرور خاطئة)`);
    },
  );
  it("translates the history of a database upgrade", () => {
    lang = "ar";
    expect(upgradeEvent("test started")).toBe("بدأ الاختبار");
    expect(upgradeEvent("something new")).toBe("something new");
    lang = "en";
    expect(upgradeEvent("test started")).toBe("test started");
  });
  it("uses the job's title for a job", () => {
    lang = "ar";
    expect(auditAction("Restart")).toBe("إعادة التشغيل");
    expect(auditAction("Get latest code (waiting for room on the server)")).toBe(
      "جلب أحدث شيفرة (بانتظار مكان على الخادم)",
    );
    expect(auditAction("instance action: Restart")).toBe("إجراء على البيئة: إعادة التشغيل");
  });
  it.each(["off-site copy deleted", "credentials viewed", "main server changed", "instance move started"])(
    "has Arabic for a premium feature's own: %s",
    (name) => {
      lang = "ar";
      expect(auditAction(name)).toMatch(/[؀-ۿ]/);
    },
  );
  it("is the original for one nobody translated, such as a plugin's own", () => {
    lang = "ar";
    expect(auditAction("invoice posted to the ledger")).toBe("invoice posted to the ledger");
    expect(auditAction("ledger refused: closed")).toBe("ledger refused: closed");
    expect(auditAction("")).toBe("");
  });
});
