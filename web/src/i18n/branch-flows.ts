/** A project's branch flows: the merge review (a branch dropped onto another, or Merge into in its menu), Fork, "Use
 *  this branch for production" and the production address. The server's own sentences (the checks' details, GitHub's
 *  refusals) are shown as it sends them. */

const en = {
  menu: {
    mergeInto: "Merge into…",
    fork: "Fork…",
  },
  merge: {
    title: (source: string, target: string) => `Merge ${source} into ${target}`,
    loading: "Reading what the merge brings",
    failed: "The merge review could not be made",
    into: "Merge into",
    reviewButton: "Review the merge",
    ahead: (n: number) => (n === 1 ? "1 commit to merge" : `${n} commits to merge`),
    behind: (n: number, target: string) =>
      n === 0
        ? `Nothing new on ${target} since they parted`
        : n === 1
          ? `${target} has 1 commit this branch lacks`
          : `${target} has ${n} commits this branch lacks`,
    files: (n: number) => (n === 1 ? "1 file changed" : `${n} files changed`),
    modules: "Modules",
    noModules: "No module changes.",
    added: "Added",
    removed: "Removed",
    changed: "Changed",
    commits: "Commits",
    moreCommits: (n: number) => `and ${n} more`,
    mergeable: {
      clean: "Merges cleanly",
      conflicts: (n: number) => (n === 1 ? "A conflict in 1 file" : `Conflicts in ${n} files`),
      unknown: "Whether it merges cleanly could not be told",
      up_to_date: "Nothing to merge: the target has every commit",
    },
    targetBuild: (target: string) => `Latest build of ${target}`,
    checklist: "Before production",
    onGitHub: "Open a pull request on GitHub",
    onGitHubText: "GitHub opens a new pull request, filled in; you press the button there with your own rights.",
    compare: "Compare on GitHub",
    withGit: "Or merge with git",
    openPr: "Open a pull request",
    mergeButton: "Merge",
    prOpened: (n: number) => `Pull request #${n} opened`,
    prFailed: "The pull request was not opened",
    merged: "Merged",
    mergeFailed: "Not merged",
    nothing: "Nothing to merge",
    production: "This is a production branch: the panel never merges into it. Open a pull request instead.",
    productionConfirm: "I understand that this changes production",
    builds: "The target builds as on any push.",
    rollback:
      "A pull request can be closed on GitHub without merging. A merge cannot be undone by the panel: it never force pushes or moves a branch back.",
    reviewAgain: "Review again",
    openPrLink: "Open it on GitHub",
    noTarget: "There is no other branch to merge into.",
  },
  fork: {
    title: (branch: string) => `Fork ${branch}`,
    action: "Fork",
    text: "A new development branch on GitHub, starting at this branch's latest commit.",
  },
  switch: {
    chooseTitle: "Two ways to make this branch production",
    moveTitle: "Move this branch's own instance",
    moveText:
      "Its instances become production. Production's current database stays where it is. This is what Move does.",
    switchTitle: "Use this branch for production",
    switchText:
      "Production keeps its database, files and address, and takes this branch's code: a backup first, an update, and a rollback if anything fails.",
    useSwitch: "Use this branch for production…",
    title: (branch: string) => `Use ${branch} for production`,
    loading: "Checking production",
    failed: "Production could not be checked",
    now: (branch: string, instance: string) => `Production (${instance}) now runs ${branch}.`,
    keeps: (address: string) => `It keeps its database, its files and its address (${address}).`,
    steps: "What happens",
    step1: "A fresh backup of production. If it fails, nothing else happens.",
    step2on: "Production stops and shows the maintenance page; nothing is written meanwhile.",
    step2off: "Production keeps serving the old code until Odoo restarts on the new one.",
    step3: (branch: string) => `The code of ${branch} replaces the current code.`,
    step4: "Modules that changed are upgraded in the database.",
    step5: "Odoo starts on the new code and must answer.",
    step6: (branch: string) => `Only then ${branch} becomes the production branch.`,
    rollback: "If any step fails, the earlier code is put back, and the backup too when the database changed.",
    warning:
      "A database change is undone only by restoring the backup taken first, which loses what was written in between.",
    typeName: (name: string) => `Type the project's name (${name}) to confirm`,
    confirm: "I understand that production changes",
    start: "Switch production",
    started: "Production is switching",
    notStarted: "Production was not switched",
    reminderTitle: "Set the GitHub default branch too",
    reminderText: (branch: string) => `The panel does not change it. On GitHub, make ${branch} the default branch:`,
    reminderSteps: (branch: string) => [
      "Open the repository's Settings (General).",
      'Under "Default branch", press the switch button (two arrows).',
      `Choose ${branch}, press Update and confirm.`,
    ],
    openSettings: "Open the repository's settings",
    reasons: {
      off: "This panel does not offer it.",
      production_already: "This branch is a production branch already.",
      no_production: "The project has no production instance yet: move the branch into production instead.",
      same_branch: "Production runs this branch already.",
      busy: "Production is busy with another job. Try again when it has finished.",
    },
  },
  address: {
    title: "Production address",
    text: "Where people open production. Renaming the project does not change it; you can change it here.",
    current: "Now",
    none: "No address yet",
    newName: "New name",
    hint: (domain: string) => `One name of lower-case letters, digits and dashes, under ${domain}.`,
    check: "Check",
    checking: "Checking DNS, routing and the certificate",
    checks: { name: "Name", dns: "DNS", routing: "Routing", certificate: "Certificate" },
    status: { ok: "Passed", warning: "Worth reading", blocked: "Fails" },
    risksTitle: "Before you change it",
    risks: [
      "People signed in on the old address are signed out.",
      "Links that hold the old address (e-mails, bookmarks, payment and sign-in callbacks, webhooks) work through the redirect while it lasts, then stop: update them where you set them.",
      "DNS kept outside the panel is checked, never changed.",
    ],
    redirect: (days: number) =>
      days === 0
        ? "The old address stops answering at once."
        : days === 1
          ? "The old address redirects to the new one for 1 day."
          : `The old address redirects to the new one for ${days} days.`,
    confirm: "I understand that production's address changes",
    save: "Change the address",
    saved: "Production address changed",
    notSaved: "The address was not changed",
    reasons: {
      exposure:
        "This panel's addresses are not names it can choose (only a named Cloudflare Tunnel lets it). The address stays as it is.",
      no_production: "The project has no production instance yet.",
    },
  },
};

const ar: typeof en = {
  menu: {
    mergeInto: "دمج في…",
    fork: "تفريع…",
  },
  merge: {
    title: (source, target) => `دمج ${source} في ${target}`,
    loading: "جارٍ قراءة ما يجلبه الدمج",
    failed: "تعذّر إعداد مراجعة الدمج",
    into: "دمج في",
    reviewButton: "راجع الدمج",
    ahead: (n) => (n === 1 ? "إيداع واحد للدمج" : n === 2 ? "إيداعان للدمج" : `${n} إيداعات للدمج`),
    behind: (n, target) =>
      n === 0
        ? `لا جديد في ${target} منذ افتراقهما`
        : n === 1
          ? `في ${target} إيداع واحد ينقص هذا الفرع`
          : `في ${target} ‏${n} إيداعات تنقص هذا الفرع`,
    files: (n) => (n === 1 ? "ملف واحد تغيّر" : n === 2 ? "ملفان تغيّرا" : `${n} ملفات تغيّرت`),
    modules: "الوحدات",
    noModules: "لا تغييرات في الوحدات.",
    added: "مضافة",
    removed: "محذوفة",
    changed: "متغيّرة",
    commits: "الإيداعات",
    moreCommits: (n) => `و${n} غيرها`,
    mergeable: {
      clean: "يندمج دون تعارض",
      conflicts: (n) => (n === 1 ? "تعارض في ملف واحد" : n === 2 ? "تعارض في ملفين" : `تعارضات في ${n} ملفات`),
      unknown: "تعذّر معرفة هل يندمج دون تعارض",
      up_to_date: "لا شيء للدمج: الهدف فيه كل الإيداعات",
    },
    targetBuild: (target) => `آخر بناء لـ ${target}`,
    checklist: "قبل الإنتاج",
    onGitHub: "افتح طلب دمج على GitHub",
    onGitHubText: "يفتح GitHub طلب دمج جديدًا معبأً؛ تضغط الزر هناك بصلاحياتك أنت.",
    compare: "قارن على GitHub",
    withGit: "أو ادمج باستخدام git",
    openPr: "افتح طلب دمج",
    mergeButton: "دمج",
    prOpened: (n) => `فُتح طلب الدمج رقم ${n}`,
    prFailed: "لم يُفتح طلب الدمج",
    merged: "تم الدمج",
    mergeFailed: "لم يتم الدمج",
    nothing: "لا شيء للدمج",
    production: "هذا فرع إنتاج: لا تدمج اللوحة فيه أبدًا. افتح طلب دمج بدلًا من ذلك.",
    productionConfirm: "أفهم أن هذا يغيّر الإنتاج",
    builds: "يُبنى الهدف كما في أي دفع.",
    rollback:
      "يمكن إغلاق طلب الدمج على GitHub دون دمج. أما الدمج فلا تستطيع اللوحة التراجع عنه: لا تدفع بالقوة ولا تعيد فرعًا إلى الوراء أبدًا.",
    reviewAgain: "راجع مرة أخرى",
    openPrLink: "افتحه على GitHub",
    noTarget: "لا يوجد فرع آخر للدمج فيه.",
  },
  fork: {
    title: (branch) => `تفريع ${branch}`,
    action: "تفريع",
    text: "فرع تطوير جديد على GitHub يبدأ من آخر إيداع في هذا الفرع.",
  },
  switch: {
    chooseTitle: "طريقتان لجعل هذا الفرع للإنتاج",
    moveTitle: "انقل نسخة هذا الفرع نفسها",
    moveText: "تصبح نسخه نسخ إنتاج. تبقى قاعدة بيانات الإنتاج الحالية مكانها. هذا ما يفعله النقل.",
    switchTitle: "استخدم هذا الفرع للإنتاج",
    switchText:
      "يحتفظ الإنتاج بقاعدة بياناته وملفاته وعنوانه، ويأخذ شيفرة هذا الفرع: نسخة احتياطية أولًا، ثم تحديث، وتراجع إن فشل أي شيء.",
    useSwitch: "استخدم هذا الفرع للإنتاج…",
    title: (branch) => `استخدام ${branch} للإنتاج`,
    loading: "جارٍ فحص الإنتاج",
    failed: "تعذّر فحص الإنتاج",
    now: (branch, instance) => `الإنتاج (${instance}) يعمل الآن على ${branch}.`,
    keeps: (address) => `يحتفظ بقاعدة بياناته وملفاته وعنوانه (${address}).`,
    steps: "ما الذي يحدث",
    step1: "نسخة احتياطية جديدة للإنتاج. إن فشلت لا يحدث شيء آخر.",
    step2on: "يتوقف الإنتاج ويعرض صفحة الصيانة؛ لا يُكتب شيء في الأثناء.",
    step2off: "يواصل الإنتاج خدمة الشيفرة القديمة حتى يُعاد تشغيل Odoo على الجديدة.",
    step3: (branch) => `تحل شيفرة ${branch} محل الشيفرة الحالية.`,
    step4: "تُرقّى الوحدات التي تغيّرت في قاعدة البيانات.",
    step5: "يبدأ Odoo على الشيفرة الجديدة ويجب أن يستجيب.",
    step6: (branch) => `عندها فقط يصبح ${branch} فرع الإنتاج.`,
    rollback: "إن فشلت أي خطوة تُعاد الشيفرة السابقة، والنسخة الاحتياطية أيضًا إن تغيّرت قاعدة البيانات.",
    warning: "لا يُلغى تغيير قاعدة البيانات إلا باستعادة النسخة الاحتياطية المأخوذة أولًا، وهذا يفقد ما كُتب بينهما.",
    typeName: (name) => `اكتب اسم المشروع (${name}) للتأكيد`,
    confirm: "أفهم أن الإنتاج سيتغيّر",
    start: "حوّل الإنتاج",
    started: "جارٍ تحويل الإنتاج",
    notStarted: "لم يُحوَّل الإنتاج",
    reminderTitle: "غيّر الفرع الافتراضي على GitHub أيضًا",
    reminderText: (branch) => `لا تغيّره اللوحة. على GitHub اجعل ${branch} الفرع الافتراضي:`,
    reminderSteps: (branch) => [
      "افتح إعدادات المستودع (General).",
      'تحت "Default branch" اضغط زر التبديل (السهمين).',
      `اختر ${branch} ثم اضغط Update وأكّد.`,
    ],
    openSettings: "افتح إعدادات المستودع",
    reasons: {
      off: "هذه اللوحة لا تعرضه.",
      production_already: "هذا الفرع فرع إنتاج بالفعل.",
      no_production: "ليس للمشروع نسخة إنتاج بعد: انقل الفرع إلى الإنتاج بدلًا من ذلك.",
      same_branch: "الإنتاج يعمل على هذا الفرع بالفعل.",
      busy: "الإنتاج مشغول بمهمة أخرى. أعد المحاولة عند انتهائها.",
    },
  },
  address: {
    title: "عنوان الإنتاج",
    text: "حيث يفتح الناس الإنتاج. إعادة تسمية المشروع لا تغيّره؛ يمكنك تغييره هنا.",
    current: "الآن",
    none: "لا عنوان بعد",
    newName: "الاسم الجديد",
    hint: (domain) => `اسم واحد من أحرف لاتينية صغيرة وأرقام وشرطات، تحت ${domain}.`,
    check: "افحص",
    checking: "جارٍ فحص DNS والتوجيه والشهادة",
    checks: { name: "الاسم", dns: "DNS", routing: "التوجيه", certificate: "الشهادة" },
    status: { ok: "ناجح", warning: "يستحق القراءة", blocked: "فاشل" },
    risksTitle: "قبل أن تغيّره",
    risks: [
      "يُسجَّل خروج من دخلوا على العنوان القديم.",
      "الروابط التي تحمل العنوان القديم (الرسائل والمفضلة وردود الدفع وتسجيل الدخول وخطافات الويب) تعمل عبر التحويل ما دام قائمًا ثم تتوقف: حدّثها حيث ضبطتها.",
      "يُفحص DNS المضبوط خارج اللوحة ولا يُغيَّر أبدًا.",
    ],
    redirect: (days) =>
      days === 0
        ? "يتوقف العنوان القديم عن الرد فورًا."
        : days === 1
          ? "يحوّل العنوان القديم إلى الجديد لمدة يوم واحد."
          : days === 2
            ? "يحوّل العنوان القديم إلى الجديد لمدة يومين."
            : `يحوّل العنوان القديم إلى الجديد لمدة ${days} يومًا.`,
    confirm: "أفهم أن عنوان الإنتاج سيتغيّر",
    save: "غيّر العنوان",
    saved: "تغيّر عنوان الإنتاج",
    notSaved: "لم يتغيّر العنوان",
    reasons: {
      exposure:
        "عناوين هذه اللوحة ليست أسماء تستطيع اختيارها (وحده نفق Cloudflare المسمّى يسمح بذلك). يبقى العنوان كما هو.",
      no_production: "ليس للمشروع نسخة إنتاج بعد.",
    },
  },
};

export default { en, ar };
