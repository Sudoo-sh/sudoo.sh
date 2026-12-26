/** The New instance page: code, Odoo, stage, backup and options; the repository picker and the capacity note. */
import type { ReactNode } from "react";
import { ltr } from "./plural.ts";

/** Text in either language, kept apart from the sentence around it. */
const isolate = (text: string) => `\u2068${text}\u2069`;

/** After "too little": what lowers the amount. The setting is in the server's own file, so an administrator changes it. */
const lower = (setting: string) =>
  `An administrator can lower what is needed with the setting ${ltr(setting)}; with too little, preparing it can fail.`;
const lowerAr = (setting: string) =>
  `يستطيع مدير النظام خفض المقدار المطلوب بالإعداد ${ltr(setting)}، وقد يفشل التجهيز إذا كان قليلًا جدًا.`;

const en = {
  title: "New instance",
  text: "Pick a branch, or plain Odoo, and the Odoo apps to install. Sudoo.sh downloads the code, starts Odoo with its own database, installs your modules and gives it a link.",
  limitReached: "An instance limit is reached. Delete an instance first.",
  cooldown: (minutes: string, when: string) =>
    `One instance per ${minutes} minutes: you can create the next one ${when}.`,
  code: "Code",
  fromRepository: "From a repository",
  fromRepositoryText: "A branch of your GitHub repository, with its modules.",
  plain: "Plain Odoo (no repository)",
  plainText: "The official Odoo only. No code to update.",
  name: "Name",
  willBe: (name: ReactNode, database: ReactNode): ReactNode[] => ["Will be ", name, " · database ", database],
  suggestedPlain: "Suggested from the Odoo version and edition. You can change it.",
  project: "Project",
  projectHint: "Every instance lives in a project. Pick one, or make a new one.",
  projectNew: "A new project",
  projectNewName: "New project name",
  projectNewPlaceholder: "Sales demos",
  suggestedRepository: "Suggested from the repository and the branch. You can change it.",
  repository: "GitHub repository",
  checking: "Checking the repository…",
  branchesFound: (n: number) => (n === 1 ? "1 branch found" : `${n} branches found`),
  repositoryHint: "Search your repositories, or paste https://github.com/owner/repository",
  branch: "Branch",
  cannotRead: (link: ReactNode): ReactNode[] => [
    "The server cannot read every repository. For private ones, give the panel access on ",
    link,
    ".",
  ],
  githubAccess: "Code access",
  version: "Version",
  communityAndEnterprise: "Community and Enterprise",
  loadingVersions: "Loading versions",
  edition: "Edition",
  communityText: "Odoo's free edition.",
  enterpriseText: "With the Enterprise apps and interface.",
  enterpriseMissing: (version: string) => `Not available for ${ltr(version)} on this server.`,
  thisVersion: "this version",
  stage: "Stage",
  fromBackup: "Start from a backup",
  optional: "optional",
  useBackup: "Use a backup",
  backupText: (version: string) =>
    `The new instance starts with this backup's data instead of an empty database. Only backups of Odoo ${ltr(version)} fit.`,
  backupNeutralised:
    "The data is neutralised, also when it is of a deleted instance with the same name: no e-mail goes out and no scheduled actions run until you switch them back on in Odoo.",
  keepData: "Keep the data as it is",
  keepDataHint: (name: string) => `This brings back the deleted instance ${ltr(name)}. Off: its data is neutralised.`,
  keepDataOn:
    "Outgoing e-mail, scheduled actions, payment providers and integrations work as they did as soon as the instance starts. Choose this only if no other instance runs with the same data.",
  keepDataOnElsewhere:
    "Scheduled actions, payment providers and integrations work as they did as soon as the instance starts. Its e-mail follows the rule of staging and development instances. Choose this only if no other instance runs with the same data.",
  keepDataNot: {
    name: (name: string) =>
      `To bring back ${ltr(name)} with its data as it was, give the new instance that name. You can then choose it here.`,
    project: (name: string) =>
      `The data of ${ltr(name)} can only be kept as it was in the project it belonged to. Here it is neutralised.`,
    stage: (name: string) =>
      `${ltr(name)} was a production instance. Its data can only be kept as it was in the production stage. Here it is neutralised.`,
    masked: "This project masks personal data in this stage, so the data is neutralised and masked.",
  },
  options: "Options",
  installMissing: "Install the repository's modules the backup lacks",
  install: "Install the repository's modules",
  demo: "Load demo data",
  autoUpdate: "Get new code automatically",
  productionNote: "A production instance is never paused or deleted automatically, and is backed up every day.",
  autoPause: "Pause when nobody uses it",
  installHint:
    "On: the modules in your repository are installed in the new database. Off: it starts with Odoo's base only.",
  installMissingHint:
    "On: the repository's modules that the backup does not have are installed after it is restored. Off: only what the backup holds is there.",
  demoHint: "On: Odoo's sample records are loaded. Off: the database starts empty of samples.",
  autoUpdateHint: "On: a push to the branch updates this instance by itself. Off: it changes only when you ask.",
  autoPauseHint:
    "On: it stops after a while without use and starts again when someone opens it. Off: it keeps running.",
  branchHint: "The instance runs the latest commit of this branch.",
  versionHint: "The Odoo version the new database is created with.",
  versionFromBranch: "The version in the branch's name. You can change it.",
  lifetime: "Lifetime",
  lifetimeHint: "Deleted after this, with a backup first.",
  days: (n: number) => `${n} days`,
  keep: "Keep until deleted by hand",
  create: "Create instance",
  onServer: (n: number, max: number) => `${n} of ${max} on this server`,
  yours: (n: number, max: number) => `${n} of ${max} yours`,
  running: (n: number, max: number) => `${n} of ${max} running (not production)`,
  creating: (name: string) => `Creating ${name}`,
  creatingText: "It takes a few minutes; follow it live.",
  notCreated: "Not created",
  runs: "What it runs",
  runsOdoo: "Your modules from GitHub, or the official Odoo.",
  runsApps: (name: string) => `Runs on the ${name} framework, with the apps you choose.`,
  nothingOffered: "What can be created here could not be read. Load the page again.",
  cannotNow: (name: string) => `This server cannot make a new ${name} instance now.`,
  /** why, by the server's code; another code: the server's own words */
  serverProblem: {
    server_version: () =>
      "This server's software is too old to keep the building of an instance away from the server's own network. An administrator can update it (the admin guide says to which version).",
    build_tool: () => "This server cannot build instances now. An administrator finds the reason in the panel's log.",
    memory: (needed: string, free: string) =>
      `Too little free memory: ${needed} are needed, ${free} are free. Pause instances nobody uses, or try again later. ${lower("FRAPPE_BUILD_MEMORY")}`,
    disk: (needed: string, free: string) =>
      `Too little free disk: ${needed} are needed, ${free} are free. Delete instances or backups that are no longer needed. ${lower("FRAPPE_BUILD_DISK_GB")}`,
  } as Record<string, (needed: string, free: string) => string>,
  appsText:
    "Pick a version and the apps to install. Sudoo.sh downloads their code, prepares it, starts the instance with its own database and gives it a link.",
  appsVersionHint: (name: string) => `The ${name} version. The releases below belong to it.`,
  apps: "Apps",
  appsHint: "Installed in this order, each at the release or branch you choose.",
  appRequired: "Part of every instance.",
  releaseOf: (name: string) => `Release of ${ltr(name)}`,
  noReleases: "Its releases could not be read. Try again in a few minutes.",
  tryAgain: "Try again",
  addApp: "Add an app from a repository",
  appAddress: "Repository address",
  appAddressHint: "The https:// address. The panel must be able to read it.",
  appName: "App name",
  appNameHint: "As its code calls it: small letters, digits and underscores.",
  appTwice: "This app is in the list already.",
  removeApp: "Remove this app",
  nameAndProject: "Name and project",
  nameHint: "Suggested. You can change it.",
  appsTime:
    "The first instance with these apps can take half an hour. The next ones with the same apps take a few minutes.",
  creatingAppsText: "The first time can take half an hour; follow it live.",
  startWith: "Start with",
  startEmpty: "A new, empty instance",
  startEmptyText: "Choose the version and the apps.",
  startCopy: "A safe copy of production",
  startCopyText: "Production's data, version and apps.",
  copyNone: "There is no production instance you can copy.",
  copySource: "Production instance",
  copySourceHint: (project: string) =>
    project
      ? `It goes on running while it is copied. The copy joins its project, ${isolate(project)}.`
      : "It goes on running while it is copied.",
  copySafe: "What reaches out is switched off before the copy starts",
  copySafeText:
    "E-mail, notifications, webhooks, payments, integrations, server scripts, sign-ins through other services and API keys, unless an administrator chose to keep one of them on. The copy cannot reach other services, unless an administrator allowed it. The copy gets its own administrator password. Your users' names and records are in it, so give access with care.",
  copyTime: "How long it takes depends on how much data production has.",
  capacity: {
    blocked: (limit: number, running: number) =>
      `This server runs at most ${limit} instances at once, and ${running} are running or starting. Pause one first.`,
    why: "Why",
  },
};

const ar: typeof en = {
  title: "بيئة جديدة",
  text: "اختر فرعًا، أو Odoo مجرّدًا، وتطبيقات Odoo المطلوب تثبيتها. ينزّل Sudoo.sh الشيفرة، ويشغّل Odoo بقاعدة بيانات خاصة به، ويثبّت وحداتك، ويمنحه رابطًا.",
  limitReached: "بلغت البيئات حدّها الأقصى. احذف بيئة أولًا.",
  cooldown: (minutes, when) => `بيئة واحدة كل ${minutes} دقيقة: يمكنك إنشاء التالية ${when}.`,
  code: "الشيفرة",
  fromRepository: "من مستودع",
  fromRepositoryText: "فرع من مستودعك على GitHub، مع وحداته.",
  plain: "Odoo مجرّد (دون مستودع)",
  plainText: "Odoo الرسمي فقط. لا شيفرة لتحديثها.",
  name: "الاسم",
  willBe: (name, database) => ["سيكون ", name, " · قاعدة البيانات ", database],
  suggestedPlain: "مقترح من إصدار Odoo ونسخته. يمكنك تغييره.",
  project: "المشروع",
  projectHint: "كل بيئة تنتمي إلى مشروع. اختر مشروعًا، أو أنشئ مشروعًا جديدًا.",
  projectNew: "مشروع جديد",
  projectNewName: "اسم المشروع الجديد",
  projectNewPlaceholder: "عروض المبيعات",
  suggestedRepository: "مقترح من المستودع والفرع. يمكنك تغييره.",
  repository: "مستودع GitHub",
  checking: "جارٍ فحص المستودع…",
  branchesFound: (n) =>
    n === 1 ? "عُثر على فرع واحد" : n === 2 ? "عُثر على فرعين" : n <= 10 ? `عُثر على ${n} فروع` : `عُثر على ${n} فرعًا`,
  repositoryHint: "ابحث في مستودعاتك، أو الصق https://github.com/owner/repository",
  branch: "الفرع",
  cannotRead: (link) => [
    "لا يستطيع الخادم قراءة كل المستودعات. للمستودعات الخاصة، امنح اللوحة صلاحية الوصول من ",
    link,
    ".",
  ],
  githubAccess: "الوصول إلى الشيفرة",
  version: "الإصدار",
  communityAndEnterprise: "Community وEnterprise",
  loadingVersions: "جارٍ تحميل الإصدارات",
  edition: "الإصدار",
  communityText: "نسخة Odoo المجانية.",
  enterpriseText: "مع تطبيقات Enterprise وواجهتها.",
  enterpriseMissing: (version) => `غير متاحة للإصدار ${ltr(version)} على هذا الخادم.`,
  thisVersion: "هذا الإصدار",
  stage: "المرحلة",
  fromBackup: "ابدأ من نسخة احتياطية",
  optional: "اختياري",
  useBackup: "استخدم نسخة احتياطية",
  backupText: (version) =>
    `تبدأ البيئة الجديدة ببيانات هذه النسخة الاحتياطية بدلًا من قاعدة بيانات فارغة. تناسبها نسخ Odoo ${ltr(version)} فقط.`,
  backupNeutralised:
    "تُحيَّد البيانات، حتى إن كانت لبيئة محذوفة بالاسم نفسه: لا يُرسل أي بريد ولا تعمل الإجراءات المجدولة حتى تعيد تفعيلها في Odoo.",
  keepData: "أبقِ البيانات كما هي",
  keepDataHint: (name) => `هذه إعادة للبيئة المحذوفة ${ltr(name)}. عند الإيقاف تُحيَّد بياناتها.`,
  keepDataOn:
    "يعمل البريد الصادر والإجراءات المجدولة ومزودو الدفع والتكاملات كما كانت فور بدء البيئة. اختر هذا فقط إن لم تكن بيئة أخرى تعمل بالبيانات نفسها.",
  keepDataOnElsewhere:
    "تعمل الإجراءات المجدولة ومزودو الدفع والتكاملات كما كانت فور بدء البيئة. ويتبع بريدها قاعدة بيئات التجهيز والتطوير. اختر هذا فقط إن لم تكن بيئة أخرى تعمل بالبيانات نفسها.",
  keepDataNot: {
    name: (name) => `لإعادة ${ltr(name)} ببياناتها كما كانت، أعطِ البيئة الجديدة هذا الاسم. عندها يمكنك اختيار ذلك هنا.`,
    project: (name) => `لا يمكن إبقاء بيانات ${ltr(name)} كما كانت إلا في المشروع الذي كانت فيه. أما هنا فتُحيَّد.`,
    stage: (name) =>
      `كانت ${ltr(name)} بيئة إنتاج، ولا يمكن إبقاء بياناتها كما كانت إلا في مرحلة الإنتاج. أما هنا فتُحيَّد.`,
    masked: "يُخفي هذا المشروع البيانات الشخصية في هذه المرحلة، ولذلك تُحيَّد البيانات وتُخفى.",
  },
  options: "الخيارات",
  installMissing: "ثبّت وحدات المستودع التي تنقص النسخة الاحتياطية",
  install: "ثبّت وحدات المستودع",
  demo: "حمّل البيانات التجريبية",
  autoUpdate: "اجلب الشيفرة الجديدة تلقائيًا",
  productionNote: "بيئة الإنتاج لا تتوقف مؤقتًا ولا تُحذف تلقائيًا أبدًا، وتُنسخ احتياطيًا كل يوم.",
  autoPause: "أوقفها مؤقتًا حين لا يستخدمها أحد",
  installHint: "عند التشغيل: تُثبَّت وحدات مستودعك في قاعدة البيانات الجديدة. عند الإيقاف: تبدأ بأساس Odoo فقط.",
  installMissingHint:
    "عند التشغيل: تُثبَّت بعد الاستعادة وحدات المستودع التي ليست في النسخة الاحتياطية. عند الإيقاف: لا يوجد إلا ما تحويه النسخة.",
  demoHint: "عند التشغيل: تُحمَّل سجلات Odoo التجريبية. عند الإيقاف: تبدأ قاعدة البيانات دون سجلات تجريبية.",
  autoUpdateHint: "عند التشغيل: يحدّث كل دفع إلى الفرع هذه البيئة تلقائيًا. عند الإيقاف: لا تتغير إلا حين تطلب ذلك.",
  autoPauseHint: "عند التشغيل: تتوقف بعد مدة دون استخدام وتعمل من جديد حين يفتحها أحد. عند الإيقاف: تبقى تعمل.",
  branchHint: "تعمل البيئة بآخر إيداع في هذا الفرع.",
  versionHint: "إصدار Odoo الذي تُنشأ به قاعدة البيانات الجديدة.",
  versionFromBranch: "الإصدار المذكور في اسم الفرع. يمكنك تغييره.",
  lifetime: "مدة البقاء",
  lifetimeHint: "تُحذف بعدها، بعد أخذ نسخة احتياطية أولًا.",
  days: (n) => (n <= 10 ? `${n} أيام` : `${n} يومًا`),
  keep: "أبقها حتى تُحذف يدويًا",
  create: "أنشئ البيئة",
  onServer: (n, max) => `${n} من ${max} على هذا الخادم`,
  yours: (n, max) => `${n} من ${max} لك`,
  running: (n, max) => `${n} من ${max} تعمل (دون الإنتاج)`,
  creating: (name) => `جارٍ إنشاء ${ltr(name)}`,
  creatingText: "يستغرق ذلك بضع دقائق؛ تابعه مباشرةً.",
  notCreated: "لم تُنشأ",
  runs: "ما الذي تشغّله",
  runsOdoo: "وحداتك من GitHub، أو Odoo الرسمي.",
  runsApps: (name) => `يعمل على إطار ${ltr(name)}، مع التطبيقات التي تختارها.`,
  nothingOffered: "تعذّرت قراءة ما يمكن إنشاؤه هنا. أعد تحميل الصفحة.",
  cannotNow: (name) => `لا يستطيع هذا الخادم إنشاء بيئة ${ltr(name)} جديدة الآن.`,
  serverProblem: {
    server_version: () =>
      "برمجيات هذا الخادم أقدم من أن تعزل بناء البيئة عن شبكة الخادم نفسه. يستطيع مدير النظام تحديثها (يذكر دليل المدير الإصدار المطلوب).",
    build_tool: () => "لا يستطيع هذا الخادم بناء البيئات الآن. يجد مدير النظام السبب في سجل اللوحة.",
    memory: (needed, free) =>
      `الذاكرة المتاحة قليلة: يلزم ${needed}، والمتاح ${free}. أوقف مؤقتًا بيئات لا يستخدمها أحد، أو حاول لاحقًا. ${lowerAr("FRAPPE_BUILD_MEMORY")}`,
    disk: (needed, free) =>
      `مساحة القرص المتاحة قليلة: يلزم ${needed}، والمتاح ${free}. احذف بيئات أو نسخًا احتياطية لم تعد لازمة. ${lowerAr("FRAPPE_BUILD_DISK_GB")}`,
  },
  appsText:
    "اختر الإصدار والتطبيقات المطلوب تثبيتها. ينزّل Sudoo.sh شيفرتها ويجهّزها، ويشغّل البيئة بقاعدة بيانات خاصة بها، ويمنحها رابطًا.",
  appsVersionHint: (name) => `إصدار ${ltr(name)}. الإصدارات الفرعية أدناه تابعة له.`,
  apps: "التطبيقات",
  appsHint: "تُثبَّت بهذا الترتيب، كلٌّ منها بالإصدار أو الفرع الذي تختاره.",
  appRequired: "جزء من كل بيئة.",
  releaseOf: (name) => `إصدار ${ltr(name)}`,
  noReleases: "تعذّرت قراءة إصداراته. حاول مجددًا بعد بضع دقائق.",
  tryAgain: "حاول مجددًا",
  addApp: "أضف تطبيقًا من مستودع",
  appAddress: "عنوان المستودع",
  appAddressHint: "العنوان الذي يبدأ بـ ⁦https://⁩. يجب أن تستطيع اللوحة قراءته.",
  appName: "اسم التطبيق",
  appNameHint: "كما تسمّيه شيفرته: أحرف لاتينية صغيرة وأرقام وشرطات سفلية.",
  appTwice: "هذا التطبيق موجود في القائمة.",
  removeApp: "أزل هذا التطبيق",
  nameAndProject: "الاسم والمشروع",
  nameHint: "اسم مقترح. يمكنك تغييره.",
  appsTime: "قد تستغرق أول بيئة بهذه التطبيقات نصف ساعة. وتستغرق التالية بالتطبيقات نفسها بضع دقائق.",
  creatingAppsText: "قد تستغرق المرة الأولى نصف ساعة؛ تابعها مباشرةً.",
  startWith: "ابدأ بـ",
  startEmpty: "بيئة جديدة فارغة",
  startEmptyText: "اختر الإصدار والتطبيقات.",
  startCopy: "نسخة آمنة من بيئة الإنتاج",
  startCopyText: "بيانات بيئة الإنتاج وإصدارها وتطبيقاتها.",
  copyNone: "لا توجد بيئة إنتاج يمكنك نسخها.",
  copySource: "بيئة الإنتاج",
  copySourceHint: (project) =>
    project
      ? `تستمر في العمل أثناء نسخها. وتنضم النسخة إلى مشروعها ${isolate(project)}.`
      : "تستمر في العمل أثناء نسخها.",
  copySafe: "يُوقَف ما يتصل بالخارج قبل أن تبدأ النسخة",
  copySafeText:
    "البريد الإلكتروني والإشعارات وخطافات الويب والمدفوعات وعمليات التكامل ونصوص الخادم البرمجية وتسجيل الدخول عبر خدمات أخرى ومفاتيح API، ما لم يختر مسؤول إبقاء شيء منها. ولا تستطيع النسخة الاتصال بخدمات أخرى، ما لم يسمح مسؤول بذلك. وتحصل النسخة على كلمة مرور خاصة بمديرها. وفيها أسماء مستخدميك وسجلاتهم، فامنح الوصول إليها بحذر.",
  copyTime: "تعتمد المدة على حجم بيانات بيئة الإنتاج.",
  capacity: {
    blocked: (limit, running) =>
      `يشغّل هذا الخادم ${limit} بيئات على الأكثر في وقت واحد، وعدد العاملة أو قيد التشغيل الآن ${running}. أوقف واحدة مؤقتًا أولًا.`,
    why: "لماذا",
  },
};

export default { en, ar };
