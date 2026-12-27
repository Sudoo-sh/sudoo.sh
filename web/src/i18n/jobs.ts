/**
 * Job titles ("Create instance") and step titles ("Starting Odoo") are written by the server in English. The panel
 * shows its own words for the ones it knows (exact titles, and patterns for titles with a value in them); anything
 * else is shown as the server sent it. Names, branches, versions and modules in a title stay left to right.
 */
import { countIn, ltr } from "./plural.ts";

const HOURS = { zero: "# ساعة", one: "ساعة واحدة", two: "ساعتين", few: "# ساعات", many: "# ساعة", other: "# ساعة" };
const DAYS = { zero: "# يوم", one: "يوم واحد", two: "يومين", few: "# أيام", many: "# يومًا", other: "# يوم" };
const arCount = (value: string, forms: typeof HOURS) =>
  Number.isInteger(Number(value)) ? countIn("ar", Number(value), forms) : `${value} ${forms.other.replace("# ", "")}`;

type Pattern = [RegExp, (...values: string[]) => string];

/** Arabic for exact English titles. */
const AR_EXACT: Record<string, string> = {
  // job titles (web/v1/instances.py ACTIONS, background.py, plugin_manager.py, integrity.py)
  "Create instance": "إنشاء البيئة",
  "Get latest code": "جلب أحدث شيفرة",
  "Change the release": "تغيير الإصدار",
  "Update submodules": "تحديث الوحدات الفرعية",
  Restart: "إعادة التشغيل",
  Start: "التشغيل",
  "Add submodule": "إضافة وحدة فرعية",
  Pause: "الإيقاف المؤقت",
  "Switch off": "الإطفاء",
  "Stopped at the end of its lifetime": "الإيقاف عند انتهاء المدة",
  "Upgrade modules": "ترقية الوحدات",
  "Install modules": "تثبيت وحدات",
  "Finish an interrupted installation": "تسوية تثبيت انقطع",
  "Checking which modules are installed": "التحقق من الوحدات المثبّتة",
  "Backing up the database and files before the installation": "نسخ قاعدة البيانات والملفات احتياطيًا قبل التثبيت",
  "Remove submodule": "إزالة وحدة فرعية",
  "Switch branch": "تبديل الفرع",
  "Connect a repository": "ربط مستودع",
  "Back up": "النسخ الاحتياطي",
  "Update Odoo": "تحديث Odoo",
  "Update Odoo (automatic)": "تحديث Odoo (تلقائي)",
  "Get it answering again": "إعادة البيئة إلى الإجابة",
  "Get it answering again (automatic)": "إعادة البيئة إلى الإجابة (تلقائي)",
  "Stopping the instance": "إيقاف البيئة",
  "Stop the unfinished copy": "إيقاف النسخة غير المكتملة",
  "Stop the instance of an unfinished import": "إيقاف البيئة التي لم يكتمل الاستيراد إليها",
  "Close the copy's network": "إغلاق شبكة النسخة",
  "Restore the panel's configuration": "استعادة إعدادات اللوحة",
  "Restore a backup": "استعادة نسخة احتياطية",
  "Refresh from production": "التحديث من الإنتاج",
  "Roll back the restore": "التراجع عن الاستعادة",
  "Roll back the code": "إرجاع الشيفرة",
  "Finish an interrupted update": "إكمال تحديث متقطع",
  Rollback: "التراجع",
  Restore: "الاستعادة",
  "Delete instance": "حذف البيئة",
  "Delete instance (project deleted)": "حذف البيئة (حُذف المشروع)",
  "Delete project with its instances": "حذف المشروع مع بيئاته",
  "Deleting the project": "حذف المشروع",
  "Apply resources": "تطبيق الموارد",
  "Writing the new resources": "كتابة الموارد الجديدة",
  "Backing up the database and files before the change": "نسخ قاعدة البيانات والملفات احتياطيًا قبل التغيير",
  "Applying the new resources": "تطبيق الموارد الجديدة",
  "Putting the previous resources back": "إعادة الموارد السابقة",
  "Start (someone opened it)": "التشغيل (فتحها أحدهم)",
  "Daily backup": "النسخ الاحتياطي اليومي",
  "Pause after interrupted work": "إيقاف مؤقت بعد عمل انقطع",
  "Hourly backup": "النسخ الاحتياطي كل بضع ساعات",
  "Restore from backup storage": "الاستعادة من مخزن النسخ الاحتياطية",
  "Back up before paid plugins are removed": "نسخ احتياطي قبل إزالة الإضافات المدفوعة",
  "Remove paid plugins (logged out of the account)": "إزالة الإضافات المدفوعة (فُصل الحساب)",
  "Cancel the Odoo upgrade": "إلغاء ترقية Odoo",
  "Cancel the Odoo upgrade (automatic)": "إلغاء ترقية Odoo (تلقائيًا)",
  "Putting Odoo into maintenance": "وضع Odoo في الصيانة",
  "Putting the instance back": "إعادة البيئة كما كانت",
  // products (products/apply.py)
  "Apply products": "تطبيق المنتجات",
  "Backing up the database and files before changing the products":
    "نسخ قاعدة البيانات والملفات احتياطيًا قبل تغيير المنتجات",
  // steps (instances/operations.py, plugin_manager.py, and the demo's)
  "Asking the marketplace about the plugin": "الاستعلام عن الإضافة من متجر الإضافات",
  "Backing up the database and files": "نسخ قاعدة البيانات والملفات احتياطيًا",
  "Backing up the database and files before the update": "نسخ قاعدة البيانات والملفات احتياطيًا قبل التحديث",
  "Backing up the database first": "نسخ قاعدة البيانات احتياطيًا أولًا",
  "Backing up the instances the plugin can change": "نسخ البيئات التي قد تغيّرها الإضافة احتياطيًا",
  "Backing up the instances the plugins can change": "نسخ البيئات التي قد تغيّرها الإضافات احتياطيًا",
  "Backing up the panel's data": "نسخ بيانات اللوحة احتياطيًا",
  "Checking GitHub for new code": "البحث في GitHub عن شيفرة جديدة",
  "Checking for new code": "البحث عن شيفرة جديدة",
  "Checking that it suits this panel": "التحقق من ملاءمتها لهذه اللوحة",
  "Checking the signature": "التحقق من التوقيع",
  "Checking its signature": "التحقق من توقيعها",
  "Comparing the instance with the panel's configuration": "مقارنة البيئة بإعدادات اللوحة",
  "Creating the public link": "إنشاء الرابط العام",
  "Downloading the code from GitHub": "تنزيل الشيفرة من GitHub",
  "Downloading the code": "تنزيل الشيفرة",
  "Downloading the database server": "تنزيل خادم قاعدة البيانات",
  "Preparing the new Odoo": "تجهيز Odoo الجديد",
  "Putting the previous Odoo back": "إعادة Odoo السابق",
  "Downloading the latest code from GitHub": "تنزيل أحدث شيفرة من GitHub",
  "Downloading the latest code": "تنزيل أحدث شيفرة",
  "Downloading the package": "تنزيل الحزمة",
  Installing: "التثبيت",
  "Moving the submodules to their latest version": "نقل الوحدات الفرعية إلى أحدث إصدار",
  "Installing Python requirements": "تثبيت متطلبات بايثون",
  "Removing Python requirements no longer in the code": "إزالة متطلبات بايثون التي لم تعد في الشيفرة",
  "Neutralising the copied data": "تحييد البيانات المنسوخة",
  "Pausing to free server resources": "الإيقاف المؤقت لتحرير موارد الخادم",
  "Preparing the instance": "تجهيز البيئة",
  "Preparing the copy": "تجهيز النسخة",
  "Closing the network": "إغلاق الشبكة",
  "Building the code of the branch": "بناء شيفرة الفرع",
  "Taking the copy to the code of its branch": "نقل النسخة إلى شيفرة فرعها",
  "Restoring the data": "استعادة البيانات",
  "Switching off what reaches out": "إيقاف ما يتصل بالخارج",
  "Checking that everything is off": "التحقق من أن كل شيء متوقف",
  "Checking the files": "فحص الملفات",
  "Putting the code into the instance": "وضع الشيفرة في البيئة",
  "Putting the panel's configuration back": "إعادة إعدادات اللوحة",
  "Removing Odoo, its database and its files": "إزالة Odoo وقاعدة بياناته وملفاته",
  "Removing the instance folder": "إزالة مجلد البيئة",
  "Removing the paid plugins": "إزالة الإضافات المدفوعة",
  "Removing the plugin": "إزالة الإضافة",
  "Restarting Odoo": "إعادة تشغيل Odoo",
  "Preparing the new version beside the running one": "تجهيز الإصدار الجديد بجانب الإصدار العامل",
  "Checking the new version": "فحص الإصدار الجديد",
  "Switching visitors to the new version": "نقل الزوار إلى الإصدار الجديد",
  "Finishing: the instance's own Odoo takes over": "الإنهاء: يتولى Odoo الخاص بالبيئة الخدمة",
  "Putting the previous version back": "إرجاع الإصدار السابق",
  "Apply the upgrade": "تطبيق الترقية",
  "Rehearsing the upgrade on a copy of the database": "تجربة الترقية على نسخة من قاعدة البيانات",
  "Holding visitors while the upgrade is applied": "إمهال الزوار أثناء تطبيق الترقية",
  "Taking a fast snapshot of the database and its files": "أخذ لقطة سريعة لقاعدة البيانات وملفاتها",
  "Settling an upgrade the panel was stopped in the middle of": "تسوية ترقية توقفت اللوحة في منتصفها",
  "Finishing an update the panel was stopped in the middle of": "إكمال تحديث توقفت اللوحة في منتصفه",
  "Restarting the panel": "إعادة تشغيل اللوحة",
  "Restarting the backend": "إعادة تشغيل الخادم الخلفي",
  "Restarting the panel to load it": "إعادة تشغيل اللوحة لتحميلها",
  "Saving the change to GitHub": "حفظ التغيير في GitHub",
  "Saving the change to the repository": "حفظ التغيير في المستودع",
  "Saving the current state first": "حفظ الحالة الحالية أولًا",
  "Setting the admin password": "تعيين كلمة مرور المسؤول",
  "Starting Odoo": "تشغيل Odoo",
  "Starting the new Odoo": "تشغيل Odoo الجديد",
  "Starting the database": "تشغيل قاعدة البيانات",
  "Stopping Odoo": "إيقاف Odoo",
  "Ending the program it waits for": "إنهاء البرنامج الذي تنتظره",
  "Ending the change its database waits for": "إنهاء التغيير الذي تنتظره قاعدة بياناتها",
  "Waiting for the answer": "انتظار الإجابة",
  "Putting back the modules that were not finished": "إعادة الوحدات التي لم تكتمل إلى ما كانت عليه",
  "Stopping the instance: its lifetime is over": "إيقاف البيئة: انتهت مدتها",
  "Switching off": "الإطفاء",
  "Switching the plugin off": "تعطيل الإضافة",
  "The repository's modules are all installed already": "كل وحدات المستودع مثبّتة بالفعل",
  "The chosen modules are all installed already": "كل الوحدات المختارة مثبّتة بالفعل",
  "Waiting for Odoo to be ready": "انتظار جاهزية Odoo",
  "Rolling back to the state before the restore": "التراجع إلى الحالة السابقة للاستعادة",
  // more job titles (projects/, web/v1/imports.py, premium/loader.py, instances/ACTIONS)
  "Archive (branch deleted on GitHub)": "الأرشفة (حُذف الفرع على GitHub)",
  "Delete (branch deleted on GitHub)": "الحذف (حُذف الفرع على GitHub)",
  "Archive (branch deleted)": "الأرشفة (حُذف الفرع)",
  "Delete (branch deleted)": "الحذف (حُذف الفرع)",
  "Delete (pull request closed)": "الحذف (أُغلق طلب الدمج)",
  "Import a database": "استيراد قاعدة بيانات",
  "Install premium features": "تثبيت الميزات المتقدمة",
  "Move to another engine": "النقل إلى محرك آخر",
  "Rebuild from production": "إعادة البناء من الإنتاج",
  "Update the public address": "تحديث العنوان العام",
  "Backing up production before the switch": "نسخ الإنتاج احتياطيًا قبل التحويل",
  "Putting production in maintenance": "وضع الإنتاج في الصيانة",
  "Backing up the data before the update": "نسخ البيانات احتياطيًا قبل التحديث",
  "Building the code": "بناء الشيفرة",
  "Building the newest code": "بناء أحدث شيفرة",
  "Migrating the data to the instance's code": "ترحيل البيانات إلى شيفرة البيئة",
  "Migrating the data to the new code": "ترحيل البيانات إلى الشيفرة الجديدة",
  "Starting Odoo on the new code": "تشغيل Odoo على الشيفرة الجديدة",
  "Telling Odoo its new address": "إبلاغ Odoo بعنوانه الجديد",
  "Scheduled refresh from production": "تحديث مجدول من الإنتاج",
  "Automatic new build": "بناء جديد تلقائي",
  "Update in the deploy window": "تحديث في نافذة النشر",
  "Scheduled update": "تحديث مجدول",
  "Update forced outside the deploy window": "تحديث مفروض خارج نافذة النشر",
  "Apply now": "تطبيق الآن",
  "Update now with a restart": "التحديث الآن بإعادة تشغيل",
  "Change the admin password": "تغيير كلمة مرور المدير",
  "Maintenance: Update Odoo": "صيانة: تحديث Odoo",
  "Maintenance: Restart": "صيانة: إعادة التشغيل",
  "Maintenance: Maintenance work": "صيانة: أعمال صيانة",
  // more steps (instances/imports.py, projects/, premium/loader.py, maintenance.py)
  "Asking Sudoo.sh which premium features the plan includes": "سؤال Sudoo.sh عن الميزات المتقدمة التي تشملها الخطة",
  "Backing up first": "نسخ احتياطي أولًا",
  "Checking that Odoo answers": "التحقق من استجابة Odoo",
  "Checking the file": "فحص الملف",
  "Checking the repository's modules": "فحص وحدات المستودع",
  // recovery checks, repository preflight and mail checks
  "Deliver a test e-mail": "تسليم رسالة تجريبية",
  "Checking the repository before the build": "فحص المستودع قبل البناء",
  "Checking the restored copy": "فحص النسخة المستعادة",
  "Fetching the latest off-site copy": "جلب أحدث نسخة من خارج الخادم",
  "Installing and updating": "التثبيت والتحديث",
  "Copying the data of production": "نسخ بيانات الإنتاج",
  "Leaving out the backup": "تخطي النسخ الاحتياطي",
  "Neutralising the imported data": "تحييد البيانات المستوردة",
  "No modules to install": "لا توجد وحدات للتثبيت",
  "Restoring the backup": "استعادة النسخة الاحتياطية",
  "Running the tests": "تشغيل الاختبارات",
  "Running the tests on a copy of the database": "تشغيل الاختبارات على نسخة من قاعدة البيانات",
  "Switching off what the plan no longer includes": "إطفاء ما لم تعد الخطة تشمله",
  "Switching the instance off": "إطفاء البيئة",
  // off-site copies (offsite/)
  "Restore an off-site copy": "استعادة نسخة من خارج الخادم",
  "Off-site retention rules": "قواعد الاحتفاظ بالنسخ خارج الخادم",
  "Reading the backup files": "قراءة ملفات النسخة الاحتياطية",
  "Signing and writing the manifest": "توقيع البيان وكتابته",
  "Applying the off-site retention rules": "تطبيق قواعد الاحتفاظ بالنسخ خارج الخادم",
  "Checking the signature of the manifest": "التحقق من توقيع البيان",
  // upgrade rehearsals (upgrades/rehearsal.py)
  "Testing the modules on the upgraded copy": "اختبار الوحدات على النسخة المرقّاة",
  "Reading the rehearsal's results": "قراءة نتائج التجربة",
};

/** Arabic for titles with values: the English pattern and the Arabic sentence made from its groups. */
const AR_PATTERNS: Pattern[] = [
  [/^Restore test of (\S+)$/, (name) => `اختبار استعادة ${ltr(name!)}`],
  [/^Deleting the temporary instance (\S+)$/, (name) => `حذف البيئة المؤقتة ${ltr(name!)}`],
  [
    /^Restoring (\S+) into the temporary instance (\S+)$/,
    (file, name) => `استعادة ${ltr(file!)} في البيئة المؤقتة ${ltr(name!)}`,
  ],
  [
    /^Delivering a test e-mail to (\S+) in (\S+)$/,
    (alias, name) => `تسليم رسالة تجريبية إلى ${ltr(alias!)} في ${ltr(name!)}`,
  ],
  [/^Deleting (\S+)$/, (name) => `حذف ${ltr(name!)}`],
  // products and starter data (products/apply.py, starter_data/load.py)
  [/^Adding (.+) as the submodule (\S+)$/, (name, path) => `إضافة ${ltr(name!)} كوحدة فرعية ${ltr(path!)}`],
  [
    /^Removing the submodule (\S+) of (.+)$/,
    (path, name) => `إزالة الوحدة الفرعية ${ltr(path!)} الخاصة بـ ${ltr(name!)}`,
  ],
  [/^Installing the products' modules \((\d+)\)$/, (n) => `تثبيت وحدات المنتجات (${n})`],
  [/^Uninstalling the modules of the products removed \((\d+)\)$/, (n) => `إلغاء تثبيت وحدات المنتجات المُزالة (${n})`],
  [/^Loading the starter data (.+)$/, (name) => `تحميل البيانات الأولية ${ltr(name!)}`],
  [/^Fetching (\S+) from (.+)$/, (file, from) => `جلب ${ltr(file!)} من ${ltr(from!)}`],
  [/^Downloading the code of (.+) \((.+)\)$/, (repo, branch) => `تنزيل شيفرة ${ltr(repo!)} (${ltr(branch!)})`],
  [/^Downloading (.+) \(([^()]+)\)$/, (name, branch) => `تنزيل ${ltr(name!)} (${ltr(branch!)})`],
  [/^Upgrade to Odoo (\S+)$/, (version) => `الترقية إلى Odoo ${ltr(version!)}`],
  [/^Run the Odoo (\S+) upgrade test again$/, (version) => `إعادة اختبار الترقية إلى Odoo ${ltr(version!)}`],
  [/^Automatic upgrade test: (.+)$/, (reason) => `اختبار ترقية تلقائي: ${reason}`],
  [/^Backing up (\S+)$/, (name) => `نسخ ${ltr(name!)} احتياطيًا`],
  [/^Opening the login page of (.+)$/, (db) => `فتح صفحة الدخول لـ ${ltr(db!)}`],
  [/^Copying (\S+) while Odoo keeps serving$/, (db) => `نسخ ${ltr(db!)} بينما يواصل Odoo الخدمة`],
  [/^Upgrading (\S+) on the copy of (\S+)$/, (modules, db) => `ترقية ${ltr(modules!)} على نسخة ${ltr(db!)}`],
  [
    /^Waiting for (\S+) request\(s\) still running on the previous version$/,
    (n) => `انتظار ${ltr(n!)} من الطلبات الجارية على الإصدار السابق`,
  ],
  [
    /^Upgrading the copy to Odoo (\S+) \(Odoo's upgrade service\)$/,
    (v) => `ترقية النسخة إلى Odoo ${ltr(v!)} (خدمة الترقية من Odoo)`,
  ],
  [/^Upgrading the copy to Odoo (\S+) \(OpenUpgrade\)$/, (v) => `ترقية النسخة إلى Odoo ${ltr(v!)} (OpenUpgrade)`],
  [
    /^Upgrading the database to Odoo (\S+) with Odoo's upgrade service$/,
    (v) => `ترقية قاعدة البيانات إلى Odoo ${ltr(v!)} بخدمة الترقية من Odoo`,
  ],
  [
    /^Upgrading the database to Odoo (\S+) with OpenUpgrade$/,
    (v) => `ترقية قاعدة البيانات إلى Odoo ${ltr(v!)} باستخدام OpenUpgrade`,
  ],
  [/^Switching to Odoo (\S+) and branch (\S+)$/, (v, b) => `التحويل إلى Odoo ${ltr(v!)} والفرع ${ltr(b!)}`],
  [/^Switching to Odoo (\S+)$/, (v) => `التحويل إلى Odoo ${ltr(v!)}`],
  [/^Automatic update: new code on GitHub$/, () => "تحديث تلقائي: شيفرة جديدة على GitHub"],
  [/^Automatic update: new code$/, () => "تحديث تلقائي: شيفرة جديدة"],
  [/^Automatic update: new code of its apps$/, () => "تحديث تلقائي: شيفرة جديدة لتطبيقاتها"],
  [/^Switch off (.+) \(licence ended\)$/, (name) => `إطفاء ${ltr(name!)} (انتهى الترخيص)`],
  [/^Maintenance: Update the panel to version (\S+)$/, (version) => `صيانة: تحديث اللوحة إلى الإصدار ${ltr(version!)}`],
  [/^Automatic new build: (.+)$/, (reason) => `بناء جديد تلقائي: ${reason}`],
  [/^Automatic update: pull request #(\d+) updated$/, (number) => `تحديث تلقائي: تحديث طلب الدمج ${ltr(`#${number}`)}`],
  [/^Copying the data of (.+) \(production\)$/, (name) => `نسخ بيانات ${ltr(name!)} (الإنتاج)`],
  [/^Creating a new database (.+)$/, (db) => `إنشاء قاعدة بيانات جديدة ${ltr(db!)}`],
  [/^Creating the instance on (.+)$/, (engine) => `إنشاء البيئة على ${ltr(engine!)}`],
  [/^Removing the instance from (.+)$/, (engine) => `إزالة البيئة من ${ltr(engine!)}`],
  [/^Putting the instance back on (.+)$/, (engine) => `إعادة البيئة إلى ${ltr(engine!)}`],
  [/^Downloading the latest code of (.+)$/, (branch) => `تنزيل أحدث شيفرة للفرع ${ltr(branch!)}`],
  [/^Importing (.+)$/, (file) => `استيراد ${ltr(file!)}`],
  [/^Installing modules \((.+)\)$/, (n) => `تثبيت الوحدات (${n})`],
  [/^Installing the repository's modules \((\d+)\)$/, (n) => `تثبيت وحدات المستودع (${n})`],
  [/^Installing the chosen modules \((\d+)\)$/, (n) => `تثبيت الوحدات المختارة (${n})`],
  [/^Installing (.+)$/, (modules) => `تثبيت ${ltr(modules!)}`],
  [/^Uninstalling (.+)$/, (modules) => `إزالة ${ltr(modules!)}`],
  [/^Updating (.+)$/, (modules) => `تحديث ${ltr(modules!)}`],
  [/^Adding the code of (.+)$/, (name) => `إضافة شيفرة ${ltr(name!)}`],
  [/^Loading the copy into database (.+)$/, (db) => `تحميل النسخة في قاعدة البيانات ${ltr(db!)}`],
  [/^Upgrading the repository's modules \((\d+)\)$/, (n) => `ترقية وحدات المستودع (${n})`],
  [
    /^Using Odoo (\S+) \(each node of the cluster downloads it the first time it runs it\)$/,
    (version) => `استخدام Odoo ${ltr(version!)} (تنزّله كل عقدة في العنقود عند أول تشغيل له)`,
  ],
  [/^Automatic update: push to (\S+) (\S+)$/, (repo, branch) => `تحديث تلقائي: دفع إلى ${ltr(repo!)} ${ltr(branch!)}`],
  [/^Automatic update: (.+)$/, (reason) => `تحديث تلقائي: ${reason}`],
  [/^Paused \(no visits for (\S+) hours\)$/, (hours) => `إيقاف مؤقت (لا زيارات منذ ${arCount(hours!, HOURS)})`],
  [
    /^Deleted automatically \((\S+) days after creation\)$/,
    (days) => `حذف تلقائي (بعد ${arCount(days!, DAYS)} من إنشائها)`,
  ],
  [/^Back up before (.+) stops$/, (name) => `نسخ احتياطي قبل توقف ${ltr(name!)}`],
  [/^Install (.+)$/, (name) => `تثبيت ${ltr(name!)}`],
  [/^End of subscription: (.+)$/, (name) => `نهاية الاشتراك: ${ltr(name!)}`],
  [/^Reactivate (.+)$/, (name) => `إعادة تفعيل ${ltr(name!)}`],
  [/^Update (.+)$/, (name) => `تحديث ${ltr(name!)}`],
  [/^Uninstall (.+)$/, (name) => `إلغاء تثبيت ${ltr(name!)}`],
  [/^Adding submodule (.+)$/, (path) => `إضافة الوحدة الفرعية ${ltr(path!)}`],
  [/^Removing submodule (.+)$/, (path) => `إزالة الوحدة الفرعية ${ltr(path!)}`],
  [
    /^Creating the Odoo (\S+) database \(about 1-2 minutes\)$/,
    (edition) => `إنشاء قاعدة بيانات Odoo ${edition} (دقيقة إلى دقيقتين تقريبًا)`,
  ],
  [
    /^Downloading Odoo (\S+), first time on this server$/,
    (version) => `تنزيل Odoo ${ltr(version!)}، أول مرة على هذا الخادم`,
  ],
  [/^Using Odoo (\S+) already on this server$/, (version) => `استخدام Odoo ${ltr(version!)} الموجود على هذا الخادم`],
  // a running step's progress (Job.progress: integrity.pull_progress, Odoo's module loading)
  [
    /^Downloading (.+): (\d+) of (\d+) parts$/,
    (image, done, total) => `تنزيل ${ltr(image!)}: ${done} من ${total} أجزاء`,
  ],
  [
    /^Unpacking (.+): (\d+) of (\d+) parts$/,
    (image, done, total) => `فك ضغط ${ltr(image!)}: ${done} من ${total} أجزاء`,
  ],
  [/^Setting up the module (\S+)$/, (module) => `تجهيز الوحدة ${ltr(module!)}`],
  [
    /^Setting up the module (\S+): ([^ ,]+) of ([^ ,]+)$/,
    (module, n, total) => `تجهيز الوحدة ${ltr(module!)}: ${n} من ${total}`,
  ],
  [
    /^Setting up the module (\S+): (\S+) of (\S+), nothing new for (\S+) minutes$/,
    (module, n, total, quiet) => `تجهيز الوحدة ${ltr(module!)}: ${n} من ${total}، لا جديد منذ ${quiet} دقيقة`,
  ],
  [
    /^The branch is not on GitHub yet: trying again in (.+) seconds \((.+) of (.+)\)$/,
    (seconds, n, total) =>
      `الفرع غير ظاهر في GitHub بعد: محاولة جديدة بعد ${ltr(seconds!)} ثانية (${ltr(n!)} من ${ltr(total!)})`,
  ],
  [
    /^Downloading the code of (.+) \((.+)\) from GitHub$/,
    (repo, branch) => `تنزيل شيفرة ${ltr(repo!)} (${ltr(branch!)}) من GitHub`,
  ],
  [
    /^The branch is not in the repository yet: trying again in (.+) seconds \((.+) of (.+)\)$/,
    (seconds, n, total) =>
      `الفرع غير ظاهر في المستودع بعد: محاولة جديدة بعد ${ltr(seconds!)} ثانية (${ltr(n!)} من ${ltr(total!)})`,
  ],
  [
    /^Loading the backup of (.+) of (.+) into database (.+)$/,
    (instance, taken, db) => `تحميل نسخة ${ltr(instance!)} الاحتياطية من ${taken} في قاعدة البيانات ${ltr(db!)}`,
  ],
  [
    /^Loading the backup of (.+) into database (.+)$/,
    (instance, db) => `تحميل نسخة ${ltr(instance!)} الاحتياطية في قاعدة البيانات ${ltr(db!)}`,
  ],
  [/^Preparing the Odoo (\S+) Enterprise add-ons$/, (version) => `تجهيز إضافات Odoo ${ltr(version!)} Enterprise`],
  [/^Putting the instance back to (.+)$/, (previous) => `إعادة البيئة إلى ${ltr(previous!)}`],
  [
    /^Restoring the backup of (.+) from (.+)$/,
    (taken, origin) => `استعادة النسخة الاحتياطية من ${taken} من ${ltr(origin!)}`,
  ],
  [/^Restoring the backup of (.+)$/, (taken) => `استعادة النسخة الاحتياطية من ${taken}`],
  [/^Rolling back to (.+), before the restore$/, (taken) => `التراجع إلى ${taken}، قبل الاستعادة`],
  [/^Switching the code to branch (.+)$/, (branch) => `تبديل الشيفرة إلى الفرع ${ltr(branch!)}`],
  [/^Switching the code to (.+)$/, (branch) => `تبديل الشيفرة إلى ${ltr(branch!)}`],
  [/^Use (.+) for production$/, (branch) => `استخدام ${ltr(branch!)} للإنتاج`],
  [/^Putting production back on (.+)$/, (branch) => `إعادة الإنتاج إلى ${ltr(branch!)}`],
  [/^Upgrading modules: changed modules$/, () => "ترقية الوحدات: الوحدات التي تغيّرت"],
  [/^Upgrading modules: (.+)$/, (modules) => `ترقية الوحدات: ${ltr(modules!)}`],
  [/^Downloading (\S+) (\S+)$/, (plugin, version) => `تنزيل ${ltr(plugin!)} ${ltr(version!)}`],
  [/^Off-site copy of (.+) \(again\)$/, (name) => `نسخ ${ltr(name!)} خارج الخادم (مجددًا)`],
  [/^Off-site copy of (.+)$/, (name) => `نسخ ${ltr(name!)} خارج الخادم`],
  [/^Check of the off-site copy (.+)$/, (id) => `فحص النسخة خارج الخادم ${ltr(id!)}`],
  [/^Copying (.+) to (.+)$/, (file, where) => `نسخ ${ltr(file!)} إلى ${ltr(where!)}`],
  [/^Downloading and checking (.+)$/, (file) => `تنزيل ${ltr(file!)} وفحصه`],
  [/^Restoring (\S+)$/, (file) => `استعادة ${ltr(file!)}`],
  [/^Restarting (.+)$/, (name) => `إعادة تشغيل ${ltr(name!)}`],
  [/^Removing (.+), its database and its files$/, (name) => `إزالة ${ltr(name!)} وقاعدة بياناته وملفاته`],
  [/^Starting (.+)$/, (name) => `تشغيل ${ltr(name!)}`],
  [/^Stopping (.+)$/, (name) => `إيقاف ${ltr(name!)}`],
  [/^Telling (.+) its new address$/, (name) => `إبلاغ ${ltr(name!)} بعنوانه الجديد`],
  [/^Waiting for (.+) to be ready$/, (name) => `انتظار جاهزية ${ltr(name!)}`],
  [/^Recreating (.+) from the panel's configuration$/, (services) => `إعادة إنشاء ${ltr(services!)} من إعدادات اللوحة`],
];

/** Older titles that named the tools behind the work (GitHub), reworded in plain words: the server writes the new
 *  ones (src/sudoo/core/plain_titles.py has the same table); jobs kept from before still show the old ones. */
const RENAMED: Record<string, string> = {
  "Checking GitHub for new code": "Checking for new code",
  "Downloading the code from GitHub": "Downloading the code",
  "Downloading the latest code from GitHub": "Downloading the latest code",
  "Saving the change to GitHub": "Saving the change to the repository",
  "Archive (branch deleted on GitHub)": "Archive (branch deleted)",
  "Delete (branch deleted on GitHub)": "Delete (branch deleted)",
  "Automatic update: new code on GitHub": "Automatic update: new code",
};
const RENAMED_PATTERNS: [RegExp, string][] = [
  [/^Downloading the code of (.+) \((.+)\) from GitHub$/, "Downloading the code of $1 ($2)"],
  [
    /^The branch is not on GitHub yet: trying again in (.+) seconds \((.+) of (.+)\)$/,
    "The branch is not in the repository yet: trying again in $1 seconds ($2 of $3)",
  ],
];

/** A title in plain words: an older one that named a tool is reworded, any other is kept. */
export function plainTitle(text: string): string {
  if (!text) return text;
  const renamed = RENAMED[text];
  if (renamed) return renamed;
  for (const [pattern, replacement] of RENAMED_PATTERNS)
    if (pattern.test(text)) return text.replace(pattern, replacement);
  return text;
}

function translate(original: string): string {
  const text = plainTitle(original);
  // the language shown is the page's (i18n/locale.ts sets <html lang> first); read when called, so this module
  // has no browser state of its own and the dictionary check (scripts/check-i18n.mjs) can load it
  if (document.documentElement.lang !== "ar" || !text) return text;
  const exact = AR_EXACT[text];
  if (exact) return exact;
  for (const [pattern, make] of AR_PATTERNS) {
    const found = pattern.exec(text);
    if (found) return make(...found.slice(1));
  }
  return text;
}

/** A job's title (its action), in the panel's language when known. */
export const jobTitle = (action: string) => translate(action);
/** A job step's title, in the panel's language when known. */
export const stepTitle = (title: string) => translate(title);
/** A running step's progress ("Downloading Odoo 19.0: 2 of 5 parts"), in the panel's language when known. */
export const progressText = (text: string) => translate(text);

export default { en: {}, ar: {} };
