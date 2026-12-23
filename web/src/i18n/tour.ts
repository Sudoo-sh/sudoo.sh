/** The panel's first-visit tour (components/Tour.tsx, lib/tour.ts). The names of the pages are the sidebar's own words. */
const en = {
  stepOf: (n: number, of: number) => `Step ${n} of ${of}`,
  back: "Back",
  next: "Next",
  done: "Done",
  skip: "Skip",
  learnMore: "Learn more",
  label: "Tour of the panel",
  announce: (title: string) => `Tour: ${title}. Press F6 to move to it and back, Esc to close it.`,
  replay: "Show the tour again",
  replayHint: "The welcome tour shows once for your account. This shows it again.",
  narrowTitle: "The tour needs a wider screen",
  narrowText:
    "The tour points at the side menu, which is closed on a narrow screen. Widen the window or turn your device sideways, then choose Show the tour again.",
  notSaved: "Not saved",
  notSavedText: "The tour may show again the next time you sign in.",
  checkFailed: "Could not start the tour",
  checkFailedText: "The panel could not check the tour settings just now. Try again in a moment.",
  off: "The administrator has turned the tours off for this panel.",
  takeTour: "Take the tour",
  nothingTitle: "Nothing to show yet",
  nothingText: "This page has nothing for the tour to point at yet. Come back when it has some content.",
  steps: {
    "orders-list": {
      title: "Orders",
      body: "Each order waits for one approval layer at a time: finance first, then technical. Open one to approve it or return it with a reason.",
    },
    "orders-layers": {
      title: "Approval layers",
      body: "Choose who is in each layer. Each person sees only the orders of their own layers, and only their part of them.",
    },
    "demos-queue": {
      title: "Demo requests",
      body: "Requests wait here until you book a free specialist. The customer then gets a confirmation with a calendar file.",
    },
    "demos-specialists": {
      title: "Specialists",
      body: "Who gives demos and their working hours. Only free times inside these hours are offered.",
    },
    "subscriptions-list": {
      title: "Subscriptions",
      body: "Each customer's subscription and its last day. Reminders go out before the end by themselves.",
    },
    "subscriptions-actions": {
      title: "Change the end",
      body: "Move the last day or stop following a subscription. At the end the panel backs up first, then removes what was sold.",
    },
    "suggestions-new": {
      title: "Share an idea",
      body: "Suggest a feature, a Product or starter data. Your vote is counted at once.",
    },
    "suggestions-filter": {
      title: "Planned and done",
      body: "Filter by status to see what the leads planned, did or declined, with their replies.",
    },
    "projects-new": {
      title: "New project",
      body: "Connect a GitHub repository here. Each project is one repository.",
    },
    "project-move": {
      title: "Move the whole project",
      body: "Pick another server and a time. Development moves first, production last, and a failed step puts everything back.",
    },
    "project-connect": {
      title: "Give it a repository",
      body: "A project made without one can take a GitHub repository later. Its instances keep running plain Odoo, as they are; new instances and branches come from the repository.",
    },
    "projects-grid": {
      title: "Your projects",
      body: "Each card is a project, with its branches and the instances they run.",
    },
    "backups-list": {
      title: "Backups of an instance",
      body: "Backups are grouped by instance, newest first, with the kind, the time taken and the size.",
    },
    "overview-summary": {
      title: "The panel at a glance",
      body: "Your projects, the instances running and paused, and how many things need attention.",
    },
    "overview-projects": {
      title: "Your projects",
      body: "Each card is a project: its production, its branches and its last deploy. Open one to see its branches and their instances.",
    },
    "overview-attention": {
      title: "Needs attention",
      body: "Failed updates, instances reaching the end of their lifetime and anything waiting for you, the most urgent first.",
    },
    "settings-tabs": {
      title: "Settings tabs",
      body: "Settings are grouped in tabs. Pick a tab to see its groups of settings.",
    },
    "settings-section": {
      title: "A group of settings",
      body: "Each group has a title and a short note on what it controls, then its settings one by one.",
    },
    "plugins-tabs": {
      title: "Plugin lists",
      body: "Switch between the plugins you can add and the ones already installed.",
    },
    "plugins-card": {
      title: "A plugin",
      body: "Each card is one plugin. Open it to read about it before you install anything.",
    },
    "accounts-new": {
      title: "Add an account",
      body: "Add a person here, with a role that decides what they can do. This only opens the form.",
    },
    "accounts-rows": {
      title: "Your accounts",
      body: "Each row is a person, with their role and when they last signed in. The menu at the end of a row lists what you can do for that person.",
    },
    "tokens-new": {
      title: "Make a token",
      body: "A token lets a script or another tool use the panel's API. This only opens the form.",
    },
    "tokens-rows": {
      title: "Your tokens",
      body: "Each row is one token, with when it was made and last used. Revoke stops a token working, and asks you first.",
    },
    "products-new": {
      title: "Define a product",
      body: "A product is a set of Odoo modules from one of your repositories. This only opens the form.",
    },
    "products-grid": {
      title: "Your products",
      body: "Each card is a product, with the Odoo versions it supports and the repository branch of each. Add one to a branch from the branch's settings.",
    },
    "product-head": {
      title: "The product",
      body: "Its banner, logo, author and short description come from the manifest in its repository.",
    },
    "product-status": {
      title: "Its status",
      body: "Draft, active or archived inside the company; on a Partner plan, also whether it is on sale in the store.",
    },
    "product-versions": {
      title: "Checked versions",
      body: "Each Odoo version is a branch of the repository, checked by the panel. Open one to see each check.",
    },
    "product-installed": {
      title: "Where it is installed",
      body: "Every branch that has the product, in every project. Add it to another branch from the buttons above.",
    },
    "starter-new": {
      title: "Make a template",
      body: "Opens the template editor: the data a new database starts with, made field by field.",
    },
    "starter-summary": {
      title: "Its live state",
      body: "Where the template applies, its check and what it creates, with the actions. It stays in view while you edit.",
    },
    "products-filters": {
      title: "Find a product",
      body: "Search by name, module or tag, and filter by category, Odoo version, status, sales and project.",
    },
    "starter-list": {
      title: "Templates",
      body: "Each template is what a new database can start with. The built-in one is Odoo's own sample data.",
    },
    "starter-editor": {
      title: "Make it here",
      body: "Choose the language, the company and the records to create, field by field. Nothing is edited in files.",
    },
    "starter-check": {
      title: "Check before use",
      body: "Check shows the problems and what loading the template does. A template with problems is never used.",
    },
    "templates-list": {
      title: "Pick an e-mail",
      body: "Each item is an e-mail the panel sends, and who gets it. One you have changed is marked.",
    },
    "templates-editor": {
      title: "Its text",
      body: "Read or change the wording here. A change is kept only when you save it.",
    },
    "github-app": {
      title: "The GitHub App",
      body: "The App lets the panel read your private repositories. Public repositories need nothing.",
    },
    "github-keys": {
      title: "Repositories",
      body: "Connect a repository here, and see whether its new pushes arrive.",
    },
    "maintenance-card": {
      title: "A planned change",
      body: "Each card says why a change is needed, what it works on, and its window.",
    },
    "new-code": {
      title: "Where the code comes from",
      body: "Start from a branch of one of your repositories, or from plain Odoo.",
    },
    "new-stage": {
      title: "The stage",
      body: "The stage says what the instance is for: production, staging or development. Each card describes it.",
    },
    "new-create": {
      title: "Create it",
      body: "This button makes the instance once the form is ready. The tour never presses it.",
    },
    "instance-head": {
      title: "This instance",
      body: "Its name, stage and status are here, with the Odoo version and, when it has them, its branch and link underneath.",
    },
    "instance-more": {
      title: "More actions",
      body: "The menu lists the other things you can do with this instance. Delete, if you may use it, asks you first.",
    },
    "instance-tabs": {
      title: "Its tabs",
      body: "Each tab is one part of the instance, such as its activity, code, logs and backups. You only see the tabs your role allows.",
    },
    "audit-filters": {
      title: "Find an entry",
      body: "Search the log, or narrow it by who, what, which instance and when.",
    },
    "audit-export": {
      title: "Export the log",
      body: "Download what you see as a CSV or an Excel file. Opening this menu changes nothing.",
    },
    "audit-rows": {
      title: "Who did what",
      body: "Each row is one recorded action, newest first, with the person, the instance and the address.",
    },
    "backups-actions": {
      title: "Download or delete",
      body: "Download a backup here. The bin deletes it for good, and asks you first. To restore one, open the instance's page.",
    },
    intro: {
      title: "Welcome to your panel",
      body: "A short tour shows where the main things are. You can skip it now and show it again from Help.",
    },
    projects: {
      title: "Projects",
      body: "A project is one Git repository. Each of its branches gets its own Odoo. Start here to connect GitHub.",
    },
    "new-instance": {
      title: "New instance",
      body: "Create an Odoo from a branch of your GitHub repository, or a plain Odoo with no repository.",
    },
    backups: {
      title: "Backups",
      body: "Every backup of every instance is listed here, with a restore for each.",
    },
    help: {
      title: "Help",
      body: "The manual is here, with a page for each common job, in English and Arabic.",
    },
  },
};

const ar: typeof en = {
  stepOf: (n, of) => `الخطوة ${n} من ${of}`,
  back: "السابق",
  next: "التالي",
  done: "تم",
  skip: "تخطَّ",
  learnMore: "اعرف المزيد",
  label: "جولة في اللوحة",
  announce: (title) => `جولة: ${title}. اضغط F6 للانتقال إليها والعودة، وEsc لإغلاقها.`,
  replay: "أظهر الجولة مرة أخرى",
  replayHint: "تظهر جولة الترحيب مرة واحدة لحسابك. هذا الزر يظهرها من جديد.",
  narrowTitle: "الجولة تحتاج شاشة أعرض",
  narrowText:
    "تشير الجولة إلى القائمة الجانبية، وهي مغلقة في الشاشة الضيقة. وسّع النافذة أو أدر جهازك أفقيًا، ثم اختر أظهر الجولة مرة أخرى.",
  notSaved: "لم يُحفظ",
  notSavedText: "قد تظهر الجولة من جديد في المرة القادمة التي تسجّل فيها الدخول.",
  checkFailed: "تعذّر بدء الجولة",
  checkFailedText: "تعذّر على اللوحة التحقق من إعدادات الجولة الآن. حاول مرة أخرى بعد قليل.",
  off: "أوقف المسؤول الجولات في هذه اللوحة.",
  takeTour: "ابدأ الجولة",
  nothingTitle: "لا شيء لعرضه بعد",
  nothingText: "لا يوجد في هذه الصفحة ما تشير إليه الجولة بعد. عُد حين يظهر فيها محتوى.",
  steps: {
    "orders-list": {
      title: "الطلبات",
      body: "ينتظر كل طلب مرحلة موافقة واحدة في كل مرة: المالية أولًا ثم التقنية. افتح الطلب لتوافق عليه أو تعيده مع ذكر السبب.",
    },
    "orders-layers": {
      title: "مراحل الموافقة",
      body: "اختر من في كل مرحلة. يرى كل شخص طلبات مراحله فقط، والجزء الخاص به منها فقط.",
    },
    "demos-queue": {
      title: "طلبات العروض",
      body: "تنتظر الطلبات هنا حتى تحجز مختصًّا متاحًا. يصل العميل بعدها تأكيد مع ملف تقويم.",
    },
    "demos-specialists": {
      title: "المختصون",
      body: "من يقدّم العروض وساعات عملهم. لا تُعرض إلا الأوقات المتاحة ضمن هذه الساعات.",
    },
    "subscriptions-list": {
      title: "الاشتراكات",
      body: "اشتراك كل عميل ويومه الأخير. تُرسل التذكيرات قبل النهاية تلقائيًا.",
    },
    "subscriptions-actions": {
      title: "تغيير النهاية",
      body: "غيّر اليوم الأخير أو أوقف متابعة اشتراك. عند النهاية تأخذ اللوحة نسخة احتياطية أولًا، ثم تزيل ما بيع.",
    },
    "suggestions-new": {
      title: "شارك فكرة",
      body: "اقترح ميزة أو منتجًا أو بيانات أولية. يُحسب صوتك فورًا.",
    },
    "suggestions-filter": {
      title: "المخطّط والمنجز",
      body: "صفِّ حسب الحالة لترى ما خطّط له القادة أو أنجزوه أو رفضوه، مع ردودهم.",
    },
    "projects-new": {
      title: "مشروع جديد",
      body: "اربط مستودعًا من GitHub من هنا. كل مشروع هو مستودع واحد.",
    },
    "project-move": {
      title: "نقل المشروع كاملًا",
      body: "اختر خادمًا آخر وموعدًا. تُنقل بيئة التطوير أولًا والإنتاج أخيرًا، وإذا فشلت خطوة أُعيد كل شيء.",
    },
    "project-connect": {
      title: "أعطه مستودعًا",
      body: "المشروع الذي أُنشئ بلا مستودع يستطيع أن يأخذ مستودع GitHub لاحقًا. تبقى بيئاته تعمل بأودو عادي كما هي، وتأتي البيئات والفروع الجديدة من المستودع.",
    },
    "projects-grid": {
      title: "مشاريعك",
      body: "كل بطاقة مشروع، مع فروعه والبيئات التي تعمل منها.",
    },
    "backups-list": {
      title: "النسخ الاحتياطية لبيئة",
      body: "تُجمَّع النسخ حسب البيئة، الأحدث أولًا، مع النوع ووقت الأخذ والحجم.",
    },
    "overview-summary": {
      title: "اللوحة في لمحة",
      body: "مشاريعك، والبيئات العاملة والمتوقفة مؤقتًا، وعدد ما يحتاج إلى انتباه.",
    },
    "overview-projects": {
      title: "مشاريعك",
      body: "كل بطاقة مشروع: إنتاجه وفروعه وآخر نشر له. افتح أحدها لترى فروعه وبيئاتها.",
    },
    "overview-attention": {
      title: "تحتاج إلى انتباه",
      body: "التحديثات الفاشلة، والبيئات التي تقترب نهاية مدتها، وكل ما ينتظرك، الأكثر إلحاحًا أولًا.",
    },
    "settings-tabs": {
      title: "تبويبات الإعدادات",
      body: "الإعدادات مجمَّعة في تبويبات. اختر تبويبًا لترى مجموعات إعداداته.",
    },
    "settings-section": {
      title: "مجموعة إعدادات",
      body: "لكل مجموعة عنوان وملاحظة قصيرة عمّا تتحكم به، ثم إعداداتها واحدًا واحدًا.",
    },
    "plugins-tabs": {
      title: "قوائم الإضافات",
      body: "انتقل بين الإضافات التي يمكنك إضافتها والإضافات المثبَّتة.",
    },
    "plugins-card": {
      title: "إضافة",
      body: "كل بطاقة إضافة واحدة. افتحها لتقرأ عنها قبل أن تثبّت أي شيء.",
    },
    "accounts-new": {
      title: "أضف حسابًا",
      body: "أضف شخصًا من هنا، بدور يحدد ما يستطيع فعله. هذا يفتح النموذج فقط.",
    },
    "accounts-rows": {
      title: "حساباتك",
      body: "كل صف شخص، مع دوره وآخر تسجيل دخول له. قائمة نهاية الصف تعرض ما يمكنك فعله لهذا الشخص.",
    },
    "tokens-new": {
      title: "أنشئ رمزًا",
      body: "الرمز يتيح لسكربت أو أداة أخرى استخدام واجهة اللوحة البرمجية. هذا يفتح النموذج فقط.",
    },
    "tokens-rows": {
      title: "رموزك",
      body: "كل صف رمز واحد، مع وقت إنشائه وآخر استخدام له. الإلغاء يوقف عمل الرمز ويسألك أولًا.",
    },
    "products-new": {
      title: "عرّف منتجًا",
      body: "المنتج مجموعة من وحدات Odoo من أحد مستودعاتك. هذا يفتح النموذج فقط.",
    },
    "products-grid": {
      title: "منتجاتك",
      body: "كل بطاقة منتج، مع إصدارات Odoo التي يدعمها وفرع المستودع لكل إصدار. أضفه إلى فرع من إعدادات الفرع.",
    },
    "product-head": {
      title: "المنتج",
      body: "شعاره وصورة الغلاف والمطوّر والوصف القصير تأتي من ملف التعريف في مستودعه.",
    },
    "product-status": {
      title: "حالته",
      body: "مسودة أو نشط أو مؤرشف داخل الشركة؛ وفي خطة الشركاء، هل هو معروض للبيع في المتجر أيضًا.",
    },
    "product-versions": {
      title: "الإصدارات المفحوصة",
      body: "كل إصدار من Odoo فرع في المستودع تفحصه اللوحة. افتح أحدها لترى كل فحص.",
    },
    "product-installed": {
      title: "أين هو مثبّت",
      body: "كل فرع فيه المنتج، في كل مشروع. أضفه إلى فرع آخر من الأزرار أعلاه.",
    },
    "starter-new": {
      title: "أنشئ قالبًا",
      body: "يفتح محرر القالب: البيانات التي تبدأ بها قاعدة بيانات جديدة، حقلًا بحقل.",
    },
    "starter-summary": {
      title: "حالته الحية",
      body: "أين يُطبّق القالب وفحصه وما ينشئه، مع الإجراءات. يبقى ظاهرًا أثناء التعديل.",
    },
    "products-filters": {
      title: "ابحث عن منتج",
      body: "ابحث بالاسم أو الوحدة أو الوسم، ورشّح حسب الفئة وإصدار Odoo والحالة والمبيعات والمشروع.",
    },
    "starter-list": {
      title: "القوالب",
      body: "كل قالب هو ما يمكن أن تبدأ به قاعدة بيانات جديدة. القالب المدمج هو بيانات Odoo التجريبية.",
    },
    "starter-editor": {
      title: "أنشئه هنا",
      body: "اختر اللغة والشركة والسجلات التي تُنشأ، حقلًا بحقل. لا يُعدّل أي ملف.",
    },
    "starter-check": {
      title: "افحصه قبل الاستخدام",
      body: "الفحص يعرض المشكلات وما يفعله تحميل القالب. لا يُستخدم أبدًا قالب فيه مشكلات.",
    },
    "templates-list": {
      title: "اختر رسالة",
      body: "كل عنصر رسالة بريد ترسلها اللوحة، ومن يستلمها. التي غيّرتها تظهر عليها علامة.",
    },
    "templates-editor": {
      title: "نصها",
      body: "اقرأ الصياغة هنا أو غيّرها. لا يُحفظ التغيير إلا عندما تحفظه.",
    },
    "github-app": {
      title: "تطبيق GitHub",
      body: "يتيح التطبيق للوحة قراءة مستودعاتك الخاصة. المستودعات العامة لا تحتاج إلى شيء.",
    },
    "github-keys": {
      title: "المستودعات",
      body: "اربط مستودعًا من هنا، واعرف هل تصل دفعاته الجديدة.",
    },
    "maintenance-card": {
      title: "تغيير مخطّط",
      body: "كل بطاقة تذكر لماذا يلزم التغيير، وعلى ماذا يعمل، ونافذته.",
    },
    "new-code": {
      title: "من أين تأتي الشيفرة",
      body: "ابدأ من فرع في أحد مستودعاتك، أو من Odoo مجرّد.",
    },
    "new-stage": {
      title: "المرحلة",
      body: "تحدد المرحلة غرض البيئة: إنتاج أو تجهيز أو تطوير. وكل بطاقة تصفها.",
    },
    "new-create": {
      title: "أنشئها",
      body: "يُنشئ هذا الزر البيئة عندما يكتمل النموذج. الجولة لا تضغطه أبدًا.",
    },
    "instance-head": {
      title: "هذه البيئة",
      body: "اسمها ومرحلتها وحالتها هنا، مع إصدار Odoo، وتحتها فرعها ورابطها إن وُجدا.",
    },
    "instance-more": {
      title: "المزيد من الإجراءات",
      body: "تعرض القائمة ما تستطيع فعله أيضًا بهذه البيئة. الحذف، إن كان متاحًا لك، يسألك أولًا.",
    },
    "instance-tabs": {
      title: "تبويباتها",
      body: "كل تبويب جزء من البيئة، مثل نشاطها وشيفرتها وسجلاتها ونسخها الاحتياطية. لا ترى إلا التبويبات التي يسمح بها دورك.",
    },
    "audit-filters": {
      title: "ابحث عن سجل",
      body: "ابحث في السجل أو ضيّقه حسب الشخص والحدث والبيئة والوقت.",
    },
    "audit-export": {
      title: "صدّر السجل",
      body: "نزّل ما تراه بصيغة CSV أو Excel. فتح هذه القائمة لا يغيّر شيئًا.",
    },
    "audit-rows": {
      title: "من فعل ماذا",
      body: "كل صف إجراء مسجَّل، الأحدث أولًا، مع الشخص والبيئة والعنوان.",
    },
    "backups-actions": {
      title: "التنزيل أو الحذف",
      body: "نزّل نسخة من هنا. وزر سلة المهملات يحذفها نهائيًا ويسألك أولًا. ولاستعادة نسخة افتح صفحة البيئة.",
    },
    intro: {
      title: "مرحبًا بك في لوحتك",
      body: "جولة قصيرة تريك أين أهم الأشياء. يمكنك تخطيها الآن وإظهارها من جديد من المساعدة.",
    },
    projects: {
      title: "المشاريع",
      body: "المشروع هو مستودع Git واحد. يحصل كل فرع فيه على Odoo خاص به. ابدأ من هنا لربط GitHub.",
    },
    "new-instance": {
      title: "بيئة جديدة",
      body: "أنشئ Odoo من فرع في مستودعك على GitHub، أو Odoo عادي بلا مستودع.",
    },
    backups: {
      title: "النسخ الاحتياطية",
      body: "تجد هنا كل نسخة احتياطية لكل بيئة، مع استعادة لكل واحدة.",
    },
    help: {
      title: "المساعدة",
      body: "الدليل هنا، وفيه صفحة لكل مهمة شائعة، بالإنجليزية والعربية.",
    },
  },
};

export default { en, ar };
