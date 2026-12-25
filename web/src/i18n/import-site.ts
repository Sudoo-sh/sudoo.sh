// "Import a site" (components/ImportSite.tsx): the files of an ERPNext backup from elsewhere into an instance.
import type { SitePart } from "@/lib/site-files";
import { ltr } from "./plural.ts";

const en = {
  button: "Import a site",
  title: "Import an ERPNext site",
  text: (name: string) =>
    `Replace the data of ${ltr(name)} with a site from another server. Make a backup of it there, with this command:`,
  command: "bench --site <site> backup --with-files",
  drop: "Drop the four files here, or choose them",
  dropMore: "Add or replace files",
  hint: "They are in the folder sites/<site>/private/backups of the old server.",
  parts: {
    "database.sql.gz": "Database",
    "files.tar": "Public files",
    "private-files.tar": "Private files",
    "site_config.json": "Configuration, with the encryption key",
  } satisfies Record<SitePart, string>,
  notChosen: "not chosen yet",
  notPart: (names: string) => `Not a part of such a backup: ${names}`,
  version: (version: string) =>
    `Every app of the site must be in this instance too, in the same or a newer version (this one runs version ${version}).`,
  safe: "What reaches out is switched off before the instance starts, as in a safe copy of production: e-mail, webhooks, payments, keys of other services. It cannot reach other networks.",
  productionWarning:
    "This is the production instance: its data is replaced. The imported site goes on as it was, so it sends e-mail and runs its timed jobs from here. Switch the old one off first.",
  before:
    "What the instance holds now is backed up first. When a step fails it is put back, and afterwards Rollback is offered for a while.",
  passwords:
    "Everybody keeps their password from the old site. The administrator gets the one shown on the Access tab.",
  upload: "Upload and import",
  uploading: (part: string, done: string, total: string) => `Uploading: ${part}, ${done} of ${total}`,
  resumed: (done: string) => `Continuing an earlier upload from ${done}.`,
  retrying: "The connection dropped: trying again…",
  checking: "Checking the files…",
  cancel: "Cancel the upload",
  started: "Import started",
  startedText: "Follow it in the Activity tab. The instance is not available until it is finished.",
  incomplete: "Something is missing in this backup",
  incompleteText: "Add the missing file, or go on without it.",
  goOn: "Import anyway",
  missing: {
    config:
      "The configuration was not given, and with it the encryption key: passwords saved in the site (of e-mail accounts and other services) cannot be read and have to be entered again. People's own passwords are not affected.",
    key: "The configuration has no encryption key: passwords saved in the site (of e-mail accounts and other services) cannot be read and have to be entered again. People's own passwords are not affected.",
    damaged_key:
      "The encryption key in the configuration is damaged: passwords saved in the site (of e-mail accounts and other services) cannot be read and have to be entered again. People's own passwords are not affected.",
    config_only: "The configuration was not given. Saved passwords of other services are deleted here in any case.",
    public_files: "The public files were not given: pictures and attachments kept there will be missing.",
    private_files: "The private files were not given: attachments kept there will be missing.",
  } as Record<string, string>,
  unfinishedTitle: "The import was not finished, so the instance stays off.",
  unfinishedText:
    "Its data is not whole. Roll back to what it held before, restore another backup, or import the site again.",
};

const ar: typeof en = {
  button: "استورد موقعًا",
  title: "استيراد موقع ERPNext",
  text: (name) => `استبدل بيانات ${ltr(name)} بموقع من خادم آخر. أنشئ هناك نسخة احتياطية منه بهذا الأمر:`,
  command: `bench --site ${"<الموقع>"} backup --with-files`,
  drop: "أفلت الملفات الأربعة هنا، أو اخترها",
  dropMore: "أضف ملفات أو استبدلها",
  hint: `تجدها في المجلد ${ltr("sites/<site>/private/backups")} على الخادم القديم.`,
  parts: {
    "database.sql.gz": "قاعدة البيانات",
    "files.tar": "الملفات العامة",
    "private-files.tar": "الملفات الخاصة",
    "site_config.json": "الإعدادات ومعها مفتاح التشفير",
  },
  notChosen: "لم يُختر بعد",
  notPart: (names) => `ليس جزءًا من هذه النسخة: ${ltr(names)}`,
  version: (version) =>
    `يجب أن يكون كل تطبيق في الموقع موجودًا في هذه البيئة أيضًا، بالإصدار نفسه أو أحدث (تعمل هذه البيئة بالإصدار ${version}).`,
  safe: "يُوقف كل ما يتصل بالخارج قبل أن تعمل البيئة، كما في النسخة الآمنة من الإنتاج: البريد وخطافات الويب والمدفوعات ومفاتيح الخدمات الأخرى. ولا يمكنها الوصول إلى شبكات أخرى.",
  productionWarning:
    "هذه بيئة الإنتاج: تُستبدل بياناتها. ويستمر الموقع المستورد كما كان، فيرسل البريد ويشغّل مهامه المجدولة من هنا. أطفئ الموقع القديم أولًا.",
  before:
    "تُنسخ بيانات البيئة الحالية احتياطيًا أولًا. وإذا فشلت خطوة أُعيدت كما كانت، ويُتاح التراجع بعد الاستيراد لبعض الوقت.",
  passwords: "يحتفظ الجميع بكلمات مرورهم من الموقع القديم. ويحصل المدير على الكلمة الظاهرة في تبويب الوصول.",
  upload: "ارفع واستورد",
  uploading: (part, done, total) => `جارٍ الرفع: ${part}، ${done} من ${total}`,
  resumed: (done) => `استئناف رفع سابق من ${done}.`,
  retrying: "انقطع الاتصال: تجري المحاولة مجددًا…",
  checking: "جارٍ فحص الملفات…",
  cancel: "ألغِ الرفع",
  started: "بدأ الاستيراد",
  startedText: "تابعه في تبويب النشاط. لا تكون البيئة متاحة حتى ينتهي.",
  incomplete: "ينقص هذه النسخة شيء",
  incompleteText: "أضف الملف الناقص، أو تابع دونه.",
  goOn: "استورد على أي حال",
  missing: {
    config:
      "لم تُعطَ الإعدادات ومعها مفتاح التشفير: لا يمكن قراءة كلمات المرور المحفوظة في الموقع (لحسابات البريد والخدمات الأخرى) ويجب إدخالها من جديد. ولا تتأثر كلمات مرور الأشخاص.",
    key: "لا تحتوي الإعدادات على مفتاح تشفير: لا يمكن قراءة كلمات المرور المحفوظة في الموقع (لحسابات البريد والخدمات الأخرى) ويجب إدخالها من جديد. ولا تتأثر كلمات مرور الأشخاص.",
    damaged_key:
      "مفتاح التشفير في الإعدادات تالف: لا يمكن قراءة كلمات المرور المحفوظة في الموقع (لحسابات البريد والخدمات الأخرى) ويجب إدخالها من جديد. ولا تتأثر كلمات مرور الأشخاص.",
    config_only: "لم تُعطَ الإعدادات. وتُحذف هنا كلمات المرور المحفوظة للخدمات الأخرى في كل حال.",
    public_files: "لم تُعطَ الملفات العامة: ستنقص الصور والمرفقات المحفوظة فيها.",
    private_files: "لم تُعطَ الملفات الخاصة: ستنقص المرفقات المحفوظة فيها.",
  },
  unfinishedTitle: "لم يكتمل الاستيراد، ولذلك تبقى البيئة متوقفة.",
  unfinishedText:
    "بياناتها غير مكتملة. تراجع إلى ما كان فيها من قبل، أو استعد نسخة احتياطية أخرى، أو استورد الموقع مرة أخرى.",
};

export default { en, ar };
