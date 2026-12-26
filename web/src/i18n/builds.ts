/** A branch's history (its builds, stage changes and restores, as on Odoo.sh) and a project's Builds tab. A build is
 *  "بناء", a commit "إيداع", a stage change "تغيير المرحلة". */
import { countIn, ltr } from "./plural.ts";

const en = {
  history: {
    title: "History",
    loading: "Reading the history…",
    empty: "No history yet",
    emptyText:
      "A build appears here each time the branch's instance is created or gets new code; stage changes and restores too.",
    noInstanceText: "This branch has no instance yet: its builds will appear here once one is created.",
    showOlder: "Show older",
    system: "the panel",
    stageChange: "Stage change",
    // what the new stage does: the server's sentences word for word (projects/builds.py STAGE_MEANING)
    stageMeaning: {
      development:
        "Development: for trying changes. New instances get demo data (when the project says so), catch every e-mail and are deleted when their lifetime ends.",
      staging:
        "Staging: for testing with real data. The instance runs on a neutralised copy of production's data (rebuilt on push when the project says so) and catches every e-mail.",
      production:
        "Production: the live database. The instance is kept, never paused when idle, backed up every day, and sends real e-mail.",
    },
    restore: "Restore",
    restoreFailed: "Restore failed",
    restoreInto: (instance: string) => `into ${ltr(instance)}`,
    viewSteps: "View steps",
    copySha: "Copy the commit's hash",
    copied: "Copied",
    onGitHub: "Open the commit on GitHub",
    openCommit: (sha: string) => `Open commit ${sha} on GitHub, in a new tab`,
    showMessages: (n: number) => (n === 1 ? "Show 1 message from Odoo's log" : `Show ${n} messages from Odoo's log`),
    hideMessages: "Hide the messages",
    unknownCommit: "Commit not known yet",
    lifetime: {
      staging: (date: string) => `This staging build will be deleted on ${date}.`,
      development: (date: string) => `This development build will be deleted on ${date}.`,
    },
    lifetimeHint: "Change it in the instance's settings, or in the project's lifetimes.",
    commitReceived: "Commit received",
    notBuilt: "No build: this branch does nothing on new commits.",
    notBuiltTag: "Do nothing",
    merged: (n: number) => `${n} pushes in one run`,
    showCommits: (n: number) => (n === 1 ? "Show the commit" : `Show the ${n} commits`),
    hideCommits: "Hide the commits",
    moreCommits: (n: number) => (n === 1 ? "and 1 earlier commit" : `and ${n} earlier commits`),
    included: "Included in the later update",
    includedTag: "Included",
    branchSettings: "Branch settings",
    testsPassed: (n: number) => (n === 1 ? "Tests: 1 passed" : `Tests: ${n} passed`),
    testsFailed: (bad: number, total: number) => `Tests: ${bad} of ${total} failed`,
    testsWarnings: (n: number) => (n === 1 ? "1 warning" : `${n} warnings`),
    failingIn: "Failing in",
  },
  status: {
    success: "Passed",
    warning: "Warning",
    failed: "Failed",
    building: "Building",
    dropped: "Replaced",
  },
  trigger: {
    create: "New instance",
    push: "Push",
    manual: "Get latest code",
    rebuild: "Rebuilt from production",
  },
  builds: {
    tab: "Builds",
    filter: "Search branch, commit hash or message",
    noMatch: "No matches",
    stageFilter: "Build stage",
    resultFilter: "Build result",
    allStages: "All stages",
    allResults: "All results",
    succeeded: "Succeeded",
    failed: "Failed",
    running: "Running",
    issues: "Errors and warnings",
    testIssues: (failed: number, errors: number, warnings: number) =>
      `Tests: ${failed} failed, ${errors} errors, ${warnings} warnings`,
    none: "No builds yet",
    noneText: "Builds appear when an instance of a branch is created or gets new code.",
    github: "GitHub",
    rebuild: "Rebuild",
    age: "Age",
    duration: "Duration",
    noBuild: "No build yet",
    openHistory: (branch: string) => `Open the history of ${ltr(branch)}`,
    rowLabel: (branch: string) => `Builds of ${ltr(branch)}`,
  },
};

const ar: typeof en = {
  history: {
    title: "السجل",
    loading: "جارٍ قراءة السجل…",
    empty: "لا سجل بعد",
    emptyText:
      "يظهر هنا بناء في كل مرة تُنشأ فيها بيئة الفرع أو تحصل على شيفرة جديدة، وكذلك تغييرات المرحلة وعمليات الاستعادة.",
    noInstanceText: "ليس لهذا الفرع بيئة بعد: ستظهر أبنيته هنا بعد إنشاء واحدة.",
    showOlder: "عرض الأقدم",
    system: "اللوحة",
    stageChange: "تغيير المرحلة",
    stageMeaning: {
      development:
        "التطوير: لتجربة التغييرات. تحصل البيئات الجديدة على بيانات تجريبية (إن حدّد المشروع ذلك)، ويُلتقط كل بريدها، وتُحذف عند انتهاء مدتها.",
      staging:
        "التجهيز: للاختبار ببيانات حقيقية. تعمل البيئة على نسخة محيّدة من بيانات الإنتاج (يُعاد بناؤها عند الدفع إن حدّد المشروع ذلك)، ويُلتقط كل بريدها.",
      production:
        "الإنتاج: قاعدة البيانات الفعلية. تبقى البيئة، ولا تتوقف مؤقتًا عند الخمول، وتُنسخ احتياطيًا كل يوم، وترسل بريدًا حقيقيًا.",
    },
    restore: "استعادة",
    restoreFailed: "فشلت الاستعادة",
    restoreInto: (instance) => `إلى ${ltr(instance)}`,
    viewSteps: "عرض الخطوات",
    copySha: "نسخ معرّف الإيداع",
    copied: "نُسخ",
    onGitHub: "فتح الإيداع على GitHub",
    openCommit: (sha) => `فتح الإيداع ${ltr(sha)} على GitHub في علامة تبويب جديدة`,
    showMessages: (n) =>
      n === 1
        ? "عرض رسالة واحدة من سجل Odoo"
        : n === 2
          ? "عرض رسالتين من سجل Odoo"
          : n <= 10
            ? `عرض ${n} رسائل من سجل Odoo`
            : `عرض ${n} رسالة من سجل Odoo`,
    hideMessages: "إخفاء الرسائل",
    unknownCommit: "الإيداع غير معروف بعد",
    lifetime: {
      staging: (date) => `سيُحذف بناء التجهيز هذا في ${date}.`,
      development: (date) => `سيُحذف بناء التطوير هذا في ${date}.`,
    },
    lifetimeHint: "يمكنك تغيير ذلك في إعدادات البيئة، أو في مدد بقاء المشروع.",
    commitReceived: "وصل إيداع",
    notBuilt: "لا بناء: هذا الفرع لا يفعل شيئًا عند الإيداعات الجديدة.",
    notBuiltTag: "لا شيء",
    merged: (n) =>
      countIn("ar", n, {
        one: "دفعة واحدة في تشغيل واحد",
        two: "دفعتان في تشغيل واحد",
        few: "# دفعات في تشغيل واحد",
        many: "# دفعة في تشغيل واحد",
        other: "# دفعة في تشغيل واحد",
      }),
    showCommits: (n) =>
      countIn("ar", n, {
        one: "عرض الإيداع",
        two: "عرض الإيداعين",
        few: "عرض الإيداعات (#)",
        many: "عرض الإيداعات (#)",
        other: "عرض الإيداعات (#)",
      }),
    hideCommits: "إخفاء الإيداعات",
    moreCommits: (n) =>
      countIn("ar", n, {
        one: "وإيداع واحد أقدم",
        two: "وإيداعان أقدم",
        few: "و# إيداعات أقدم",
        many: "و# إيداعًا أقدم",
        other: "و# إيداع أقدم",
      }),
    included: "مُضمَّن في التحديث اللاحق",
    includedTag: "مُضمَّن",
    branchSettings: "إعدادات الفرع",
    testsPassed: (n) =>
      n === 1
        ? "الاختبارات: نجح اختبار واحد"
        : n === 2
          ? "الاختبارات: نجح اختباران"
          : n <= 10
            ? `الاختبارات: نجحت ${n} اختبارات`
            : `الاختبارات: نجح ${n} اختبارًا`,
    testsFailed: (bad, total) => `الاختبارات: فشل ${bad} من ${total}`,
    testsWarnings: (n) => (n === 1 ? "تحذير واحد" : n === 2 ? "تحذيران" : n <= 10 ? `${n} تحذيرات` : `${n} تحذيرًا`),
    failingIn: "يفشل في",
  },
  status: {
    success: "نجح",
    warning: "تحذير",
    failed: "فشل",
    building: "قيد البناء",
    dropped: "مُستبدَل",
  },
  trigger: {
    create: "بيئة جديدة",
    push: "دفع",
    manual: "جلب أحدث شيفرة",
    rebuild: "أُعيد بناؤه من الإنتاج",
  },
  builds: {
    tab: "الأبنية",
    filter: "ابحث باسم الفرع أو معرّف الإيداع أو رسالته",
    noMatch: "لا نتائج مطابقة",
    stageFilter: "مرحلة البناء",
    resultFilter: "نتيجة البناء",
    allStages: "كل المراحل",
    allResults: "كل النتائج",
    succeeded: "ناجح",
    failed: "فشل",
    running: "قيد التنفيذ",
    issues: "الأخطاء والتحذيرات",
    testIssues: (failed, errors, warnings) => `الاختبارات: ${failed} فشل، ${errors} أخطاء، ${warnings} تحذيرات`,
    none: "لا أبنية بعد",
    noneText: "تظهر الأبنية عند إنشاء بيئة لفرع أو حصولها على شيفرة جديدة.",
    github: "GitHub",
    rebuild: "إعادة البناء",
    age: "العمر",
    duration: "المدة",
    noBuild: "لا بناء بعد",
    openHistory: (branch) => `فتح سجل ${ltr(branch)}`,
    rowLabel: (branch) => `أبنية ${ltr(branch)}`,
  },
};

export default { en, ar };
