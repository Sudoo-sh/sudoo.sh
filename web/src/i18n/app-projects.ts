/** Projects whose repository is one app (ERPNext): connecting one, and the version and other apps of its new instances.
 *  "App" is "تطبيق", "release" is "إصدار", "version" is "نسخة رئيسية" or its number. */

type Values = Record<string, string>;

const en = {
  connect: {
    title: "Connect a repository",
    text: (runs: string) =>
      `The repository holds your own app for ${runs}, at its root. Every branch of it can then run as an instance, with ${runs} and the other apps beside it.`,
    hint: "Owner/repository, or its address on GitHub. A private one needs the GitHub App or a deploy key first.",
    keepsNone:
      "The project's instances stay as they are, listed apart from the branches. Nothing restarts and nothing is deleted.",
    adopts: "These instances run the app from a branch already, so they become that branch's:",
    adoptsKeep: "They keep running, with the same address. The other instances stay as they are.",
    connect: "Connect",
    cancel: "Cancel",
    done: "Repository connected",
    noRepository: "This project has no repository yet.",
    button: "Connect a repository",
  },
  found: {
    reading: "Reading the repository…",
    app: "App in this repository",
    supports: (versions: string) => `Works with version ${versions}`,
    supportsUnknown: "It does not say which versions it works with.",
    cannot: "This repository cannot be used",
    again: "Look again",
  },
  code: {
    title: "Version and apps",
    text: "What new instances of this project get. Instances that exist keep what they have.",
    version: "Version",
    apps: "Apps beside your own",
    own: "from the branch",
    release: (app: string) => `Release of ${app}`,
    required: "always there",
    needed: "your app needs it",
    noReleases: "Its releases could not be read.",
    add: "Add an app",
    remove: (app: string) => `Leave out ${app}`,
    save: "Save",
    saved: "Saved",
    notSaved: "Not saved",
    unchanged: "Nothing changed yet.",
  },
  branch: {
    none: "An instance runs this branch's newest commit of your app, with the version and the other apps the project chose.",
    title: "What this branch runs",
    text: "Your app follows this branch. The other apps stay at their releases until someone chooses newer ones in the instance's menu.",
    production:
      "Production gets new code only when a person asks for it: a backup is made first, and it goes back to the old code when something fails.",
    manual: "A push does not update the instance by itself yet. Use Get latest code after a push.",
    projectCode: "Version and apps of new instances",
  },
  create: {
    title: (branch: string) => `New instance of ${branch}`,
    text: (stage: string, runs: string) => `A ${stage.toLowerCase()} instance with ${runs}.`,
    fresh: "It starts empty, with the setup of a new site.",
    production: "It starts empty, with the production rules: it is kept, backed up every day, and sends real e-mail.",
    staging: (production: string) =>
      `It starts with a safe copy of ${production}'s data, and with production's releases of the other apps. What reaches other people or services is switched off first. Then it gets this branch's code.`,
    without:
      "Staging copies production's data, and this project has no production instance yet. Create that one first.",
    time: "Building the code can take a while the first time.",
    name: "Name",
    nameHint: "Suggested from the repository and the branch. You can change it.",
    create: "Create instance",
    cancel: "Cancel",
  },
  /** what a change of the app needs when it goes to another branch (AppChangeNeeds) */
  change: {
    title: "The data",
    no: "The change does not need the data to be migrated.",
    unsure: "The data may have to be migrated.",
    yes: "The data is migrated.",
    because: "Because of these files:",
    stops: "The instance is stopped while that runs, with a backup first.",
    unknown: "What the change needs could not be looked at.",
    conflicts: "These files still have merge conflicts in them:",
    afterMerge: "After the merge, get the latest code on the target branch's instance.",
  },
  /** "Use this branch for production" */
  switch: {
    step1: "The branch's code is built while production serves. If that fails, nothing else happens.",
    step2: "Production stops when its data has to be migrated, and a fresh backup is made.",
    step3: (branch: string) => `Your app changes to the code of ${branch}. The other apps stay as they are.`,
    step4: "The data is migrated when the new code needs it.",
    step5: "Production starts on the new code and must answer.",
  },
  /** why a repository or a branch cannot be used, by the server's code (src/sudoo/projects/repository_app.py) */
  refusals: {
    repository_empty: () => "This repository is empty. Push the app to it first.",
    app_none: () =>
      "This repository is not a Frappe app. A project's repository holds one app at its root: a folder with the app's name that has a hooks.py.",
    app_deeper: () =>
      "This repository has its app in a folder further down. A project's repository holds one app at its root.",
    app_several: (v: Values) => `This repository holds ${v.count} apps. A project's repository holds one, at its root.`,
    app_name: () =>
      "The name of the app cannot be used. It has to begin with a small letter and may have small letters, digits and underscores, at most 60.",
    app_official: (v: Values) =>
      `This repository is ${v.app} itself. Connect the repository of your own app; the project chooses the release of the others.`,
    app_no_package: () =>
      "This repository has no pyproject.toml or setup.py at its root, so its app cannot be installed.",
    app_two_names: (v: Values) =>
      `The app has two names: its code is in the folder ${v.app}, but ${v.file} gives it another one.`,
    app_versions_unreadable: () =>
      "The versions this app works with cannot be read. Its pyproject.toml names them under [tool.bench.frappe-dependencies].",
    app_versions_none: () =>
      "This app works with no version of Frappe that this panel can run, as its pyproject.toml says.",
    app_toml: () => "The pyproject.toml of this app cannot be read. Correct it, push it, and try again.",
    app_not_offered: (v: Values) => `${v.app} works with version ${v.supports}, and this panel offers ${v.offered}.`,
    app_version: (v: Values) => `${v.app} works with version ${v.supports}, not with ${v.version}.`,
    app_needs: (v: Values) => `${v.app} needs the app ${v.missing}, which is not among the project's apps.`,
    branch_name: () =>
      "This branch cannot run as an instance because of its name: only letters, digits and . _ / + - can be used, and it may not be named like a release.",
    branch_other_app: (v: Values) => `This branch holds the app ${v.app}, not ${v.wanted} as the project does.`,
    branch_version: (v: Values) =>
      `The app on this branch works with version ${v.supports}, and the instance would have ${v.version}.`,
  },
  settings: {
    newBranch:
      "Staging starts from a safe copy of production's data, when production has an instance and you may copy it; otherwise nothing starts. Development starts empty, with the project's version and apps.",
    check: "Checks every part of this project's link to GitHub. Nothing is changed.",
  },
  wizard: {
    text: "A project is one GitHub repository with your app; each of its branches can run as an instance.",
    repository: "Repository",
    project: "Project",
    create: "Create project",
    summary: "The panel only reads the repository. No instance is started.",
  },
};

const ar: typeof en = {
  connect: {
    title: "ربط مستودع",
    text: (runs) =>
      `يحتوي المستودع في جذره على تطبيقك الخاص لـ ${runs}. وعندها يمكن لكل فرع منه أن يعمل كبيئة، ومعه ${runs} والتطبيقات الأخرى.`,
    hint: "المالك/المستودع، أو عنوانه على GitHub. المستودع الخاص يحتاج أولًا إلى تطبيق GitHub أو مفتاح نشر.",
    keepsNone: "تبقى بيئات المشروع كما هي، وتُعرض بمعزل عن الفروع. لا يُعاد تشغيل شيء ولا يُحذف شيء.",
    adopts: "هذه البيئات تشغّل التطبيق من فرع بالفعل، فتصبح بيئات ذلك الفرع:",
    adoptsKeep: "تستمر في العمل بالعنوان نفسه. وتبقى البيئات الأخرى كما هي.",
    connect: "ربط",
    cancel: "إلغاء",
    done: "رُبط المستودع",
    noRepository: "هذا المشروع بلا مستودع حتى الآن.",
    button: "ربط مستودع",
  },
  found: {
    reading: "جارٍ قراءة المستودع…",
    app: "التطبيق في هذا المستودع",
    supports: (versions) => `يعمل مع النسخة ${versions}`,
    supportsUnknown: "لا يذكر النسخ التي يعمل معها.",
    cannot: "لا يمكن استخدام هذا المستودع",
    again: "القراءة مجددًا",
  },
  code: {
    title: "النسخة والتطبيقات",
    text: "ما تحصل عليه البيئات الجديدة في هذا المشروع. البيئات الموجودة تحتفظ بما لديها.",
    version: "النسخة",
    apps: "التطبيقات إلى جانب تطبيقك",
    own: "من الفرع",
    release: (app) => `إصدار ${app}`,
    required: "موجود دائمًا",
    needed: "يحتاجه تطبيقك",
    noReleases: "تعذرت قراءة إصداراته.",
    add: "إضافة تطبيق",
    remove: (app) => `استبعاد ${app}`,
    save: "حفظ",
    saved: "حُفظ",
    notSaved: "لم يُحفظ",
    unchanged: "لم يتغير شيء بعد.",
  },
  branch: {
    none: "تشغّل البيئة أحدث إيداع لتطبيقك في هذا الفرع، بالنسخة والتطبيقات الأخرى التي اختارها المشروع.",
    title: "ما يشغّله هذا الفرع",
    text: "يتبع تطبيقك هذا الفرع. وتبقى التطبيقات الأخرى على إصداراتها حتى يختار أحد إصدارات أحدث من قائمة البيئة.",
    production:
      "لا يحصل الإنتاج على شيفرة جديدة إلا حين يطلبها شخص: تُؤخذ نسخة احتياطية أولًا، ويعود إلى الشيفرة القديمة إذا فشل شيء.",
    manual: "لا يحدّث الدفع البيئة تلقائيًا بعد. استخدم جلب أحدث شيفرة بعد الدفع.",
    projectCode: "نسخة البيئات الجديدة وتطبيقاتها",
  },
  create: {
    title: (branch) => `بيئة جديدة للفرع ${branch}`,
    text: (stage, runs) => `بيئة ${stage} تعمل بـ ${runs}.`,
    fresh: "تبدأ فارغة، بإعداد موقع جديد.",
    production: "تبدأ فارغة وبقواعد الإنتاج: تُحفظ، وتُنسخ احتياطيًا كل يوم، وترسل بريدًا حقيقيًا.",
    staging: (production) =>
      `تبدأ بنسخة آمنة من بيانات ${production}، وبإصدارات التطبيقات الأخرى التي في الإنتاج. يُوقَف أولًا كل ما يصل إلى أشخاص أو خدمات أخرى، ثم تحصل على شيفرة هذا الفرع.`,
    without: "ينسخ التجهيز بيانات الإنتاج، وليس لهذا المشروع بيئة إنتاج بعد. أنشئها أولًا.",
    time: "قد يستغرق بناء الشيفرة وقتًا في المرة الأولى.",
    name: "الاسم",
    nameHint: "مقترح من المستودع والفرع، ويمكنك تغييره.",
    create: "إنشاء البيئة",
    cancel: "إلغاء",
  },
  change: {
    title: "البيانات",
    no: "لا يحتاج التغيير إلى ترحيل البيانات.",
    unsure: "قد تحتاج البيانات إلى ترحيل.",
    yes: "تُرحَّل البيانات.",
    because: "بسبب هذه الملفات:",
    stops: "تتوقف البيئة أثناء ذلك، بعد أخذ نسخة احتياطية.",
    unknown: "تعذر فحص ما يحتاجه التغيير.",
    conflicts: "ما زالت في هذه الملفات تعارضات دمج:",
    afterMerge: "بعد الدمج، اجلب أحدث شيفرة في بيئة الفرع المستهدف.",
  },
  switch: {
    step1: "تُبنى شيفرة الفرع والإنتاج يعمل. إذا فشل البناء، لا يحدث شيء آخر.",
    step2: "يتوقف الإنتاج إذا احتاجت بياناته إلى ترحيل، وتُؤخذ نسخة احتياطية جديدة.",
    step3: (branch) => `ينتقل تطبيقك إلى شيفرة ${branch}. وتبقى التطبيقات الأخرى كما هي.`,
    step4: "تُرحَّل البيانات إذا احتاجت الشيفرة الجديدة ذلك.",
    step5: "يبدأ الإنتاج بالشيفرة الجديدة ويجب أن يستجيب.",
  },
  refusals: {
    repository_empty: () => "هذا المستودع فارغ. ادفع التطبيق إليه أولًا.",
    app_none: () =>
      "هذا المستودع ليس تطبيق Frappe. يحتوي مستودع المشروع على تطبيق واحد في جذره: مجلد باسم التطبيق فيه الملف hooks.py.",
    app_deeper: () => "تطبيق هذا المستودع في مجلد أعمق. يحتوي مستودع المشروع على تطبيق واحد في جذره.",
    app_several: (v) => `عدد التطبيقات في هذا المستودع ${v.count}. يحتوي مستودع المشروع على تطبيق واحد في جذره.`,
    app_name: () =>
      "لا يمكن استخدام اسم التطبيق. يجب أن يبدأ بحرف لاتيني صغير، وأن يتكون من حروف صغيرة وأرقام وشرطات سفلية، بحد أقصى 60.",
    app_official: (v) =>
      `هذا المستودع هو ${v.app} نفسه. اربط مستودع تطبيقك الخاص؛ ويختار المشروع إصدار التطبيقات الأخرى.`,
    app_no_package: () => "لا يوجد pyproject.toml أو setup.py في جذر هذا المستودع، فلا يمكن تثبيت تطبيقه.",
    app_two_names: (v) => `للتطبيق اسمان: شيفرته في المجلد ${v.app}، لكن الملف ${v.file} يعطيه اسمًا آخر.`,
    app_versions_unreadable: () =>
      "تعذرت قراءة النسخ التي يعمل معها هذا التطبيق. تُذكر في pyproject.toml تحت [tool.bench.frappe-dependencies].",
    app_versions_none: () =>
      "لا يعمل هذا التطبيق مع أي نسخة من Frappe تستطيع هذه اللوحة تشغيلها، كما يذكر pyproject.toml.",
    app_toml: () => "تعذرت قراءة pyproject.toml لهذا التطبيق. صححه وادفعه ثم حاول مجددًا.",
    app_not_offered: (v) => `يعمل ${v.app} مع النسخة ${v.supports}، وتوفر هذه اللوحة ${v.offered}.`,
    app_version: (v) => `يعمل ${v.app} مع النسخة ${v.supports}، لا مع ${v.version}.`,
    app_needs: (v) => `يحتاج ${v.app} إلى التطبيق ${v.missing}، وهو ليس ضمن تطبيقات المشروع.`,
    branch_name: () =>
      "لا يمكن لهذا الفرع أن يعمل كبيئة بسبب اسمه: يُسمح فقط بالحروف اللاتينية والأرقام و . _ / + - ولا يجوز أن يشبه اسم إصدار.",
    branch_other_app: (v) => `يحتوي هذا الفرع على التطبيق ${v.app}، لا ${v.wanted} كما في المشروع.`,
    branch_version: (v) => `يعمل التطبيق في هذا الفرع مع النسخة ${v.supports}، وستكون نسخة البيئة ${v.version}.`,
  },
  settings: {
    newBranch:
      "يبدأ التجهيز بنسخة آمنة من بيانات الإنتاج حين يكون للإنتاج بيئة ويحق لك نسخها، وإلا لا يبدأ شيء. ويبدأ التطوير فارغًا، بنسخة المشروع وتطبيقاته.",
    check: "يفحص كل جزء من ربط هذا المشروع بـ GitHub، دون تغيير أي شيء.",
  },
  wizard: {
    text: "المشروع مستودع GitHub واحد فيه تطبيقك، ويمكن لكل فرع منه أن يعمل كبيئة.",
    repository: "المستودع",
    project: "المشروع",
    create: "إنشاء المشروع",
    summary: "اللوحة تقرأ المستودع فقط. لا تبدأ أي بيئة.",
  },
};

export default { en, ar };
