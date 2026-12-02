/** Updating the panel (src/sudoo/panel_updates.py): the Updates page. A "major" update is a new first number: it
 *  changes things and waits for a super admin to confirm it. */

const en = {
  nav: "Updates",
  title: "Updates",
  lead: "This panel's version, the latest release and when the update runs. A major update always waits for you to confirm it.",
  current: "Installed version",
  latest: "Latest release",
  none: "No release known yet",
  versions: "This panel",
  lastChecked: "Last checked",
  upToDate: "This panel is up to date.",
  newer: (version: string) => `Version ${version} is available.`,
  kind: { major: "Major", minor: "Minor", patch: "Patch" } as Record<string, string>,
  kindText: {
    major: "A major update can change how the panel works. It runs only after you confirm it here.",
    minor: "A minor update adds features and keeps what you use working.",
    patch: "A patch update fixes problems.",
  } as Record<string, string>,
  check: "Check now",
  checking: "Checking",
  offTitle: "Looking for releases is off",
  offText:
    "The panel does not contact any outside source for releases. Turn UPDATE_RELEASE_SOURCE on in Settings to let it read the latest release.",
  notes: "What changed",
  plan: {
    title: "Plan the update",
    now: "Update now",
    window: "In the default window",
    at: "At another time",
    atLabel: "Start",
    confirmMajor: "This is a major update. Planning it confirms it.",
    planned: "The update is planned",
    waiting: "Waiting for your confirmation",
    seeMaintenance: "See it on the Maintenance page",
  },
  rules: {
    title: "Rules in force",
    auto: {
      off: "No standing rule: you plan each update.",
      window: "Minor and patch updates are planned in the default window.",
    },
    major: "A major update is never planned by a rule.",
    window: (days: string, window: string, zone: string) => `Default window: ${days}, ${window} (${zone}).`,
  },
  history: "History",
  noHistory: "No update planned yet",
  planDone: "Update planned",
};

const ar: typeof en = {
  nav: "التحديثات",
  title: "التحديثات",
  lead: "إصدار هذه اللوحة وأحدث إصدار وموعد التحديث. التحديث الرئيسي ينتظر دائمًا تأكيدك.",
  current: "الإصدار المثبّت",
  latest: "أحدث إصدار",
  none: "لا إصدار معروف بعد",
  versions: "هذه اللوحة",
  lastChecked: "آخر فحص",
  upToDate: "هذه اللوحة محدّثة.",
  newer: (version) => `الإصدار ${version} متاح.`,
  kind: { major: "رئيسي", minor: "فرعي", patch: "إصلاحي" },
  kindText: {
    major: "قد يغيّر التحديث الرئيسي طريقة عمل اللوحة. لا يعمل إلا بعد أن تؤكده هنا.",
    minor: "يضيف التحديث الفرعي ميزات ويُبقي ما تستعمله يعمل.",
    patch: "يصلح التحديث الإصلاحي المشكلات.",
  },
  check: "افحص الآن",
  checking: "جارٍ الفحص",
  offTitle: "البحث عن الإصدارات متوقف",
  offText: "لا تتصل اللوحة بأي مصدر خارجي بحثًا عن الإصدارات. فعّل UPDATE_RELEASE_SOURCE في الإعدادات لتقرأ أحدث إصدار.",
  notes: "ما الذي تغيّر",
  plan: {
    title: "خطّط للتحديث",
    now: "حدّث الآن",
    window: "في النافذة الافتراضية",
    at: "في موعد آخر",
    atLabel: "البداية",
    confirmMajor: "هذا تحديث رئيسي. التخطيط له يعني تأكيده.",
    planned: "خُطّط للتحديث",
    waiting: "بانتظار تأكيدك",
    seeMaintenance: "اعرضه في صفحة الصيانة",
  },
  rules: {
    title: "القواعد المعمول بها",
    auto: {
      off: "لا قاعدة دائمة: تخطّط أنت لكل تحديث.",
      window: "تُخطَّط التحديثات الفرعية والإصلاحية في النافذة الافتراضية.",
    },
    major: "لا تخطّط قاعدة لتحديث رئيسي أبدًا.",
    window: (days, window, zone) => `النافذة الافتراضية: ${days}، ${window} (${zone}).`,
  },
  history: "السجل",
  noHistory: "لم يُخطَّط لأي تحديث بعد",
  planDone: "خُطّط للتحديث",
};

export default { en, ar };
