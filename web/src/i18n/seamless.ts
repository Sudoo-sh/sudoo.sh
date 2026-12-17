/** A seamless update, as the job drawer and a branch's history show it (instances/seamless.py). */

const en = {
  title: "Seamless update",
  phase: {
    preparing: "Preparing new version",
    checking: "Checking",
    switching: "Switching",
    finishing: "Finishing",
    done: "Done",
  },
  status: {
    pending: "Not started",
    running: "In progress",
    done: "Done",
    failed: "Failed",
    skipped: "Skipped",
  },
  noDowntime: "No downtime: visitors were never interrupted",
  downtime: (seconds: string) => `Visitors waited ${seconds}`,
  restarted: "Applied with a restart",
  why: (reason: string) => `No seamless update: ${reason}`,
};

const ar: typeof en = {
  title: "تحديث سلس",
  phase: {
    preparing: "تجهيز الإصدار الجديد",
    checking: "الفحص",
    switching: "التبديل",
    finishing: "الإنهاء",
    done: "تم",
  },
  status: {
    pending: "لم يبدأ",
    running: "قيد التنفيذ",
    done: "تم",
    failed: "فشل",
    skipped: "تم تخطيه",
  },
  noDowntime: "دون توقف: لم ينقطع الزوار أبدًا",
  downtime: (seconds: string) => `انتظر الزوار ${seconds}`,
  restarted: "طُبّق بإعادة تشغيل",
  why: (reason: string) => `لا تحديث سلس: ${reason}`,
};

export default { en, ar };
