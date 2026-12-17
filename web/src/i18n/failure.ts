// The words of "Why it failed" (components/WhyItFailed.tsx): the failed step, the reason, the error details and, for
// a repository the panel cannot read, the fix next to it.
import type { ReactNode } from "react";
import { ltr } from "./plural.ts";

const en = {
  title: "Why it failed",
  step: "Failed at",
  details: "Error details",
  detailsHint:
    "Only the lines that explain the failure. The server's log has everything; your administrator can read it.",
  copy: "Copy the error details",
  copied: "Copied",
  noReason: "This step failed without a message. The server's log has the details; your administrator can read it.",
  kinds: {
    repository: "Repository access",
    git: "Git",
    requirements: "Python requirements",
    tests: "Tests",
    odoo: "Odoo",
    other: "Other",
  },
  fix: {
    title: "Give the panel access to the repository",
    intro: (repository: ReactNode) => [
      "The panel cannot read ",
      repository,
      ". Choose one of these, then check again.",
    ],
    appTitle: "Recommended: give the panel's GitHub App access to it",
    appText: "On GitHub, open the App's installation and add the repository under Repository access.",
    openInstallation: "Open the GitHub App's installation",
    keyTitle: "Otherwise: create a deploy key for it (read-only)",
    keyText:
      "The panel makes a key that can only read this repository; add it on GitHub under Settings, Deploy keys, without write access.",
    createKey: "Create deploy key",
    addOnGitHub: "Add it on GitHub",
    checkAgain: "Check again",
    checking: "Checking…",
    accessOk: "Access OK",
    noAccess: "No access",
    main: "main",
    submodule: "submodule",
    allOk: "The panel can read every repository now.",
    retry: "Retry the update",
    retried: "The update started again.",
  },
  notified: {
    emailed: "The person who pushed was e-mailed.",
    noAddress:
      "Nobody could be e-mailed: GitHub gave no usable address for the person who pushed. The project's notification channels were told.",
    mailFailed: "The e-mail to the person who pushed could not be sent.",
  },
  rules: {
    odoo_unmet_dependency: {
      title: "A module needs another module that is missing",
      explanation:
        "A module lists another module in its dependencies, but that module is not in the code the instance uses.",
      fix: "Add the missing module to the repository (or to the instance's repositories), or remove it from the module's dependencies.",
    },
    odoo_xml_parse_error: {
      title: "A module has an error in an XML file",
      explanation: "Odoo stopped while reading a view or data file of a module. The file and line are shown.",
      fix: "Open that file at that line and fix the XML (a field that does not exist, a bad inheritance, a missing tag).",
    },
    odoo_external_id_missing: {
      title: "A file refers to a record that does not exist",
      explanation: "A view, menu or data file refers to an external id that was not loaded before it.",
      fix: "Check the module's dependencies, and that the file defining the record comes earlier in the manifest 'data' list.",
    },
    python_syntax_error: {
      title: "A Python file has a syntax error",
      explanation: "Python could not read a file of a module.",
      fix: "Open that file at that line and fix the syntax.",
    },
    pip_no_matching_distribution: {
      title: "A Python package could not be found",
      explanation: "pip could not find the package (or the version) in a module's requirements.",
      fix: "Check the name and the version in requirements.txt, and that it supports the Python of this Odoo version.",
    },
    pip_conflict: {
      title: "Two Python requirements conflict",
      explanation: "pip cannot find versions of the requirements that work together.",
      fix: "Loosen or align the versions in requirements.txt files, then try again.",
    },
    python_module_missing: {
      title: "A Python library is missing",
      explanation: "Code imports a Python library that is not installed in this Odoo.",
      fix: "Add the library to requirements.txt in the module's repository: the next build installs it for this instance. If builds do not install requirements here, install it from the instance's Terminal (pip install <library>).",
    },
    port_in_use: {
      title: "A port is already in use",
      explanation: "Another program on the server already uses a port this step needs.",
      fix: "Ask the administrator which program uses it, or choose another port.",
    },
    access_csv_error: {
      title: "The access rights file has a problem",
      explanation: "Odoo could not load the access rights of a module (ir.model.access.csv).",
      fix: "Check the model names and the group ids in that file.",
    },
  },
  submodule: {
    title: "A submodule was not downloaded",
    path: "Submodule",
    repository: "Repository",
    project: "Project",
    host: "Host",
    reason: {
      other_project: (path: string, repository: string, project: string) =>
        `The submodule ${path} (${repository}) is the repository of the project ${project}, so it was not downloaded.`,
      private_address: (path: string, host: string) =>
        `The submodule ${path} points at a private or local address (${host}), so it was not downloaded.`,
      host_not_found: (path: string, host: string) =>
        `The host of the submodule ${path} (${host}) could not be found, so it was not downloaded.`,
      bad_address: (path: string, address: string) =>
        `The submodule ${path} has an address the panel does not fetch (${address}).`,
      too_deep: (path: string) =>
        `The submodules under ${path} are nested more than 8 levels deep, so the deeper ones were not downloaded.`,
    },
    todo: {
      other_project: (project: string) =>
        `To allow it, add ${project} under Settings > Projects allowed as submodules of this project (needs access to both projects).`,
      other_project_no_home:
        "This code is not the repository of a project, so no project can allow it: ask a super admin to turn on Submodules of other projects in the panel's settings, or use the code through a project.",
      private_address:
        "Submodules must come from a public server such as GitHub: change its url in the repository's .gitmodules, push the change and try again.",
      host_not_found:
        "Check its url in the repository's .gitmodules for a typing mistake and that the server can reach that host, then try again.",
      bad_address:
        "Change its url in the repository's .gitmodules to an https:// or git@ address (such as https://github.com/owner/repo.git), push the change and try again.",
      too_deep: "Flatten the submodules (add the deep ones to the repository directly), push the change and try again.",
    },
    open: "Open Projects allowed as submodules",
    unnamed: "(no path)",
  },
  ruleLabels: {
    found: "What we found",
    whatToDo: "What to do",
    module: "Module",
    file: "File",
    line: "Line in the file",
    excerptLine: "Line in the error details",
    showLine: "Show it",
    package: "Package",
    port: "Port",
  },
};

const ar: typeof en = {
  title: "سبب الفشل",
  step: "فشلت في",
  details: "تفاصيل الخطأ",
  detailsHint: "الأسطر التي تشرح الفشل فقط. في سجل الخادم كل شيء؛ ويستطيع مسؤول اللوحة قراءته.",
  copy: "نسخ تفاصيل الخطأ",
  copied: "نُسخت",
  noReason: "فشلت هذه الخطوة دون رسالة. في سجل الخادم التفاصيل؛ ويستطيع مسؤول اللوحة قراءته.",
  kinds: {
    repository: "الوصول إلى المستودع",
    git: "Git",
    requirements: "متطلبات Python",
    tests: "الاختبارات",
    odoo: "Odoo",
    other: "أخرى",
  },
  fix: {
    title: "امنح اللوحة صلاحية الوصول إلى المستودع",
    intro: (repository) => ["لا تستطيع اللوحة قراءة ", repository, ". اختر إحدى الطريقتين، ثم تحقّق من جديد."],
    appTitle: "الطريقة الموصى بها: امنح تطبيق GitHub الخاص باللوحة صلاحية الوصول إليه",
    appText: "في GitHub، افتح إعدادات تثبيت التطبيق وأضف المستودع ضمن Repository access.",
    openInstallation: "افتح إعدادات تثبيت تطبيق GitHub",
    keyTitle: "وإلا: أنشئ له مفتاح نشر (للقراءة فقط)",
    keyText:
      "تُنشئ اللوحة مفتاحًا لا يستطيع إلا قراءة هذا المستودع؛ أضفه في GitHub ضمن Settings ثم Deploy keys، دون صلاحية الكتابة.",
    createKey: "إنشاء مفتاح نشر",
    addOnGitHub: "أضفه في GitHub",
    checkAgain: "تحقّق من جديد",
    checking: "جارٍ التحقق…",
    accessOk: "الوصول متاح",
    noAccess: "لا وصول",
    main: "الرئيسي",
    submodule: "وحدة فرعية",
    allOk: "تستطيع اللوحة الآن قراءة كل المستودعات.",
    retry: "أعد محاولة التحديث",
    retried: "بدأ التحديث من جديد.",
  },
  notified: {
    emailed: "أُرسل بريد إلى من دفع الإيداع.",
    noAddress: "تعذّر مراسلة أحد: لم يقدّم GitHub عنوانًا صالحًا لمن دفع الإيداع. أُبلغت قنوات إشعارات المشروع.",
    mailFailed: "تعذّر إرسال البريد إلى من دفع الإيداع.",
  },
  rules: {
    odoo_unmet_dependency: {
      title: "وحدة تحتاج وحدة أخرى غير موجودة",
      explanation: "تذكر إحدى الوحدات وحدة أخرى في اعتمادياتها، لكن تلك الوحدة ليست ضمن الشيفرة التي يستخدمها المثيل.",
      fix: "أضف الوحدة الناقصة إلى المستودع (أو إلى مستودعات المثيل)، أو احذفها من اعتماديات الوحدة.",
    },
    odoo_xml_parse_error: {
      title: "خطأ في ملف XML داخل وحدة",
      explanation: "توقف Odoo أثناء قراءة ملف عرض أو بيانات في إحدى الوحدات. يظهر الملف والسطر.",
      fix: "افتح ذلك الملف عند ذلك السطر وأصلح الـ XML (حقل غير موجود، وراثة خاطئة، وسم ناقص).",
    },
    odoo_external_id_missing: {
      title: "ملف يشير إلى سجل غير موجود",
      explanation: "يشير عرض أو قائمة أو ملف بيانات إلى معرّف خارجي لم يُحمَّل قبله.",
      fix: "تحقق من اعتماديات الوحدة، ومن أن الملف الذي يعرّف السجل يأتي قبله في قائمة data في ملف manifest.",
    },
    python_syntax_error: {
      title: "خطأ في صياغة ملف بايثون",
      explanation: "تعذّر على بايثون قراءة ملف في إحدى الوحدات.",
      fix: "افتح ذلك الملف عند ذلك السطر وأصلح الصياغة.",
    },
    pip_no_matching_distribution: {
      title: "تعذّر العثور على حزمة بايثون",
      explanation: "لم يجد pip الحزمة (أو الإصدار) المذكورة في متطلبات إحدى الوحدات.",
      fix: "تحقق من الاسم والإصدار في requirements.txt، ومن أنها تدعم إصدار بايثون في هذا الإصدار من Odoo.",
    },
    pip_conflict: {
      title: "تعارض بين متطلبات بايثون",
      explanation: "لا يجد pip إصدارات للمتطلبات تعمل معًا.",
      fix: "خفّف الإصدارات أو وحّدها في ملفات requirements.txt ثم حاول مجددًا.",
    },
    python_module_missing: {
      title: "مكتبة بايثون ناقصة",
      explanation: "تستورد الشيفرة مكتبة بايثون غير مثبّتة في Odoo.",
      fix: "أضف المكتبة إلى requirements.txt في مستودع الوحدة: يثبّتها البناء التالي لهذه البيئة. وإن كانت البناءات لا تثبّت المتطلبات هنا فثبّتها من طرفية البيئة (pip install <المكتبة>).",
    },
    port_in_use: {
      title: "منفذ مستخدم بالفعل",
      explanation: "برنامج آخر على الخادم يستخدم منفذًا تحتاجه هذه الخطوة.",
      fix: "اسأل مسؤول الخادم أي برنامج يستخدمه، أو اختر منفذًا آخر.",
    },
    access_csv_error: {
      title: "مشكلة في ملف صلاحيات الوصول",
      explanation: "تعذّر على Odoo تحميل صلاحيات الوصول في إحدى الوحدات (ir.model.access.csv).",
      fix: "تحقق من أسماء النماذج ومعرّفات المجموعات في ذلك الملف.",
    },
  },
  submodule: {
    title: "لم تُنزَّل وحدة فرعية",
    path: "الوحدة الفرعية",
    repository: "المستودع",
    project: "المشروع",
    host: "الخادم",
    reason: {
      other_project: (path, repository, project) =>
        `الوحدة الفرعية ${ltr(path)} (${ltr(repository)}) هي مستودع المشروع ${project}، لذا لم تُنزَّل.`,
      private_address: (path, host) =>
        `تشير الوحدة الفرعية ${ltr(path)} إلى عنوان خاص أو محلي (${ltr(host)})، لذا لم تُنزَّل.`,
      host_not_found: (path, host) => `تعذّر العثور على خادم الوحدة الفرعية ${ltr(path)} (${ltr(host)})، لذا لم تُنزَّل.`,
      bad_address: (path, address) => `للوحدة الفرعية ${ltr(path)} عنوان لا تجلبه اللوحة (${ltr(address)}).`,
      too_deep: (path) => `الوحدات الفرعية تحت ${ltr(path)} متداخلة لأكثر من 8 مستويات، لذا لم تُنزَّل الأعمق منها.`,
    },
    todo: {
      other_project: (project) =>
        `للسماح بها، أضف ${project} في الإعدادات > المشاريع المسموح بها كوحدات فرعية لهذا المشروع (يلزم وصول إلى المشروعين كليهما).`,
      other_project_no_home:
        "هذه الشيفرة ليست مستودع مشروع، فلا يستطيع أي مشروع السماح بها: اطلب من مدير أعلى تفعيل الوحدات الفرعية من مشاريع أخرى في إعدادات اللوحة، أو استخدم الشيفرة عبر مشروع.",
      private_address:
        "يجب أن تأتي الوحدات الفرعية من خادم عام مثل GitHub: غيّر عنوانها في ملف ⁦.gitmodules⁩ في المستودع، وادفع التغيير، ثم أعد المحاولة.",
      host_not_found:
        "تحقق من عنوانها في ملف ⁦.gitmodules⁩ في المستودع بحثًا عن خطأ في الكتابة، ومن أن الخادم يستطيع الوصول إلى ذلك العنوان، ثم أعد المحاولة.",
      bad_address:
        "غيّر عنوانها في ملف ⁦.gitmodules⁩ في المستودع إلى عنوان ⁦https://⁩ أو ⁦git@⁩ (مثل ⁦https://github.com/owner/repo.git⁩)، وادفع التغيير، ثم أعد المحاولة.",
      too_deep: "قلّل تداخل الوحدات الفرعية (أضف العميقة منها إلى المستودع مباشرة)، وادفع التغيير، ثم أعد المحاولة.",
    },
    open: "فتح المشاريع المسموح بها كوحدات فرعية",
    unnamed: "(دون مسار)",
  },
  ruleLabels: {
    found: "ما وجدناه",
    whatToDo: "ما يمكن فعله",
    module: "الوحدة",
    file: "الملف",
    line: "السطر في الملف",
    excerptLine: "السطر في تفاصيل الخطأ",
    showLine: "أظهره",
    package: "الحزمة",
    port: "المنفذ",
  },
};

export default { en, ar };
