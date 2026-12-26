/** Deleting a project, alone or together with its instances (components/ProjectDelete.tsx). */

import type { ReactNode } from "react";

const en = {
  danger: "Delete the project",
  /** the same for a project without a repository */
  alone: {
    emptyText: "Only a project without instances can be deleted.",
    withText: "Deletes the project and all its instances, one by one. Each instance is backed up first.",
    refusedText: (n: number) =>
      `This project still has ${n === 1 ? "1 instance" : `${n} instances`}. Delete them first.`,
  },
  emptyText: "Only a project without instances can be deleted. The repository on GitHub is never touched.",
  withText:
    "Deletes the project and all its instances, one by one. Each instance is backed up first. The repository on GitHub is never touched.",
  refusedText: (n: number) =>
    `This project still has ${n === 1 ? "1 instance" : `${n} instances`}. Delete them first; the repository on GitHub is never touched.`,
  deleteProject: "Delete project",
  deleteWithInstances: "Delete project and instances",
  title: (name: string) => `Delete ${name}`,
  typeId: (id: ReactNode) => ["Type ", id, " to confirm."],
  listTitle: (n: number) => (n === 1 ? "This instance will be deleted" : `These ${n} instances will be deleted`),
  production: "Production",
  noBranch: "plain Odoo",
  backups:
    "Each instance gets its usual deletion backup before it is deleted. These backups are kept, as for any deleted instance.",
  order:
    "The instances are deleted one by one, then the project. If one cannot be deleted, the deletion stops there and the project is kept.",
  unfinished: (names: string) =>
    `Copies of production or imports that are not finished (${names}): no backup is taken of what they hold now. The last state each had before is kept, if there is one.`,
  productionWarning: (names: string) =>
    `Production instances are in this project (${names}). Their users lose access when they are deleted.`,
  typeName: (name: ReactNode) => ["Type the project's name ", name, " to confirm"],
  typeProduction: (word: ReactNode) => ["Type ", word, " as well"],
  tickProduction: "I understand that the production instances are deleted too",
  codeTitle: "Code sent by e-mail",
  codeText: "Your account has no second factor, so this deletion also needs a code sent to your e-mail address.",
  sendCode: "Send code",
  sendAgain: "Send again",
  sentTo: (address: string) => `Code sent to ${address}. It works for 10 minutes.`,
  notSent: "The code was not sent",
  blocked: "This project cannot be deleted right now",
  blockedReason: { creating: "being created", elsewhere: "on another server", busy: "busy" },
  started: "Deleting the project",
  startedText: "The instances are deleted one by one. You can follow it here.",
  deleted: "Project deleted",
  notDeleted: "The project was not deleted",
  failed: "The deletion stopped",
  failedText: "The project was kept. The job says which instance could not be deleted and why.",
};

const ar: typeof en = {
  danger: "حذف المشروع",
  alone: {
    emptyText: "لا يُحذف إلا مشروع بلا بيئات.",
    withText: "يحذف المشروع وكل بيئاته، واحدة تلو الأخرى. تُنسخ كل بيئة احتياطيًا أولًا.",
    refusedText: (n) =>
      `ما زال في هذا المشروع ${n === 1 ? "بيئة واحدة" : n === 2 ? "بيئتان" : `${n} بيئات`}. احذفها أولًا.`,
  },
  emptyText: "لا يُحذف إلا مشروع بلا بيئات. ولا يُمسّ المستودع في GitHub أبدًا.",
  withText: "يحذف المشروع وكل بيئاته، واحدة تلو الأخرى. تُنسخ كل بيئة احتياطيًا أولًا. ولا يُمسّ المستودع في GitHub أبدًا.",
  refusedText: (n) =>
    `ما زال في هذا المشروع ${n === 1 ? "بيئة واحدة" : n === 2 ? "بيئتان" : `${n} بيئات`}. احذفها أولًا؛ ولا يُمسّ المستودع في GitHub أبدًا.`,
  deleteProject: "حذف المشروع",
  deleteWithInstances: "حذف المشروع وبيئاته",
  title: (name) => `حذف ${name}`,
  typeId: (id) => ["اكتب ", id, " للتأكيد."],
  listTitle: (n) => (n === 1 ? "ستُحذف هذه البيئة" : `ستُحذف هذه البيئات (${n})`),
  production: "إنتاج",
  noBranch: "Odoo بلا مستودع",
  backups: "تحصل كل بيئة على نسخة الحذف الاحتياطية المعتادة قبل حذفها. وتُحفظ هذه النسخ كما لأي بيئة محذوفة.",
  order: "تُحذف البيئات واحدة تلو الأخرى، ثم المشروع. وإن تعذّر حذف إحداها توقف الحذف عندها وبقي المشروع.",
  unfinished: (names) =>
    `نسخ من الإنتاج أو عمليات استيراد لم تكتمل (${names}): لا تُؤخذ نسخة احتياطية مما فيها الآن. وتُحفظ آخر حالة كانت لكل منها قبل ذلك، إن وُجدت.`,
  productionWarning: (names) => `في هذا المشروع بيئات إنتاج (${names}). يفقد مستخدموها الوصول إليها حين تُحذف.`,
  typeName: (name) => ["اكتب اسم المشروع ", name, " للتأكيد"],
  typeProduction: (word) => ["واكتب ", word, " أيضًا"],
  tickProduction: "أفهم أن بيئات الإنتاج ستُحذف أيضًا",
  codeTitle: "رمز مرسل بالبريد",
  codeText: "ليس لحسابك عامل تحقق ثانٍ، لذا يحتاج هذا الحذف أيضًا إلى رمز يُرسل إلى بريدك الإلكتروني.",
  sendCode: "إرسال الرمز",
  sendAgain: "إرسال مجددًا",
  sentTo: (address) => `أُرسل الرمز إلى ${address}. يعمل مدة 10 دقائق.`,
  notSent: "لم يُرسل الرمز",
  blocked: "لا يمكن حذف هذا المشروع الآن",
  blockedReason: { creating: "قيد الإنشاء", elsewhere: "على خادم آخر", busy: "مشغولة" },
  started: "جارٍ حذف المشروع",
  startedText: "تُحذف البيئات واحدة تلو الأخرى. يمكنك متابعة ذلك هنا.",
  deleted: "حُذف المشروع",
  notDeleted: "لم يُحذف المشروع",
  failed: "توقف الحذف",
  failedText: "بقي المشروع. تذكر المهمة أي بيئة تعذّر حذفها وسبب ذلك.",
};

export default { en, ar };
