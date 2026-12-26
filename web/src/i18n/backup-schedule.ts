// The words of the backup schedule (components/BackupScheduleSettings.tsx: a project's and a branch's Settings tab;
// the sentence on an instance's Backups tab) and of backup storage (components/BackupStorage.tsx: the Backups page,
// and "Restore from backup storage" on an instance's Backups tab).

import { ltr } from "./plural.ts";

const en = {
  title: "Backup schedule",
  projectText:
    "How often this project's instances are backed up automatically. A project may back up more often than the server's setting for a stage, never less; its branches may back up more often still.",
  aloneText:
    "How often this project's instances are backed up automatically. A project may back up more often than the server's setting for a stage, never less.",
  branchText:
    "How often this branch's instances are backed up automatically. A branch may back up more often than its project, never less.",
  inherit: (value: string) => `Inherit (${value})`,
  values: {
    daily: "Daily",
    "12h": "Every 12 hours",
    "8h": "Every 8 hours",
    "6h": "Every 6 hours",
    "4h": "Every 4 hours",
    "3h": "Every 3 hours",
    "2h": "Every 2 hours",
    "1h": "Every hour",
  } as Record<string, string>,
  lessOften: "Less often than the level above",
  server: (production: string, staging: string, development: string) =>
    `Server setting: production ${production}, staging ${staging}, development ${development}.`,
  dailyStays: "Every N hours adds hourly backups; the daily backup is still taken.",
  ignored: "The value set here backs up less often than the level above, so that one applies.",
  sources: {
    project: "Set on this project",
    branch: "Set on this branch",
    fromProject: "From the project",
    fromServer: "From the server setting",
  },
  readOnly: "You can see these settings; changing them needs the right to manage this project.",
  save: "Save",
  saved: "Saved",
  notSaved: "The backup schedule was not saved",
  changed: (who: string, when: string) => `Changed by ${who} ${when}`,
  // the sentence on the Backups tab
  sentenceOff: "Automatic backups are off for this stage: back it up by hand.",
  sentenceDaily: (time: string, zone: string, always: boolean) =>
    always
      ? `Backed up automatically every day at ${ltr(time)} (${ltr(zone)}).`
      : `Backed up automatically every day at ${ltr(time)} (${ltr(zone)}) when it was used since its last backup.`,
  sentenceHours: (hours: number, time: string, zone: string, keep: number) =>
    `Backed up every ${hours === 1 ? "hour" : `${hours} hours`} from ${ltr(time)} (${ltr(zone)}) while it is used, and every day at ${ltr(time)}; the newest ${keep} hourly backups are kept.`,
  sentenceFrom: { project: "Set by its project.", branch: "Set by its branch." } as Record<string, string>,
  // backup storage
  storageTitle: "Backup storage",
  storageText:
    "Copies of backups kept on other storage. Each copy is encrypted before it leaves this server and checked against its checksum when it is read back.",
  storageNone: "No destination is set up. An administrator chooses them in Settings, Backups, Backup storage.",
  storagePlan: "Backup storage is part of the off-site backups of the Pro and Business plans.",
  encrypted: "Encrypted",
  notEncrypted: "Not encrypted",
  limit: (kbps: number) => (kbps ? `Limited to ${kbps} KB/s` : "No speed limit"),
  lastOk: (file: string, when: string) => `Last copy: ${ltr(file)}, ${when}`,
  lastFailed: (when: string) => `Last copy failed ${when}`,
  never: "No copy yet",
  test: "Test",
  testing: "Testing...",
  testOk: "It works: a test file was written, listed, read back and deleted.",
  problems: {
    full: "The destination is full",
    unreachable: "The destination cannot be reached",
    error: "The destination failed",
  } as Record<string, string>,
  copies: "Copies",
  showCopies: "Show copies",
  noCopies: "No copies here yet.",
  file: "File",
  instance: "Instance",
  kind: "Kind",
  size: "Size",
  taken: "Taken",
  verify: "Check",
  verifyOk: "The copy matches its checksum and decrypts.",
  verifyUnrecorded:
    "This copy was made before the panel kept its own record of copies, so it was checked only against the checksum stored beside it.",
  delete: "Delete",
  deleteTitle: "Delete this copy?",
  deleteText: (file: string) =>
    `The copy ${ltr(file)} and its checksum are deleted from the destination. This cannot be undone.`,
  deleted: "Copy deleted",
  failed: "It did not work",
  restoreFrom: "Restore from backup storage",
  restoreText:
    "Choose a copy kept in backup storage. It is downloaded and checked first, then restored like any backup: the current state is backed up before.",
  restoreChoose: "Restore this copy",
  restoreConfirm: (file: string) => `Restore ${ltr(file)}`,
  close: "Close",
  loading: "Reading the copies...",
};

const ar: typeof en = {
  title: "جدول النسخ الاحتياطي",
  projectText:
    "عدد مرات النسخ الاحتياطي التلقائي لبيئات هذا المشروع. يمكن للمشروع أن ينسخ أكثر من إعداد الخادم لأي مرحلة، لا أقل؛ ويمكن لفروعه أن تنسخ أكثر منه.",
  aloneText:
    "عدد مرات النسخ الاحتياطي التلقائي لبيئات هذا المشروع. يمكن للمشروع أن ينسخ أكثر من إعداد الخادم لأي مرحلة، لا أقل.",
  branchText: "عدد مرات النسخ الاحتياطي التلقائي لبيئات هذا الفرع. يمكن للفرع أن ينسخ أكثر من مشروعه، لا أقل.",
  inherit: (value: string) => `وراثة (${value})`,
  values: {
    daily: "يوميًا",
    "12h": "كل 12 ساعة",
    "8h": "كل 8 ساعات",
    "6h": "كل 6 ساعات",
    "4h": "كل 4 ساعات",
    "3h": "كل 3 ساعات",
    "2h": "كل ساعتين",
    "1h": "كل ساعة",
  } as Record<string, string>,
  lessOften: "أقل من المستوى الأعلى",
  server: (production: string, staging: string, development: string) =>
    `إعداد الخادم: الإنتاج ${production}، التجهيز ${staging}، التطوير ${development}.`,
  dailyStays: "النسخ كل N ساعات يضيف نسخًا كل ساعة؛ وتبقى النسخة اليومية.",
  ignored: "القيمة المحددة هنا تنسخ أقل من المستوى الأعلى، لذا تُطبَّق قيمته.",
  sources: {
    project: "محدد في هذا المشروع",
    branch: "محدد في هذا الفرع",
    fromProject: "من المشروع",
    fromServer: "من إعداد الخادم",
  },
  readOnly: "يمكنك رؤية هذه الإعدادات؛ وتغييرها يحتاج صلاحية إدارة هذا المشروع.",
  save: "احفظ",
  saved: "حُفظ",
  notSaved: "لم يُحفظ جدول النسخ الاحتياطي",
  changed: (who: string, when: string) => `غيّره ${who} ${when}`,
  sentenceOff: "النسخ الاحتياطي التلقائي متوقف لهذه المرحلة: انسخها يدويًا.",
  sentenceDaily: (time: string, zone: string, always: boolean) =>
    always
      ? `تُنسخ تلقائيًا كل يوم في ${ltr(time)} (${ltr(zone)}).`
      : `تُنسخ تلقائيًا كل يوم في ${ltr(time)} (${ltr(zone)}) إذا استُخدمت منذ آخر نسخة لها.`,
  sentenceHours: (hours: number, time: string, zone: string, keep: number) =>
    `تُنسخ ${hours === 1 ? "كل ساعة" : `كل ${hours} ساعات`} بدءًا من ${ltr(time)} (${ltr(zone)}) ما دامت مستخدمة، وكل يوم في ${ltr(time)}؛ ويُحتفظ بأحدث ${keep} نسخة كل ساعة.`,
  sentenceFrom: { project: "يحدده مشروعها.", branch: "يحدده فرعها." } as Record<string, string>,
  storageTitle: "تخزين النسخ الاحتياطية",
  storageText:
    "نسخ من النسخ الاحتياطية محفوظة على تخزين آخر. تُشفَّر كل نسخة قبل أن تغادر هذا الخادم، ويُتحقق منها بمجموعها الاختباري عند قراءتها.",
  storageNone: "لم تُعدّ أي وجهة. يختارها المسؤول من الإعدادات، النسخ الاحتياطية، تخزين النسخ الاحتياطية.",
  storagePlan: "تخزين النسخ الاحتياطية جزء من النسخ خارج الخادم في خطتي Pro وBusiness.",
  encrypted: "مشفّرة",
  notEncrypted: "غير مشفّرة",
  limit: (kbps: number) => (kbps ? `محدودة بـ ${kbps} كيلوبايت/ث` : "بلا حد للسرعة"),
  lastOk: (file: string, when: string) => `آخر نسخة: ${ltr(file)}، ${when}`,
  lastFailed: (when: string) => `فشلت آخر نسخة ${when}`,
  never: "لا توجد نسخة بعد",
  test: "اختبر",
  testing: "جارٍ الاختبار...",
  testOk: "تعمل: كُتب ملف اختبار وظهر في القائمة وقُرئ ثم حُذف.",
  problems: {
    full: "الوجهة ممتلئة",
    unreachable: "تعذّر الوصول إلى الوجهة",
    error: "فشلت الوجهة",
  } as Record<string, string>,
  copies: "النسخ",
  showCopies: "اعرض النسخ",
  noCopies: "لا توجد نسخ هنا بعد.",
  file: "الملف",
  instance: "البيئة",
  kind: "النوع",
  size: "الحجم",
  taken: "أُخذت",
  verify: "تحقّق",
  verifyOk: "النسخة مطابقة لمجموعها الاختباري وتُفك شفرتها.",
  verifyUnrecorded:
    "أُخذت هذه النسخة قبل أن تحتفظ اللوحة بسجلها الخاص للنسخ، لذلك جرى التحقق منها فقط مقابل المجموع الاختباري المحفوظ بجانبها.",
  delete: "احذف",
  deleteTitle: "أتحذف هذه النسخة؟",
  deleteText: (file: string) => `تُحذف النسخة ${ltr(file)} ومجموعها الاختباري من الوجهة. لا يمكن التراجع عن ذلك.`,
  deleted: "حُذفت النسخة",
  failed: "لم ينجح ذلك",
  restoreFrom: "استعد من تخزين النسخ",
  restoreText:
    "اختر نسخة محفوظة في تخزين النسخ الاحتياطية. تُنزَّل ويُتحقق منها أولًا، ثم تُستعاد مثل أي نسخة احتياطية: تُنسخ الحالة الحالية قبلها.",
  restoreChoose: "استعد هذه النسخة",
  restoreConfirm: (file: string) => `استعد ${ltr(file)}`,
  close: "أغلق",
  loading: "جارٍ قراءة النسخ...",
};

export default { en, ar };
