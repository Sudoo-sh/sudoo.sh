// The fix a failed build offers (components/BuildFix.tsx, projects/build_fixes.py).

const en = {
  title: "Suggested fix",
  kinds: {
    missing_dependency: {
      title: "Add the missing module to the manifest's dependencies",
      explanation: "The module uses a record of another module that it does not depend on, so Odoo may load it first.",
    },
    version_prefix: {
      title: "Give the module a version of this Odoo series",
      explanation: "The manifest's version starts with another Odoo series, which this Odoo refuses.",
    },
    missing_data_file: {
      title: "Remove the file that does not exist from the manifest",
      explanation: "The manifest lists a file that is not in the repository.",
    },
    xml_syntax: {
      title: "Write the bare & of the XML file as &amp;",
      explanation: "An XML file has a bare &, which XML does not allow; written &amp; the file is valid again.",
    },
    python_requirement: {
      title: "Add the Python library to requirements.txt",
      explanation:
        "Code imports a Python library that is not installed. Once it is in requirements.txt, the next build installs it for this instance.",
    },
  },
  captured: {
    module: "Module",
    dependency: "Dependency",
    version: "Version",
    series: "Odoo series",
    file: "File",
    line: "Line",
    package: "Package",
  },
  review: "Review the change before you use it: the panel never changes your branch by itself.",
  copyPatch: "Copy the patch",
  copied: "Copied",
  applyHint: "To apply it yourself: save the patch to a file and run git apply on it in the repository.",
  open: "Open a pull request with this fix",
  opening: "Opening the pull request…",
  opened: (number: number) => `Pull request #${number}`,
  openedText: "The fix is proposed on GitHub from a branch of the panel's own. Review and merge it there.",
  and: "and",
  missing: (names: string) => `To open pull requests, the GitHub App needs ${names}. Until then, copy the patch.`,
};

const ar: typeof en = {
  title: "إصلاح مقترح",
  kinds: {
    missing_dependency: {
      title: "إضافة الوحدة الناقصة إلى اعتماديات ملف البيان",
      explanation: "تستخدم الوحدة سجلًا من وحدة أخرى لا تعتمد عليها، فقد يحمّلها Odoo قبلها.",
    },
    version_prefix: {
      title: "إعطاء الوحدة إصدارًا من سلسلة Odoo هذه",
      explanation: "يبدأ إصدار ملف البيان بسلسلة Odoo أخرى، وهذا ما يرفضه Odoo هذا.",
    },
    missing_data_file: {
      title: "حذف الملف غير الموجود من ملف البيان",
      explanation: "يذكر ملف البيان ملفًا غير موجود في المستودع.",
    },
    xml_syntax: {
      title: "كتابة العلامة & المكشوفة في ملف XML على هيئة &amp;",
      explanation: "في ملف XML علامة & مكشوفة لا يسمح بها XML، وبكتابتها &amp; يعود الملف صالحًا.",
    },
    python_requirement: {
      title: "إضافة مكتبة Python إلى requirements.txt",
      explanation:
        "تستورد الشيفرة مكتبة Python غير مثبتة. بعد إضافتها إلى requirements.txt يثبّتها البناء التالي لهذه البيئة.",
    },
  },
  captured: {
    module: "الوحدة",
    dependency: "الاعتمادية",
    version: "الإصدار",
    series: "سلسلة Odoo",
    file: "الملف",
    line: "السطر",
    package: "الحزمة",
  },
  review: "راجع التغيير قبل استخدامه: لا تغيّر اللوحة فرعك من تلقاء نفسها أبدًا.",
  copyPatch: "نسخ التعديل",
  copied: "نُسخ",
  applyHint: "لتطبيقه بنفسك: احفظ التعديل في ملف ثم شغّل عليه الأمر `git apply` في المستودع.",
  open: "فتح طلب سحب بهذا الإصلاح",
  opening: "جارٍ فتح طلب السحب…",
  opened: (number: number) => `طلب السحب رقم ${number}`,
  openedText: "اقتُرح الإصلاح على GitHub من فرع خاص باللوحة. راجعه وادمجه هناك.",
  and: "و",
  missing: (names: string) => `لفتح طلبات السحب يحتاج تطبيق GitHub إلى ${names}. وحتى ذلك الحين انسخ التعديل.`,
};

export default { en, ar };
