/** Odoo updates: the notice of an instance when a newer Odoo of its version is on this server, and the project's
 *  choice "Keep Odoo up to date automatically" (project settings, client portal). An instance is "بيئة", the
 *  maintenance window "نافذة الصيانة". No word about how Odoo is packaged on the server. */

const en = {
  notice: {
    newer: (version: string) => `A newer Odoo ${version} is available on this server.`,
    manual:
      "This instance keeps its current Odoo until you update it. Updating takes a backup first, uses the copy already on this server, restarts Odoo and puts the previous Odoo back if it does not answer.",
    automatic: (when: string) => `Odoo will be updated in the next maintenance window (${when}).`,
    automaticText:
      "A backup is taken first, and the previous Odoo is put back if Odoo does not answer afterwards. You can also update it now.",
    noWindow: "Odoo will be updated in the next maintenance window.",
    undoneBefore: "The last automatic update to this Odoo was undone, so it is not tried again by itself.",
    update: "Update Odoo",
    updateNow: "Update now",
    failedUndone: "The last Odoo update failed and was undone",
    failedNotUndone: "The last Odoo update failed and could not be undone",
  },
  project: {
    title: "Odoo updates",
    text: "When a newer Odoo of a version this project uses is available on the server, the panel can update the instances by itself, in the maintenance window, with a backup first.",
    label: "Keep Odoo up to date automatically",
    choices: { server: "Use the server's setting", on: "On", off: "Off" },
    hint: {
      server: (production: boolean): string =>
        production
          ? "The server's setting: development, staging and production are updated automatically."
          : "The server's setting: development and staging are updated automatically; production waits until someone clicks Update Odoo.",
      on: "Every instance of this project, production included, is updated in the maintenance window.",
      off: "Nothing is updated by itself: each instance shows the newer Odoo and an Update Odoo button.",
    },
    serverOff:
      "Automatic Odoo updates are switched off on this server, so this choice has no effect now. Each instance is updated by hand.",
    serverAutomatic:
      "This server updates every instance automatically in the maintenance window, so this choice has no effect now.",
    applies: "Updated automatically now",
    stages: { production: "Production", staging: "Staging", development: "Development" },
    yes: "Yes",
    no: "No",
    saved: "Saved",
    notSaved: "Not saved",
    readOnly: "Only people who manage this project can change it.",
    clientReadOnly: "Ask the company that runs the panel if you want to choose this yourself.",
  },
  client: {
    right: "Choose automatic Odoo updates",
    rightHint: "The client can turn automatic Odoo updates of this project on or off in the client portal.",
  },
};

const ar: typeof en = {
  notice: {
    newer: (version) => `يتوفر على هذا الخادم إصدار أحدث من Odoo ${version}.`,
    manual:
      "تبقى هذه البيئة على Odoo الحالي حتى تحدّثها. يأخذ التحديث نسخة احتياطية أولًا، ويستخدم النسخة الموجودة على هذا الخادم، ويعيد تشغيل Odoo، ويعيد Odoo السابق إن لم يستجب.",
    automatic: (when) => `سيُحدَّث Odoo في نافذة الصيانة القادمة (${when}).`,
    automaticText: "تُؤخذ نسخة احتياطية أولًا، ويُعاد Odoo السابق إن لم يستجب Odoo بعد التحديث. يمكنك أيضًا تحديثه الآن.",
    noWindow: "سيُحدَّث Odoo في نافذة الصيانة القادمة.",
    undoneBefore: "أُلغي آخر تحديث تلقائي إلى هذا الإصدار من Odoo، فلن يُعاد من تلقاء نفسه.",
    update: "حدّث Odoo",
    updateNow: "حدّث الآن",
    failedUndone: "فشل آخر تحديث لـ Odoo وأُلغي",
    failedNotUndone: "فشل آخر تحديث لـ Odoo وتعذّر إلغاؤه",
  },
  project: {
    title: "تحديثات Odoo",
    text: "حين يتوفر على الخادم إصدار أحدث من Odoo لإصدار يستخدمه هذا المشروع، تستطيع اللوحة تحديث البيئات من تلقاء نفسها في نافذة الصيانة، بعد نسخة احتياطية.",
    label: "إبقاء Odoo محدّثًا تلقائيًا",
    choices: { server: "استخدم إعداد الخادم", on: "تشغيل", off: "إيقاف" },
    hint: {
      server: (production) =>
        production
          ? "إعداد الخادم: تُحدَّث بيئات التطوير والتجهيز والإنتاج تلقائيًا."
          : "إعداد الخادم: تُحدَّث بيئات التطوير والتجهيز تلقائيًا؛ وينتظر الإنتاج حتى يضغط أحدهم «حدّث Odoo».",
      on: "تُحدَّث كل بيئات هذا المشروع، والإنتاج منها، في نافذة الصيانة.",
      off: "لا يُحدَّث شيء من تلقاء نفسه: تعرض كل بيئة الإصدار الأحدث وزر «حدّث Odoo».",
    },
    serverOff: "التحديثات التلقائية لـ Odoo متوقفة على هذا الخادم، فلا أثر لهذا الاختيار الآن. تُحدَّث كل بيئة يدويًا.",
    serverAutomatic: "يحدّث هذا الخادم كل البيئات تلقائيًا في نافذة الصيانة، فلا أثر لهذا الاختيار الآن.",
    applies: "يُحدَّث تلقائيًا الآن",
    stages: { production: "الإنتاج", staging: "التجهيز", development: "التطوير" },
    yes: "نعم",
    no: "لا",
    saved: "حُفظ",
    notSaved: "لم يُحفظ",
    readOnly: "يغيّره فقط من يديرون هذا المشروع.",
    clientReadOnly: "اطلب من الشركة التي تدير اللوحة إن أردت أن تختار هذا بنفسك.",
  },
  client: {
    right: "اختيار تحديثات Odoo التلقائية",
    rightHint: "يستطيع العميل تشغيل تحديثات Odoo التلقائية لهذا المشروع أو إيقافها من بوابة العملاء.",
  },
};

export default { en, ar };
