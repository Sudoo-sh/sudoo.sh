/** The deploy queue (src/sudoo/instances/deploy_queue.py): a seamless update waiting for room on the server for its
 *  second copy of Odoo, on the instance's page and as a list on the Maintenance page. */

import { countIn } from "./plural.ts";

const en = {
  title: "Waiting for room on the server",
  position: (n: number | null) => (n ? `Position ${n} in the deploy queue` : "In the deploy queue"),
  reason: {
    room: (needed: string, free: string) => `The new version needs ${needed} of memory; ${free} is free.`,
    roomUnknown: (needed: string) => `The new version needs ${needed} of memory; the server is not measured yet.`,
    parallel: "Another seamless update is running on the server.",
    turn: "An update before it is waiting for room.",
    busy: "Another job is running on this instance; the update starts when it ends.",
    window: "The branch's deploy window is closed; the update starts when it opens.",
    locked: "The branch is locked, or the panel is unlinked.",
    settling: "One update with the newest code starts shortly, unless another push arrives first.",
    limit: "No more instances may run on the server now; the update starts when one may.",
    memory: (needed: string, free: string) =>
      `Preparing the new code needs ${needed} of free memory; ${free} is free. The update starts when there is enough.`,
    disk: (needed: string, free: string) =>
      `Preparing the new code needs ${needed} of free disk; ${free} is free. The update starts when there is enough.`,
    windowNoBranch: "The deploy window is closed; the update starts when it opens.",
    lockedNoBranch: "The project is locked, or the panel is unlinked.",
  },
  settling: "Waiting for more pushes",
  waiting: "The next update is waiting",
  soFar: (n: number) => (n === 1 ? "1 push so far" : `${n} pushes so far`),
  updateNow: "Update now",
  updateStarted: "The update has started",
  pushes: (n: number) => `${n} pushes, applied together as one update of the newest code`,
  whenFull: {
    wait: "It waits until there is room.",
    wait_then_restart: (at: string) => `If there is still no room at ${at}, it updates with a restart.`,
    restart: "It updates with a restart.",
  },
  restartNow: "Update now with a restart",
  cancel: "Cancel",
  restartTitle: "Update now with a restart?",
  restartText:
    "The update runs now as a normal update: Odoo restarts on the new code and visitors see a short update page. No second copy is needed.",
  productionNote: "This is a production instance.",
  close: "Keep waiting",
  confirm: "Update now with a restart",
  started: "The update is running with a restart",
  startsAfter: "The update runs with a restart when the current job ends",
  cancelled: "The waiting update was cancelled",
  failed: "That did not work",
  listTitle: "Deploy queue",
  listText: "Seamless updates waiting for room on the server: production first, then staging, then development.",
  empty: "No update is waiting.",
  restartLabel: (name: string) => `Update ${name} now with a restart`,
  cancelLabel: (name: string) => `Cancel the waiting update of ${name}`,
  queued: (name: string, position: number | null) =>
    `${name}: waiting for room on the server (position ${position ?? "?"}).`,
  queuedText: "The update starts by itself when there is room.",
};

const ar: typeof en = {
  title: "بانتظار متّسع على الخادم",
  position: (n) => (n ? `الترتيب ${n} في طابور النشر` : "في طابور النشر"),
  reason: {
    room: (needed, free) => `يحتاج الإصدار الجديد إلى ${needed} من الذاكرة، والمتاح ${free}.`,
    roomUnknown: (needed) => `يحتاج الإصدار الجديد إلى ${needed} من الذاكرة، ولم يُقَس الخادم بعد.`,
    parallel: "تحديث سلس آخر يعمل على الخادم.",
    turn: "تحديث قبله ينتظر المتّسع.",
    busy: "مهمة أخرى تعمل على هذه البيئة، ويبدأ التحديث حين تنتهي.",
    window: "نافذة النشر لهذا الفرع مغلقة، ويبدأ التحديث حين تُفتح.",
    locked: "الفرع مقفل، أو اللوحة غير مرتبطة.",
    settling: "يبدأ بعد قليل تحديث واحد بأحدث شيفرة، ما لم تصل دفعة أخرى قبله.",
    limit: "لا يمكن تشغيل بيئات أكثر على الخادم الآن، ويبدأ التحديث حين يمكن ذلك.",
    memory: (needed, free) =>
      `يحتاج تجهيز الشيفرة الجديدة إلى ${needed} من الذاكرة الحرة، والمتاح ${free}. ويبدأ التحديث حين يتوفر ما يكفي.`,
    disk: (needed, free) =>
      `يحتاج تجهيز الشيفرة الجديدة إلى ${needed} من مساحة القرص الحرة، والمتاح ${free}. ويبدأ التحديث حين يتوفر ما يكفي.`,
    windowNoBranch: "نافذة النشر مغلقة، ويبدأ التحديث حين تُفتح.",
    lockedNoBranch: "المشروع مقفل، أو اللوحة غير مرتبطة.",
  },
  settling: "بانتظار دفعات أخرى",
  waiting: "التحديث التالي ينتظر",
  soFar: (n) =>
    countIn("ar", n, {
      one: "دفعة واحدة حتى الآن",
      two: "دفعتان حتى الآن",
      few: "# دفعات حتى الآن",
      many: "# دفعة حتى الآن",
      other: "# دفعة حتى الآن",
    }),
  updateNow: "حدّث الآن",
  updateStarted: "بدأ التحديث",
  pushes: (n) => `${n} دفعات، تُطبَّق معًا تحديثًا واحدًا لأحدث شيفرة`,
  whenFull: {
    wait: "ينتظر حتى يتوفر المتّسع.",
    wait_then_restart: (at) => `إن بقي الخادم ممتلئًا عند ${at} يُحدَّث بإعادة تشغيل.`,
    restart: "يُحدَّث بإعادة تشغيل.",
  },
  restartNow: "حدّث الآن بإعادة تشغيل",
  cancel: "إلغاء",
  restartTitle: "التحديث الآن بإعادة تشغيل؟",
  restartText:
    "يجري التحديث الآن تحديثًا عاديًا: يُعاد تشغيل Odoo على الشيفرة الجديدة ويرى الزوار صفحة تحديث قصيرة. ولا حاجة إلى نسخة ثانية.",
  productionNote: "هذه بيئة إنتاج.",
  close: "واصل الانتظار",
  confirm: "حدّث الآن بإعادة تشغيل",
  started: "يجري التحديث بإعادة تشغيل",
  startsAfter: "يجري التحديث بإعادة تشغيل حين تنتهي المهمة الحالية",
  cancelled: "أُلغي التحديث المنتظر",
  failed: "لم ينجح ذلك",
  listTitle: "طابور النشر",
  listText: "التحديثات السلسة التي تنتظر متّسعًا على الخادم: الإنتاج أولًا، ثم التجهيز، ثم التطوير.",
  empty: "لا تحديث ينتظر.",
  restartLabel: (name) => `حدّث ${name} الآن بإعادة تشغيل`,
  cancelLabel: (name) => `ألغِ التحديث المنتظر لـ ${name}`,
  queued: (name, position) => `${name}: بانتظار متّسع على الخادم (الترتيب ${position ?? "؟"}).`,
  queuedText: "يبدأ التحديث وحده حين يتوفر المتّسع.",
};

export default { en, ar };
