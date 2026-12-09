/** Restore to a new instance (components/RestoreToNew.tsx), and the line on an instance made from a backup. */

import type { ReactNode } from "react";

const en = {
  button: "Restore to a new instance",
  buttonShort: "To a new instance",
  title: (when: string) => `Restore the backup of ${when} to a new instance`,
  text: (name: ReactNode) => [
    "A new instance is created from this backup, with the same Odoo version. ",
    name,
    " is not changed.",
  ],
  loading: "Reading the branches…",
  branch: "Branch",
  branchHint: "The instance's own branch, or another branch of the project in a stage the panel allows.",
  own: "its own branch",
  otherSeries: "another Odoo version",
  name: "Name of the new instance",
  nameHint: "Letters, numbers, spaces, dots, dashes and underscores; at most 40.",
  production:
    "The new instance is a production instance of this branch: it counts toward the production limits and is never paused or deleted automatically.",
  neutralised:
    "The copied data is neutralised: the new instance sends no e-mail and runs no scheduled actions until you switch them back on in Odoo.",
  create: "Create the instance",
  started: "Creating the new instance",
  startedText: "Its page follows the creation.",
  notStarted: "The new instance was not created",
  fromBackup: (instance: ReactNode, when: string) => ["Restored from a backup of ", instance, ` taken ${when}`],
  fromBackupFile: (file: string) => `Backup file: ${file}`,
};

const ar: typeof en = {
  button: "استعادة إلى بيئة جديدة",
  buttonShort: "إلى بيئة جديدة",
  title: (when) => `استعادة نسخة ${when} الاحتياطية إلى بيئة جديدة`,
  text: (name) => ["تُنشأ بيئة جديدة من هذه النسخة الاحتياطية، بإصدار أودو نفسه. ", name, " لا تتغير."],
  loading: "جارٍ قراءة الفروع…",
  branch: "الفرع",
  branchHint: "فرع البيئة نفسه، أو فرع آخر في المشروع بمرحلة تسمح بها اللوحة.",
  own: "فرعها نفسه",
  otherSeries: "إصدار آخر من أودو",
  name: "اسم البيئة الجديدة",
  nameHint: "حروف وأرقام ومسافات ونقاط وشرطات وشرطات سفلية؛ 40 على الأكثر.",
  production: "البيئة الجديدة بيئة إنتاج لهذا الفرع: تُحسب ضمن حدود الإنتاج، ولا تُوقف مؤقتًا ولا تُحذف تلقائيًا أبدًا.",
  neutralised: "تُحيَّد البيانات المنسوخة: لا ترسل البيئة الجديدة بريدًا ولا تشغّل إجراءات مجدولة حتى تعيد تشغيلها في أودو.",
  create: "أنشئ البيئة",
  started: "جارٍ إنشاء البيئة الجديدة",
  startedText: "تتابع صفحتها الإنشاء.",
  notStarted: "لم تُنشأ البيئة الجديدة",
  fromBackup: (instance, when) => ["مستعادة من نسخة احتياطية لـ ", instance, ` أُخذت ${when}`],
  fromBackupFile: (file) => `ملف النسخة الاحتياطية: ${file}`,
};

export default { en, ar };
