/** The Code access page (its address stays /github): the GitHub App (connect, installations, disconnect), deploy keys, and GitHub's return. */
import type { ReactNode } from "react";
import { ltr } from "./plural.ts";

const en = {
  title: "Code access",
  lead: "How the panel reads your code and hears about new pushes. Connect each private repository once.",
  connect: {
    title: "Connect GitHub",
    text: "GitHub creates a private app for this panel that can only read code. You then choose which repositories it may read.",
    cannot: "Cannot connect",
    continue: "Continue on GitHub",
    whose: "Whose repositories will the instances use?",
    whoseText:
      "A private GitHub App works only on the account that owns it. For a company's repositories, create it under the company's organisation: you need to be an owner of that organisation on GitHub.",
    organisation: "An organisation",
    organisationText: "A company's repositories. The app belongs to the organisation.",
    personal: "My personal account",
    personalText: "Only repositories of your own GitHub account.",
    organisationField: "Organisation",
    organisationHint: "As in github.com/acme: acme",
    then: (button: ReactNode) => [
      "On GitHub, check the name and press ",
      button,
      ". GitHub brings you back here; then install the app and choose its repositories.",
    ],
    createButton: "Create GitHub App",
    createRepositories: "Also allow creating repositories",
    createRepositoriesText:
      "Adds Administration: write, so a new project can start from a new, empty repository in the organisation. The code stays read-only.",
    repositoryGuard: "Also allow the repository guard",
    repositoryGuardText:
      "Adds Administration, Contents, Pull requests and Workflows: write and Checks: read, so projects can propose CI checks through pull requests and set branch rules. You can add them later instead, only when a project turns the guard on.",
  },
  installations: {
    title: "Installed on",
    read: "Read from GitHub",
    notRead: "Not read",
    install: "Install on GitHub",
    notInstalled: (button: ReactNode) => [
      "Not installed yet: press ",
      button,
      " and choose the repositories (all, or selected ones). Installations made on GitHub show up here within a minute.",
    ],
    nonePublic: "Not used yet. Connect a repository above: GitHub then adds the app to its account.",
    columns: { account: "Account", repositories: "Repositories", since: "Since" },
    suspended: "suspended",
    all: "All",
    selected: "Selected",
    choose: "Choose repositories",
    forget: "Forget",
    confirmForget: (account: string) =>
      `Forget the installation on ${ltr(account)}? Uninstall the app there on GitHub too.`,
  },
  app: {
    title: "GitHub App",
    connected: "connected",
    readOnly: "read-only access to whole accounts",
    intro:
      "Connect your GitHub account or your company's organisation once, and the panel reads every repository you allow, submodules included: no key per repository. Access is read-only and can be limited to selected repositories.",
    connect: "Connect GitHub",
    superAdmin: "A super admin connects the GitHub App.",
    owned: (owner: string, organisation: boolean, everywhere: boolean) =>
      ` · owned by ${ltr(owner)} (${organisation ? "organisation" : "personal account"}); ${everywhere ? "it can be added to any repository, and the panel uses only those connected here" : "it can be installed only there"}`,
    others: {
      title: "Use it for repositories of other accounts",
      works:
        "Everything connected now works as it is. This is needed only for repositories of other accounts, or when people who manage a repository, but not the organisation, should connect it themselves.",
      private:
        "In the app's settings on GitHub: Advanced, Make public. The panel still ignores everybody it did not accept.",
      members:
        "Permissions and events, Organization permissions: set Members to No access. Signing in by membership of an organisation, and access by GitHub team, stop working then.",
      administration:
        "Permissions and events, Repository permissions: set Administration to No access. Creating repositories from the panel, and the repository guard, stop working then.",
      other: (name: string) => `Permissions and events, Organization permissions: set ${ltr(name)} to No access.`,
      after:
        "The panel notices within ten minutes. While Members or Administration has access, only an owner of an organisation can add the app to it.",
      open: "Open the app's settings",
    },
    settings: "App settings",
    confirmDisconnect:
      "Disconnect the GitHub App? The panel forgets its keys; instances of private repositories cannot get new code until it is connected again.",
    notDisconnected: "Not disconnected",
    disconnect: "Disconnect",
    polling: (trigger: ReactNode, settings: ReactNode) => [
      "New code arrives through polling. For updates seconds after a push, add ",
      trigger,
      " to the update triggers (",
      settings,
      ", GitHub and updates) and restart the panel.",
    ],
    settingsLink: "Settings",
    removeTitle: "Remove the app on GitHub too",
    removeText:
      "The panel no longer holds its keys. To end its access completely, uninstall it and delete it on GitHub.",
    deleteApp: "Delete the app",
    uninstallFrom: (account: string) => `Uninstall from ${ltr(account)}`,
    where: "On the app's page: Advanced, Delete GitHub App.",
  },
  keys: {
    confirmDelete: (repo: string) => `Delete the key of ${ltr(repo)}? Remove it on GitHub too.`,
    deleted: "Key deleted",
  },
  return: {
    created: "GitHub App created",
    createdText: "Now install it on your account or organisation.",
    requested: "Installation requested",
    requestedText: "An owner of the organisation must approve it on GitHub; then press Refresh.",
    nothing: "Nothing to record",
    installed: "Installed",
    oneMore: "One more step on GitHub: choose the repository.",
    installedText: "The panel can now read the repositories you allowed.",
    back: "Back to Code access",
    finishing: "Finishing with GitHub…",
  },
};

const ar: typeof en = {
  title: "الوصول إلى الشيفرة",
  lead: "كيف تقرأ اللوحة شيفرتك وتعلم بالدفعات الجديدة. اربط كل مستودع خاص مرة واحدة.",
  connect: {
    title: "اربط GitHub",
    text: "ينشئ GitHub تطبيقًا خاصًا لهذه اللوحة لا يستطيع إلا قراءة الشيفرة. ثم تختار المستودعات التي يمكنه قراءتها.",
    cannot: "تعذّر الربط",
    continue: "تابع على GitHub",
    whose: "مستودعات من ستستخدمها البيئات؟",
    whoseText:
      "لا يعمل تطبيق GitHub الخاص إلا على الحساب الذي يملكه. ولمستودعات شركة، أنشئه ضمن مؤسسة الشركة: يجب أن تكون من مالكي تلك المؤسسة على GitHub.",
    organisation: "مؤسسة",
    organisationText: "مستودعات شركة. يعود التطبيق إلى المؤسسة.",
    personal: "حسابي الشخصي",
    personalText: "مستودعات حسابك الشخصي على GitHub فقط.",
    organisationField: "المؤسسة",
    organisationHint: "كما في github.com/acme: ‏acme",
    then: (button) => [
      "على GitHub، تحقّق من الاسم واضغط ",
      button,
      ". يعيدك GitHub إلى هنا؛ ثم ثبّت التطبيق واختر مستودعاته.",
    ],
    createButton: "Create GitHub App",
    createRepositories: "السماح بإنشاء المستودعات أيضًا",
    createRepositoriesText:
      "يضيف صلاحية Administration: write، ليبدأ المشروع الجديد من مستودع جديد فارغ في المؤسسة. وتبقى الشيفرة للقراءة فقط.",
    repositoryGuard: "السماح بحارس المستودع أيضًا",
    repositoryGuardText:
      "يضيف صلاحيات الكتابة Administration وContents وPull requests وWorkflows وقراءة Checks، لتقترح المشاريع فحوصات CI عبر طلبات السحب وتضع قواعد الفروع. ويمكنك إضافتها لاحقًا بدلًا من ذلك، فقط حين يشغّل مشروع الحارس.",
  },
  installations: {
    title: "مثبّت على",
    read: "قُرئ من GitHub",
    notRead: "لم يُقرأ",
    install: "ثبّت على GitHub",
    notInstalled: (button) => [
      "لم يُثبَّت بعد: اضغط ",
      button,
      " واختر المستودعات (كلها، أو مستودعات محددة). تظهر هنا عمليات التثبيت التي تتم على GitHub خلال دقيقة.",
    ],
    nonePublic: "لم يُستخدم بعد. اربط مستودعًا من الأعلى: عندها يضيف GitHub التطبيق إلى حسابه.",
    columns: { account: "الحساب", repositories: "المستودعات", since: "منذ" },
    suspended: "معلّق",
    all: "الكل",
    selected: "محددة",
    choose: "اختر المستودعات",
    forget: "انسَ",
    confirmForget: (account) => `نسيان التثبيت على ${ltr(account)}؟ أزل تثبيت التطبيق هناك على GitHub أيضًا.`,
  },
  app: {
    title: "تطبيق GitHub",
    connected: "مرتبط",
    readOnly: "وصول للقراءة فقط إلى حسابات كاملة",
    intro:
      "اربط حسابك على GitHub أو مؤسسة شركتك مرة واحدة، فتقرأ اللوحة كل مستودع تسمح به، مع الوحدات الفرعية: دون مفتاح لكل مستودع. الوصول للقراءة فقط ويمكن قصره على مستودعات محددة.",
    connect: "اربط GitHub",
    superAdmin: "يربط المسؤول الأعلى تطبيق GitHub.",
    owned: (owner, organisation, everywhere) =>
      ` · يملكه ${ltr(owner)} (${organisation ? "مؤسسة" : "حساب شخصي"})؛ ${everywhere ? "يمكن إضافته إلى أي مستودع، ولا تستخدم اللوحة إلا ما رُبط هنا" : "ولا يمكن تثبيته إلا هناك"}`,
    others: {
      title: "استخدامه لمستودعات حسابات أخرى",
      works:
        "كل ما رُبط حتى الآن يعمل كما هو. لا يلزم هذا إلا لمستودعات حسابات أخرى، أو ليربط من يدير مستودعًا دون المؤسسة مستودعه بنفسه.",
      private: "في إعدادات التطبيق على GitHub: ‏Advanced ثم Make public. وتظل اللوحة تتجاهل كل من لم تقبله.",
      members:
        "في Permissions and events ثم Organization permissions اجعل Members على No access. عندها يتوقف تسجيل الدخول بعضوية المؤسسة والوصول بحسب فريق GitHub.",
      administration:
        "في Permissions and events ثم Repository permissions اجعل Administration على No access. عندها يتوقف إنشاء المستودعات من اللوحة وحارس المستودع.",
      other: (name) => `في Permissions and events ثم Organization permissions اجعل ${ltr(name)} على No access.`,
      after:
        "تلاحظ اللوحة ذلك خلال عشر دقائق. وما دامت لـ‏Members أو Administration صلاحية فلا يضيف التطبيقَ إلى مؤسسة إلا أحدُ مالكيها.",
      open: "افتح إعدادات التطبيق",
    },
    settings: "إعدادات التطبيق",
    confirmDisconnect:
      "فصل تطبيق GitHub؟ تنسى اللوحة مفاتيحه؛ ولا تستطيع بيئات المستودعات الخاصة جلب شيفرة جديدة حتى يُربط مجددًا.",
    notDisconnected: "لم يُفصل",
    disconnect: "افصل",
    polling: (trigger, settings) => [
      "تصل الشيفرة الجديدة عبر الفحص الدوري. ولتحديثات بعد ثوانٍ من الدفع، أضف ",
      trigger,
      " إلى مشغّلات التحديث (",
      settings,
      "، GitHub والتحديثات) وأعد تشغيل اللوحة.",
    ],
    settingsLink: "الإعدادات",
    removeTitle: "أزل التطبيق على GitHub أيضًا",
    removeText: "لم تعد اللوحة تحتفظ بمفاتيحه. لإنهاء وصوله تمامًا، أزل تثبيته واحذفه على GitHub.",
    deleteApp: "احذف التطبيق",
    uninstallFrom: (account) => `أزل التثبيت من ${ltr(account)}`,
    where: "في صفحة التطبيق: Advanced، ثم Delete GitHub App.",
  },
  keys: {
    confirmDelete: (repo) => `حذف مفتاح ${ltr(repo)}؟ أزله على GitHub أيضًا.`,
    deleted: "حُذف المفتاح",
  },
  return: {
    created: "أُنشئ تطبيق GitHub",
    createdText: "ثبّته الآن على حسابك أو مؤسستك.",
    requested: "طُلب التثبيت",
    requestedText: "يجب أن يوافق عليه أحد مالكي المؤسسة على GitHub؛ ثم اضغط «تحديث».",
    nothing: "لا شيء لتسجيله",
    installed: "ثُبّت",
    oneMore: "بقيت خطوة واحدة على GitHub: اختر المستودع.",
    installedText: "تستطيع اللوحة الآن قراءة المستودعات التي سمحت بها.",
    back: "العودة إلى الوصول إلى الشيفرة",
    finishing: "جارٍ الإنهاء مع GitHub…",
  },
};

export default { en, ar };
