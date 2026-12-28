/**
 * Whole sentences the server writes in English and a page shows as they are: why a shell cannot be opened
 * (src/sudoo/webshell/policy.py) and what a maintenance did (src/sudoo/maintenance.py). In Arabic the panel shows its own
 * words for them; anything else is shown as the server sent it. tests/test_server_text.py compares them with the server.
 */
import { ltr } from "./plural.ts";

const EXACT: Record<string, string> = {
  // webshell/policy.py
  "Shells are switched off on this panel.": "الطرفيات مطفأة في هذه اللوحة.",
  "A shell is opened by a person in the panel, not with an API token.": "يفتح الطرفيةَ شخصٌ من اللوحة، لا رمز API.",
  "This instance does not exist.": "هذه البيئة غير موجودة.",
  "This instance has no such shell.": "ليس في هذه البيئة طرفية من هذا النوع.",
  "The copy of another instance's data was not finished here: no shell opens.":
    "لم يكتمل نسخ بيانات بيئة أخرى إلى هنا، لذلك لا تُفتح أي طرفية.",
  "Shells in production instances are switched off on this panel.": "الطرفيات في بيئات الإنتاج مطفأة في هذه اللوحة.",
  "Only super admins open shells in production instances.": "لا يفتح الطرفيات في بيئات الإنتاج إلا المسؤولون الأعلون.",
  // maintenance.py
  "Restarting the panel (instances keep serving)": "إعادة تشغيل اللوحة (تبقى البيئات تعمل)",
  "Work done by Sudoo.sh during the window": "عمل يجريه Sudoo.sh خلال الموعد",
  "The panel restarted.": "أُعيد تشغيل اللوحة.",
  "The maintenance window ended.": "انتهى موعد الصيانة.",
  "Nobody chose a time and the deadline passed.": "لم يختر أحد موعدًا وانقضت المهلة.",
  "The panel stopped while the maintenance ran; check the instances.": "توقفت اللوحة أثناء الصيانة. تحقق من البيئات.",
  "Sudoo.sh marked it as failed.": "سجّلها Sudoo.sh فاشلة.",
  "Refused: not in this panel's allow-list.": "رُفضت: ليست ضمن ما تسمح به هذه اللوحة.",
  "Not started: an instance before it failed.": "لم تبدأ: فشلت بيئة قبلها.",
  "The job failed.": "فشلت المهمة.",
  "It is on another server, or no longer exists.": "هي على خادم آخر، أو لم تعد موجودة.",
  "Its client closed or locked it and has not approved this maintenance.":
    "أغلقها العميل أو قفلها ولم يوافق على هذه الصيانة.",
  "Its branch is locked.": "فرعها مقفل.",
  "No instance to work on.": "لا توجد بيئة للعمل عليها.",
};

const COUNTED: Record<string, string> = { done: "اكتمل", failed: "فشل", skipped: "تُخطّي" };

/** "The branch main" / "The project Acme", as the server names what is locked or closed. */
const place = (what: string) =>
  what.startsWith("The branch ") ? `الفرع ${ltr(what.slice(11))}` : `المشروع ${ltr(what.slice(12))}`;

const PATTERNS: [RegExp, (...values: string[]) => string][] = [
  // webshell/policy.py and projects/access.py: who may open a shell here
  [
    /^Your role does not open (?:psql|the database) in production instances\. Please contact the administrator(?:, (.+?))?(?: \((.+)\))?\.$/,
    (name, details) =>
      `دورك لا يفتح قاعدة البيانات في بيئات الإنتاج. تواصل مع المسؤول${name ? ` ${ltr(name)}` : ""}${details ? ` (${ltr(details)})` : ""}.`,
  ],
  [/^Your access to (.+) does not include this \(.+\)\.$/, (project) => `صلاحيتك في ${ltr(project!)} لا تشمل هذا.`],
  [
    /^The branch (.+) is locked: support access does not open locked branches\.$/,
    (branch) => `الفرع ${ltr(branch!)} مقفل، ودخول الدعم لا يفتح الفروع المقفلة.`,
  ],
  [
    /^(The (?:branch|project) .+) is locked by its client: only the client may do this, or unlock it\.$/,
    (what) => `${place(what!)} أقفله العميل، ولا يفتحه إلا هو.`,
  ],
  [
    /^(The (?:branch|project) .+) is closed by its client: .+$/,
    (what) => `${place(what!)} أغلقه العميل. اطلب منه الدخول من «طلب الدخول».`,
  ],
  [
    /^The branch (.+) is locked by (.+): only the people and teams the lock allows may do this\.$/,
    (branch, by) => `الفرع ${ltr(branch!)} أقفله ${ltr(by!)}، ولا يفتحه إلا من يسمح لهم القفل.`,
  ],
  [/^Waiting for the panel to be updated to (\S+)$/, (version) => `انتظار تحديث اللوحة إلى ${ltr(version!)}`],
  [/^The panel runs version (\S+) already\.$/, (version) => `تعمل اللوحة بالإصدار ${ltr(version!)} من قبل.`],
  [/^The panel runs version (\S+)\.$/, (version) => `تعمل اللوحة بالإصدار ${ltr(version!)}.`],
  [
    /^The panel was not updated to (\S+) in time\. Run (.+) on the server\.$/,
    (version, command) => `لم تُحدَّث اللوحة إلى ${ltr(version!)} في الوقت المحدد. شغّل ${ltr(command!)} على الخادم.`,
  ],
  // "2 done, 1 skipped."
  [
    /^(\d+ (?:done|failed|skipped)(?:, \d+ (?:done|failed|skipped))*)\.$/,
    (counts) =>
      `${counts!
        .split(", ")
        .map((one) => one.split(" "))
        .map(([count, word]) => `${COUNTED[word!]}: ${count}`)
        .join("، ")}.`,
  ],
];

/** `text` in the panel's language when it is a sentence the panel knows. */
export function serverText(text: string): string {
  if (document.documentElement.lang !== "ar") return text;
  const exact = EXACT[text];
  if (exact) return exact;
  for (const [pattern, make] of PATTERNS) {
    const found = pattern.exec(text);
    if (found) return make(...found.slice(1));
  }
  return text;
}

export default { en: {}, ar: {} };
