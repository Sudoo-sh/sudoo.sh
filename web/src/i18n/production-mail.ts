/** A production instance's outgoing mail, in its Settings tab: the status line, the switch Allowed / Blocked, sending
 *  the queue now and the dialogs each press opens (the typed name, a reason, "Confirm it's you"). */
import { countIn, ltr } from "./plural.ts";

const en = {
  title: "Outgoing mail",
  allowed: "Allowed",
  blocked: "Blocked",
  block: "Block",
  allow: "Allow",
  intro:
    "This production instance sends real e-mail through its own outgoing mail servers. Block them for a while, for a data migration or a risky import; allow them again when the work is done.",
  status: (blocked: boolean) => `Outgoing mail: ${blocked ? "blocked" : "allowed"}`,
  servers: (n: number) =>
    countIn("en", n, { one: "# active outgoing mail server in Odoo", other: "# active outgoing mail servers in Odoo" }),
  waiting: (n: number) =>
    countIn("en", n, { one: "# e-mail waiting in the queue", other: "# e-mails waiting in the queue" }),
  failed: (n: number) => `${n} failed in the last 24 hours`,
  unreadable: "The figures cannot be read now: the instance's database does not answer (start the instance).",
  cronOff:
    "Scheduled actions are off for this instance (no cron workers): the mail queue does not move, whatever the switch says.",
  blockedBy: (who: string, when: string, reason: string) => `Blocked by ${who}, ${when}: ${reason}`,
  overdue: (hours: number) =>
    `Outgoing mail has been blocked for more than ${hours} hours. E-mails keep waiting in the queue; allow it again when the work is done. The panel never does it by itself.`,
  sendQueue: "Send the queue now",
  showFailed: "Show failed e-mails",
  noChange: "Only super admins and administrators can switch outgoing mail.",
  dialog: {
    blockTitle: (name: string) => `Block outgoing mail of ${name}?`,
    blockText:
      "Its active outgoing mail servers are switched off, and the panel remembers which ones. Invoices, password resets, quotations and replies stop going out; people who click Send in Odoo see no error, and the e-mails wait in the queue.",
    allowTitle: (name: string) => `Allow outgoing mail of ${name} again?`,
    allowText:
      "Only the servers this block switched off are switched back on. Every e-mail waiting in the queue then goes out.",
    oldest: (n: number, when: string) =>
      `${countIn("en", n, { one: "# e-mail is waiting", other: "# e-mails are waiting" })}; the oldest is from ${when}.`,
    nothingWaiting: "No e-mail is waiting in the queue.",
    discard: (n: number, hours: number) =>
      `Discard ${countIn("en", n, { one: "# waiting e-mail", other: "# waiting e-mails" })} older than ${hours} hours`,
    discardHint: "They are cancelled in Odoo, not deleted, so stale reminders do not go out late.",
    queueTitle: (name: string) => `Send the mail queue of ${name} now?`,
    queueText: "Odoo's mail queue job runs at once, within a minute. The waiting e-mails go to their real recipients.",
    reason: "Reason",
    reasonHint: "Kept in the activity log with this change.",
    typeName: (name: string) => `Type ${ltr(name)} to confirm`,
    cancel: "Cancel",
  },
  done: {
    blocked: "Outgoing mail blocked",
    allowed: "Outgoing mail allowed",
    sent: "The mail queue runs now",
    mismatches: (n: number) =>
      countIn("en", n, {
        one: "# server was not as remembered and was left alone: see the activity log.",
        other: "# servers were not as remembered and were left alone: see the activity log.",
      }),
    discarded: (n: number) =>
      countIn("en", n, { one: "# stale e-mail discarded.", other: "# stale e-mails discarded." }),
    failed: "Not done",
  },
};

const ar: typeof en = {
  title: "البريد الصادر",
  allowed: "مسموح",
  blocked: "موقوف",
  block: "إيقاف",
  allow: "سماح",
  intro:
    "ترسل بيئة الإنتاج هذه بريدًا حقيقيًا عبر خوادم البريد الصادر الخاصة بها. أوقفها مدة من الزمن لنقل بيانات أو استيراد فيه مخاطرة، واسمح بها من جديد حين ينتهي العمل.",
  status: (blocked: boolean) => `البريد الصادر: ${blocked ? "موقوف" : "مسموح"}`,
  servers: (n: number) =>
    countIn("ar", n, {
      zero: "لا خوادم بريد صادر نشطة في أودو",
      one: "خادم بريد صادر نشط واحد في أودو",
      two: "خادما بريد صادر نشطان في أودو",
      few: "# خوادم بريد صادر نشطة في أودو",
      many: "# خادم بريد صادر نشطًا في أودو",
      other: "# خادم بريد صادر نشط في أودو",
    }),
  waiting: (n: number) =>
    countIn("ar", n, {
      zero: "لا رسائل تنتظر في الطابور",
      one: "رسالة واحدة تنتظر في الطابور",
      two: "رسالتان تنتظران في الطابور",
      few: "# رسائل تنتظر في الطابور",
      many: "# رسالة تنتظر في الطابور",
      other: "# رسالة تنتظر في الطابور",
    }),
  failed: (n: number) => `${n} فشلت في آخر 24 ساعة`,
  unreadable: "لا يمكن قراءة الأرقام الآن: قاعدة بيانات البيئة لا تجيب (شغّل البيئة).",
  cronOff: "الإجراءات المجدولة متوقفة في هذه البيئة (لا عمليات cron): لا يتحرك طابور البريد مهما كانت حالة المفتاح.",
  blockedBy: (who: string, when: string, reason: string) => `أوقفه ${who}، ${when}: ${reason}`,
  overdue: (hours: number) =>
    `البريد الصادر موقوف منذ أكثر من ${hours} ساعات. تبقى الرسائل منتظرة في الطابور؛ اسمح به من جديد حين ينتهي العمل. لا تفعل اللوحة ذلك من تلقاء نفسها أبدًا.`,
  sendQueue: "أرسل الطابور الآن",
  showFailed: "عرض الرسائل الفاشلة",
  noChange: "لا يستطيع تبديل البريد الصادر إلا المشرفون العامون والمسؤولون.",
  dialog: {
    blockTitle: (name: string) => `إيقاف البريد الصادر لـ ${ltr(name)}؟`,
    blockText:
      "تُعطَّل خوادم البريد الصادر النشطة، وتتذكر اللوحة أيها عطّلت. تتوقف الفواتير وإعادة تعيين كلمات المرور وعروض الأسعار والردود عن الخروج؛ ولا يرى من يضغط إرسال في أودو أي خطأ، وتنتظر الرسائل في الطابور.",
    allowTitle: (name: string) => `السماح بالبريد الصادر لـ ${ltr(name)} من جديد؟`,
    allowText: "لا يُعاد تشغيل إلا الخوادم التي عطّلها هذا الإيقاف. ثم تخرج كل رسالة تنتظر في الطابور.",
    oldest: (n: number, when: string) =>
      `${countIn("ar", n, { zero: "لا رسائل تنتظر", one: "رسالة واحدة تنتظر", two: "رسالتان تنتظران", few: "# رسائل تنتظر", many: "# رسالة تنتظر", other: "# رسالة تنتظر" })}؛ أقدمها من ${when}.`,
    nothingWaiting: "لا رسالة تنتظر في الطابور.",
    discard: (n: number, hours: number) =>
      `إسقاط ${countIn("ar", n, { zero: "لا رسائل منتظرة", one: "رسالة منتظرة واحدة", two: "رسالتين منتظرتين", few: "# رسائل منتظرة", many: "# رسالة منتظرة", other: "# رسالة منتظرة" })} أقدم من ${hours} ساعة`,
    discardHint: "تُلغى في أودو ولا تُحذف، فلا تخرج تذكيرات قديمة متأخرة.",
    queueTitle: (name: string) => `إرسال طابور البريد لـ ${ltr(name)} الآن؟`,
    queueText: "تعمل مهمة طابور البريد في أودو فورًا، خلال دقيقة. تذهب الرسائل المنتظرة إلى مستلميها الحقيقيين.",
    reason: "السبب",
    reasonHint: "يُحفظ في سجل النشاط مع هذا التغيير.",
    typeName: (name: string) => `اكتب ${ltr(name)} للتأكيد`,
    cancel: "إلغاء",
  },
  done: {
    blocked: "أُوقف البريد الصادر",
    allowed: "سُمح بالبريد الصادر",
    sent: "يعمل طابور البريد الآن",
    mismatches: (n: number) =>
      countIn("ar", n, {
        zero: "",
        one: "خادم واحد لم يكن كما تذكرته اللوحة فتُرك كما هو: انظر سجل النشاط.",
        two: "خادمان لم يكونا كما تذكرتهما اللوحة فتُركا كما هما: انظر سجل النشاط.",
        few: "# خوادم لم تكن كما تذكرتها اللوحة فتُركت كما هي: انظر سجل النشاط.",
        many: "# خادمًا لم تكن كما تذكرتها اللوحة فتُركت كما هي: انظر سجل النشاط.",
        other: "# خادم لم تكن كما تذكرتها اللوحة فتُركت كما هي: انظر سجل النشاط.",
      }),
    discarded: (n: number) =>
      countIn("ar", n, {
        zero: "",
        one: "أُسقطت رسالة قديمة واحدة.",
        two: "أُسقطت رسالتان قديمتان.",
        few: "أُسقطت # رسائل قديمة.",
        many: "أُسقطت # رسالة قديمة.",
        other: "أُسقطت # رسالة قديمة.",
      }),
    failed: "لم يتم",
  },
};

export default { en, ar };
