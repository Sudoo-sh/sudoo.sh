/** Projects whose repository is one app (ERPNext): connecting one, and the version and other apps of its new instances.
 *  "App" is "تطبيق", "release" is "إصدار", "version" is "نسخة رئيسية" or its number. */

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
  wizard: {
    text: "المشروع مستودع GitHub واحد فيه تطبيقك، ويمكن لكل فرع منه أن يعمل كبيئة.",
    repository: "المستودع",
    project: "المشروع",
    create: "إنشاء المشروع",
    summary: "اللوحة تقرأ المستودع فقط. لا تبدأ أي بيئة.",
  },
};

export default { en, ar };
