/** Build options (Odoo.sh's "Behaviour upon new commits" and "New build options"): a branch's Branch settings tab and
 *  the project's defaults for development branches. A build is "بناء", a commit "إيداع", a test suite "مجموعة الاختبارات". */
import { ltr } from "./plural.ts";

const en = {
  tab: "Branch settings",
  loading: "Reading the branch's settings…",
  notRead: "The branch's settings could not be read.",
  saved: "Saved",
  notSaved: "Not saved",
  production:
    "Production always takes new commits through the safe update: a backup first, the changed modules upgraded, and the previous build put back if anything fails. It never builds from scratch and never runs tests on its database.",
  stagingNote:
    "Staging is built from a neutralised copy of production, so module installation and demo data do not apply here.",
  readOnly: "You may see these settings; changing them needs the Manage projects permission.",
  changedBy: (who: string, when: string) => `Changed by ${who} ${when}`,
  // where a value comes from
  source: {
    branch: "This branch",
    project: "Project default",
    panel: "Panel setting",
    production: "Fixed for production",
    module_install: "Off with every module",
    empty_list: "No modules listed",
    empty_tags: "No test tags",
    empty_paths: "No submodules listed",
  },
  sourceHint: {
    branch: "Set for this branch only.",
    project: "Follows the project's Development branches defaults.",
    panel: "Follows the panel's setting (Settings, Projects).",
    production: "Production always updates safely and runs no tests.",
    module_install: "Odoo's test suites do not run when every module is installed.",
    empty_list: "The list of modules is empty, so the repository's modules are installed.",
    empty_tags: "No test tags are set, so no tests run.",
    empty_paths: "No submodule is listed, so no submodule's modules are installed.",
  },
  reset: "Use the default again",
  // Behaviour upon new commits
  behaviour: "Behaviour upon new commits",
  behaviourText: "What happens when a commit is pushed to this branch on GitHub.",
  onNewCommit: {
    new_build: "New build",
    update: "Update",
    nothing: "Do nothing",
  },
  onNewCommitHelp: {
    development: {
      new_build:
        "Each new commit builds a new database from scratch with the branch's latest code. The previous database and its files are replaced.",
      update: "The new code goes into the same database; the changed modules are upgraded. Data you entered is kept.",
      nothing: "Nothing is built. The commit is noted in the branch's history; use Get latest code when you want it.",
    },
    staging: {
      new_build:
        "Each new commit rebuilds the branch from a new neutralised copy of production, then adds the new code.",
      update: "The new code goes into the same database; the changed modules are upgraded. Test data is kept.",
      nothing: "Nothing is built. The commit is noted in the branch's history; use Get latest code when you want it.",
    },
  },
  // New build options
  newBuild: "New build options",
  newBuildText:
    "How a new development database of this branch is made: a new instance, or a new build from scratch. Tests run on every build.",
  newBuildProject:
    "How a new development database is made in this project, and which tests every build runs. Each branch can change them in its Branch settings.",
  useDefaults: "Use the project's defaults",
  useDefaultsHint: "Clear it to give this branch settings of its own.",
  modules: "Modules to install in new instances",
  moduleInstall: {
    repository: "Install all the modules of the repository",
    all: "Install every Odoo module and the repository's (tests are off)",
    list: "Install only these modules",
    none: "Base installation only",
  },
  moduleInstallHint: {
    repository: "The usual choice: every module found in the branch's code.",
    all: "Localisations, test modules and hardware drivers are left out. Takes a while.",
    list: "Module names, separated by commas.",
    none: "Do not install any extra modules automatically. Enterprise keeps its interface.",
  },
  modulesLabel: "Modules",
  modulesPlaceholder: "sale_custom, stock_custom",
  modulesRequired: "Name at least one module.",
  submodules: "Modules of submodules",
  submoduleModules: {
    off: "Do not install them",
    all: "Install the modules of every submodule",
    chosen: "Install the modules of these submodules only",
  },
  submoduleModulesHint: {
    off: "The usual choice: submodules are on Odoo's addons path, only the repository's own modules are installed.",
    all: "Nested submodules included. A submodule such as a whole OCA repository can bring many modules.",
    chosen: "Their folders in the repository, separated by commas, as .gitmodules names them.",
  },
  submodulesExact:
    "Install only these modules and Base installation only install exactly what they say, so this choice waits.",
  submodulePathsLabel: "Submodule folders",
  submodulePathsPlaceholder: "car_rent, oca/web",
  submodulePathsRequired: "Name at least one submodule folder.",
  updateMode: "Apply code updates",
  updateModeText:
    "How a new commit that needs no module upgrade reaches the instance. Changes that need an upgrade follow Apply upgrades below.",
  updateModes: {
    server: "Use the server's setting",
    seamless: "Seamless",
    restart: "Restart",
  },
  updateModeHint: {
    server: "What the administrator chose for this stage in Settings.",
    seamless: "The new code starts beside the running one and visitors are switched over: no restart page.",
    restart: "Odoo restarts on the new code; visitors see a short update page.",
  },
  upgradeMode: "Apply upgrades",
  upgradeModeText: "How a new commit that needs a module upgrade reaches the instance.",
  upgradeModes: {
    server: "Use the server's setting",
    rehearse_then_hold: "Rehearse, then hold visitors",
    restart: "Restart",
  },
  upgradeModeHint: {
    server: "What the administrator chose for this stage in Settings.",
    rehearse_then_hold:
      "The upgrade is tried on a copy of the data first; then visitors wait a moment while it is applied.",
    restart: "Odoo stops, upgrades and starts; visitors see an update page meanwhile.",
  },
  longUpgrade: "Long upgrades",
  longUpgradeText: "What an upgrade does when its rehearsal took longer than the server's limit.",
  longUpgrades: {
    server: "Use the server's setting",
    ask: "Ask",
    proceed: "Proceed",
  },
  longUpgradeHint: {
    server: "What the administrator chose for this stage in Settings.",
    ask: "It waits as Ready to apply, with Apply now and Apply at.",
    proceed: "It is applied at once after the rehearsal.",
  },
  whenFull: "When the server is full",
  whenFullText:
    "What a seamless update does while the server has no memory for its second copy of Odoo. It waits in the deploy queue meanwhile.",
  whenFulls: {
    server: "Use the server's setting",
    wait: "Wait for room",
    wait_then_restart: "Wait, then restart",
    restart: "Restart at once",
  },
  whenFullHint: {
    server: "What the administrator chose for this stage in Settings.",
    wait: "It waits until there is room. An admin can still choose Update now with a restart.",
    wait_then_restart: "It waits up to the server's limit, then updates with a short restart.",
    restart: "It updates with a short restart at once, without a second copy.",
  },
  tests: "Test suite",
  testSuite: {
    off: "No tests",
    selection: "Run the tests of the installed modules",
    custom: "Custom test tags",
  },
  testSuiteHint: {
    off: "Builds are faster; nothing is tested.",
    selection: "The tests of the repository's modules that are installed, as Odoo.sh does.",
    custom: "Odoo's --test-tags syntax, such as /sale_custom,-slow.",
  },
  tagsLabel: "Test tags",
  tagsPlaceholder: "/sale_custom,-slow",
  tagsRequired: "Write at least one test tag.",
  tagsDocs: "How test tags work",
  testsOffAll: "Tests are off while every Odoo module is installed.",
  demo: "Demo data",
  demoLabel: "Load Odoo's demo data",
  demoHint: "New development databases get Odoo's sample customers, products and orders.",
  requirements: "Python requirements",
  requirementsLabel: "Install requirements.txt on each build",
  requirementsHint:
    "The Python libraries of the code's requirements.txt files (the repository's root, each module and submodules) are installed for this instance before Odoo starts.",
  // the project's card
  projectCard: "Development branches defaults",
  stagingTests: "Run the tests on staging too",
  stagingTestsHint: "On a throw-away copy of the staging database, so the data testers work with is never touched.",
  commitStatuses: "Report builds on GitHub",
  commitStatusesHint:
    "Each build's result appears next to its commit and in pull requests (sudoo/development, sudoo/staging).",
  commitStatusesOff: "The GitHub App may not write commit statuses in this repository yet.",
  commitStatusesHow: "How to allow it",
  followsPanel: "Follows the panel's setting",
  setForProject: "Set for this project",
  noModules: (n: number) => (n === 1 ? "1 module" : `${n} modules`),
  branchOf: (branch: string) => `Settings of ${ltr(branch)}`,
};

const ar: typeof en = {
  tab: "إعدادات الفرع",
  loading: "جارٍ قراءة إعدادات الفرع…",
  notRead: "تعذّرت قراءة إعدادات الفرع.",
  saved: "حُفظ",
  notSaved: "لم يُحفظ",
  production:
    "يأخذ الإنتاج الإيداعات الجديدة دائمًا عبر التحديث الآمن: نسخة احتياطية أولًا، ثم ترقية الوحدات المتغيّرة، وإعادة البناء السابق إن فشل شيء. ولا يُبنى من الصفر أبدًا ولا تُشغَّل الاختبارات على قاعدة بياناته.",
  stagingNote: "يُبنى التجهيز من نسخة محيّدة من الإنتاج، لذا لا ينطبق هنا تثبيت الوحدات ولا البيانات التجريبية.",
  readOnly: "يمكنك رؤية هذه الإعدادات؛ ويحتاج تغييرها إلى صلاحية إدارة المشاريع.",
  changedBy: (who, when) => `غيّرها ${who} ${when}`,
  source: {
    branch: "هذا الفرع",
    project: "افتراضي المشروع",
    panel: "إعداد اللوحة",
    production: "ثابت للإنتاج",
    module_install: "متوقفة مع كل الوحدات",
    empty_list: "لا وحدات مذكورة",
    empty_tags: "لا وسوم اختبار",
    empty_paths: "لا وحدات فرعية مذكورة",
  },
  sourceHint: {
    branch: "محدّد لهذا الفرع وحده.",
    project: "يتبع القيم الافتراضية لفروع التطوير في المشروع.",
    panel: "يتبع إعداد اللوحة (الإعدادات، المشاريع).",
    production: "يُحدَّث الإنتاج دائمًا بأمان ولا تُشغَّل عليه اختبارات.",
    module_install: "لا تُشغَّل مجموعات اختبارات Odoo عند تثبيت كل الوحدات.",
    empty_list: "قائمة الوحدات فارغة، لذا تُثبَّت وحدات المستودع.",
    empty_tags: "لم تُحدَّد وسوم اختبار، لذا لا تُشغَّل اختبارات.",
    empty_paths: "لم تُذكر أي وحدة فرعية، لذا لا تُثبَّت وحدات أي وحدة فرعية.",
  },
  reset: "العودة إلى القيمة الافتراضية",
  behaviour: "السلوك عند الإيداعات الجديدة",
  behaviourText: "ما يحدث عند دفع إيداع إلى هذا الفرع في GitHub.",
  onNewCommit: {
    new_build: "بناء جديد",
    update: "تحديث",
    nothing: "لا شيء",
  },
  onNewCommitHelp: {
    development: {
      new_build:
        "كل إيداع جديد يبني قاعدة بيانات جديدة من الصفر بأحدث شيفرة للفرع، وتُستبدل قاعدة البيانات السابقة وملفاتها.",
      update: "تدخل الشيفرة الجديدة إلى قاعدة البيانات نفسها وتُرقّى الوحدات المتغيّرة، وتبقى البيانات التي أدخلتها.",
      nothing: "لا يُبنى شيء. يُسجَّل الإيداع في سجل الفرع؛ استخدم جلب أحدث شيفرة متى أردته.",
    },
    staging: {
      new_build: "كل إيداع جديد يعيد بناء الفرع من نسخة محيّدة جديدة من الإنتاج، ثم يضيف الشيفرة الجديدة.",
      update: "تدخل الشيفرة الجديدة إلى قاعدة البيانات نفسها وتُرقّى الوحدات المتغيّرة، وتبقى بيانات الاختبار.",
      nothing: "لا يُبنى شيء. يُسجَّل الإيداع في سجل الفرع؛ استخدم جلب أحدث شيفرة متى أردته.",
    },
  },
  newBuild: "خيارات البناء الجديد",
  newBuildText:
    "كيف تُنشأ قاعدة بيانات تطوير جديدة لهذا الفرع: بيئة جديدة، أو بناء جديد من الصفر. وتُشغَّل الاختبارات في كل بناء.",
  newBuildProject:
    "كيف تُنشأ قاعدة بيانات تطوير جديدة في هذا المشروع، وما الاختبارات التي يشغّلها كل بناء. ويمكن لكل فرع تغييرها من إعدادات الفرع.",
  useDefaults: "استخدام القيم الافتراضية للمشروع",
  useDefaultsHint: "ألغِ التحديد لتعطي هذا الفرع إعدادات خاصة به.",
  modules: "الوحدات المطلوب تثبيتها في البيئات الجديدة",
  moduleInstall: {
    repository: "تثبيت كل وحدات المستودع",
    all: "تثبيت كل وحدات Odoo ووحدات المستودع (دون اختبارات)",
    list: "تثبيت هذه الوحدات فقط",
    none: "التثبيت الأساسي فقط",
  },
  moduleInstallHint: {
    repository: "الخيار المعتاد: كل وحدة موجودة في شيفرة الفرع.",
    all: "تُستثنى الحزم المحلية ووحدات الاختبار وبرامج تشغيل الأجهزة. ويستغرق ذلك وقتًا.",
    list: "أسماء الوحدات، مفصولة بفواصل.",
    none: "لا تُثبَّت وحدات إضافية تلقائيًا. يحتفظ إصدار Enterprise بواجهته.",
  },
  modulesLabel: "الوحدات",
  modulesPlaceholder: "sale_custom, stock_custom",
  modulesRequired: "اذكر وحدة واحدة على الأقل.",
  submodules: "وحدات الوحدات الفرعية",
  submoduleModules: {
    off: "عدم تثبيتها",
    all: "تثبيت وحدات كل الوحدات الفرعية",
    chosen: "تثبيت وحدات هذه الوحدات الفرعية فقط",
  },
  submoduleModulesHint: {
    off: "الخيار المعتاد: الوحدات الفرعية موجودة في مسار إضافات Odoo، وتُثبَّت وحدات المستودع نفسه فقط.",
    all: "بما فيها الوحدات الفرعية المتداخلة. قد تجلب وحدة فرعية مثل مستودع OCA كامل وحدات كثيرة.",
    chosen: "مجلداتها في المستودع كما يسمّيها ملف ⁦.gitmodules⁩، مفصولة بفواصل.",
  },
  submodulesExact: "خيارا تثبيت هذه الوحدات فقط والتثبيت الأساسي فقط يثبّتان ما يذكرانه بالضبط، لذا ينتظر هذا الخيار.",
  submodulePathsLabel: "مجلدات الوحدات الفرعية",
  submodulePathsPlaceholder: "car_rent, oca/web",
  submodulePathsRequired: "اذكر مجلد وحدة فرعية واحدًا على الأقل.",
  updateMode: "تطبيق تحديثات الشيفرة",
  updateModeText:
    "كيف يصل إيداع جديد لا يحتاج إلى ترقية وحدات إلى البيئة. التغييرات التي تحتاج إلى ترقية تتبع تطبيق الترقيات أدناه.",
  updateModes: {
    server: "استخدم إعداد الخادم",
    seamless: "سلس",
    restart: "إعادة تشغيل",
  },
  updateModeHint: {
    server: "ما اختاره المسؤول لهذه المرحلة في الإعدادات.",
    seamless: "تبدأ الشيفرة الجديدة بجانب الشيفرة العاملة ويُنقل الزوار إليها: دون صفحة إعادة تشغيل.",
    restart: "يُعاد تشغيل Odoo على الشيفرة الجديدة؛ ويرى الزوار صفحة تحديث قصيرة.",
  },
  upgradeMode: "تطبيق الترقيات",
  upgradeModeText: "كيف يصل إيداع جديد يحتاج إلى ترقية وحدات إلى البيئة.",
  upgradeModes: {
    server: "استخدم إعداد الخادم",
    rehearse_then_hold: "جرّب ثم أمهِل الزوار",
    restart: "إعادة تشغيل",
  },
  upgradeModeHint: {
    server: "ما اختاره المسؤول لهذه المرحلة في الإعدادات.",
    rehearse_then_hold: "تُجرَّب الترقية أولًا على نسخة من البيانات، ثم ينتظر الزوار لحظة أثناء تطبيقها.",
    restart: "يتوقف Odoo ويترقّى ويبدأ، ويرى الزوار صفحة تحديث أثناء ذلك.",
  },
  longUpgrade: "الترقيات الطويلة",
  longUpgradeText: "ما تفعله الترقية حين تستغرق تجربتها أكثر من حد الخادم.",
  longUpgrades: {
    server: "استخدم إعداد الخادم",
    ask: "اسأل",
    proceed: "تابِع",
  },
  longUpgradeHint: {
    server: "ما اختاره المسؤول لهذه المرحلة في الإعدادات.",
    ask: "تنتظر بحالة جاهز للتطبيق، مع طبّق الآن وطبّق في.",
    proceed: "تُطبَّق فورًا بعد التجربة.",
  },
  whenFull: "حين يمتلئ الخادم",
  whenFullText:
    "ما يفعله التحديث السلس حين لا تكفي ذاكرة الخادم لنسخته الثانية من Odoo. وينتظر في طابور النشر أثناء ذلك.",
  whenFulls: {
    server: "استخدم إعداد الخادم",
    wait: "انتظر المتّسع",
    wait_then_restart: "انتظر ثم أعد التشغيل",
    restart: "أعد التشغيل فورًا",
  },
  whenFullHint: {
    server: "ما اختاره المسؤول لهذه المرحلة في الإعدادات.",
    wait: "ينتظر حتى يتوفر المتّسع. ويبقى للمسؤول أن يختار حدّث الآن بإعادة تشغيل.",
    wait_then_restart: "ينتظر حتى حد الخادم، ثم يُحدَّث بإعادة تشغيل قصيرة.",
    restart: "يُحدَّث فورًا بإعادة تشغيل قصيرة، دون نسخة ثانية.",
  },
  tests: "مجموعة الاختبارات",
  testSuite: {
    off: "دون اختبارات",
    selection: "تشغيل اختبارات الوحدات المثبّتة",
    custom: "وسوم اختبار مخصّصة",
  },
  testSuiteHint: {
    off: "الأبنية أسرع، ولا يُختبر شيء.",
    selection: "اختبارات وحدات المستودع المثبّتة، كما يفعل Odoo.sh.",
    custom: "صيغة ⁦--test-tags⁩ في Odoo، مثل ⁦/sale_custom,-slow⁩.",
  },
  tagsLabel: "وسوم الاختبار",
  tagsPlaceholder: "/sale_custom,-slow",
  tagsRequired: "اكتب وسم اختبار واحدًا على الأقل.",
  tagsDocs: "كيف تعمل وسوم الاختبار",
  testsOffAll: "تتوقف الاختبارات ما دامت كل وحدات Odoo مثبّتة.",
  demo: "البيانات التجريبية",
  demoLabel: "تحميل بيانات Odoo التجريبية",
  demoHint: "تحصل قواعد بيانات التطوير الجديدة على عملاء ومنتجات وطلبات Odoo النموذجية.",
  requirements: "متطلبات Python",
  requirementsLabel: "تثبيت requirements.txt مع كل بناء",
  requirementsHint:
    "تُثبَّت مكتبات Python المذكورة في ملفات requirements.txt (جذر المستودع وكل وحدة والوحدات الفرعية) لهذه البيئة قبل تشغيل Odoo.",
  projectCard: "القيم الافتراضية لفروع التطوير",
  stagingTests: "تشغيل الاختبارات على التجهيز أيضًا",
  stagingTestsHint: "على نسخة مؤقتة من قاعدة بيانات التجهيز، فلا تُمسّ البيانات التي يعمل عليها المختبرون أبدًا.",
  commitStatuses: "عرض نتائج الأبنية في GitHub",
  commitStatusesHint: "تظهر نتيجة كل بناء بجانب إيداعه وفي طلبات الدمج (⁦sudoo/development⁩ و⁦sudoo/staging⁩).",
  commitStatusesOff: "لا يملك تطبيق GitHub بعد إذنًا بكتابة حالات الإيداع في هذا المستودع.",
  commitStatusesHow: "كيف تسمح بذلك",
  followsPanel: "يتبع إعداد اللوحة",
  setForProject: "محدّد لهذا المشروع",
  noModules: (n) => (n === 1 ? "وحدة واحدة" : n === 2 ? "وحدتان" : n <= 10 ? `${n} وحدات` : `${n} وحدة`),
  branchOf: (branch) => `إعدادات ${ltr(branch)}`,
};

export default { en, ar };
