"""Arabic for the titles of jobs and their steps, for the pages the gateway writes (status_pages.py). The panel's own
screens use web/src/i18n/jobs.ts: the same words and patterns. tests/job_titles_ar.json holds the Arabic of a sample
of every title; this module and jobs.ts are both tested against it, so they cannot drift apart."""

from __future__ import annotations

import re
from collections.abc import Callable


def ltr(text: object) -> str:
    """A name inside an Arabic sentence, kept left to right (Unicode isolates)."""
    return f"\u2066{text}\u2069"


def _plural(n: int, forms: dict[str, str]) -> str:
    """Arabic plural forms (CLDR): zero, one, two, few for 3-10, many for 11-99, other."""
    if n == 0:
        key = "zero"
    elif n == 1:
        key = "one"
    elif n == 2:
        key = "two"
    elif 3 <= n % 100 <= 10:
        key = "few"
    elif 11 <= n % 100 <= 99:
        key = "many"
    else:
        key = "other"
    return forms.get(key, forms["other"]).replace("#", str(n))


HOURS = {"zero": "# ساعة", "one": "ساعة واحدة", "two": "ساعتين", "few": "# ساعات", "many": "# ساعة", "other": "# ساعة"}
DAYS = {"zero": "# يوم", "one": "يوم واحد", "two": "يومين", "few": "# أيام", "many": "# يومًا", "other": "# يوم"}


def ar_count(value: str, forms: dict[str, str]) -> str:
    if value.isdigit():
        return _plural(int(value), forms)
    return f"{value} {forms['other'].replace('# ', '')}"


AR_EXACT: dict[str, str] = {
    "Create instance": "إنشاء البيئة",
    "Get latest code": "جلب أحدث شيفرة",
    "Change the release": "تغيير الإصدار",
    "Update submodules": "تحديث الوحدات الفرعية",
    "Restart": "إعادة التشغيل",
    "Start": "التشغيل",
    "Add submodule": "إضافة وحدة فرعية",
    "Pause": "الإيقاف المؤقت",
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
    "Rollback": "التراجع",
    "Restore": "الاستعادة",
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
    # products (products/apply.py)
    "Apply products": "تطبيق المنتجات",
    "Backing up the database and files before changing the products": (
        "نسخ قاعدة البيانات والملفات احتياطيًا قبل تغيير المنتجات"
    ),
    "Asking the marketplace about the plugin": "الاستعلام عن الإضافة من متجر الإضافات",
    "Backing up the database and files": "نسخ قاعدة البيانات والملفات احتياطيًا",
    "Backing up the database and files before the update": "نسخ قاعدة البيانات والملفات احتياطيًا قبل التحديث",
    "Backing up the database first": "نسخ قاعدة البيانات احتياطيًا أولًا",
    "Backing up the instances the plugin can change": "نسخ البيئات التي قد تغيّرها الإضافة احتياطيًا",
    "Backing up the instances the plugins can change": "نسخ البيئات التي قد تغيّرها الإضافات احتياطيًا",
    "Backing up the panel's data": "نسخ بيانات اللوحة احتياطيًا",
    "Checking GitHub for new code": "البحث في GitHub عن شيفرة جديدة",  # older titles: jobs kept from before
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
    "Installing": "التثبيت",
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
    "Asking Sudoo.sh which premium features the plan includes": "سؤال Sudoo.sh عن الميزات المتقدمة التي تشملها الخطة",
    "Backing up first": "نسخ احتياطي أولًا",
    "Checking that Odoo answers": "التحقق من استجابة Odoo",
    "Checking the file": "فحص الملف",
    "Checking the repository's modules": "فحص وحدات المستودع",
    # recovery checks, repository preflight and mail checks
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
    "Restore an off-site copy": "استعادة نسخة من خارج الخادم",
    "Off-site retention rules": "قواعد الاحتفاظ بالنسخ خارج الخادم",
    "Reading the backup files": "قراءة ملفات النسخة الاحتياطية",
    "Signing and writing the manifest": "توقيع البيان وكتابته",
    "Applying the off-site retention rules": "تطبيق قواعد الاحتفاظ بالنسخ خارج الخادم",
    "Checking the signature of the manifest": "التحقق من توقيع البيان",
    # upgrade rehearsals (upgrades/rehearsal.py)
    "Testing the modules on the upgraded copy": "اختبار الوحدات على النسخة المرقّاة",
    "Reading the rehearsal's results": "قراءة نتائج التجربة",
}

AR_PATTERNS: list[tuple[re.Pattern[str], Callable[..., str]]] = [
    (re.compile(r"^Restore test of (\S+)$"), lambda name: f"اختبار استعادة {ltr(name)}"),
    (re.compile(r"^Deleting the temporary instance (\S+)$"), lambda name: f"حذف البيئة المؤقتة {ltr(name)}"),
    (
        re.compile(r"^Restoring (\S+) into the temporary instance (\S+)$"),
        lambda file, name: f"استعادة {ltr(file)} في البيئة المؤقتة {ltr(name)}",
    ),
    (
        re.compile(r"^Delivering a test e-mail to (\S+) in (\S+)$"),
        lambda alias, name: f"تسليم رسالة تجريبية إلى {ltr(alias)} في {ltr(name)}",
    ),
    (re.compile(r"^Deleting (\S+)$"), lambda name: f"حذف {ltr(name)}"),
    # products and starter data (products/apply.py, starter_data/load.py)
    (
        re.compile(r"^Adding (.+) as the submodule (\S+)$"),
        lambda name, path: f"إضافة {ltr(name)} كوحدة فرعية {ltr(path)}",
    ),
    (
        re.compile(r"^Removing the submodule (\S+) of (.+)$"),
        lambda path, name: f"إزالة الوحدة الفرعية {ltr(path)} الخاصة بـ {ltr(name)}",
    ),
    (re.compile(r"^Installing the products' modules \((\d+)\)$"), lambda n: f"تثبيت وحدات المنتجات ({n})"),
    (
        re.compile(r"^Uninstalling the modules of the products removed \((\d+)\)$"),
        lambda n: f"إلغاء تثبيت وحدات المنتجات المُزالة ({n})",
    ),
    (re.compile(r"^Loading the starter data (.+)$"), lambda name: f"تحميل البيانات الأولية {ltr(name)}"),
    (re.compile(r"^Fetching (\S+) from (.+)$"), lambda file, source: f"جلب {ltr(file)} من {ltr(source)}"),
    (
        re.compile(r"^Downloading the code of (.+) \((.+)\)$"),
        lambda repo, branch: f"تنزيل شيفرة {ltr(repo)} ({ltr(branch)})",
    ),
    (re.compile(r"^Downloading (.+) \(([^()]+)\)$"), lambda name, branch: f"تنزيل {ltr(name)} ({ltr(branch)})"),
    (re.compile(r"^Upgrade to Odoo (\S+)$"), lambda version: f"الترقية إلى Odoo {ltr(version)}"),
    (
        re.compile(r"^Run the Odoo (\S+) upgrade test again$"),
        lambda version: f"إعادة اختبار الترقية إلى Odoo {ltr(version)}",
    ),
    (re.compile(r"^Automatic upgrade test: (.+)$"), lambda reason: f"اختبار ترقية تلقائي: {reason}"),
    (re.compile(r"^Backing up (\S+)$"), lambda name: f"نسخ {ltr(name)} احتياطيًا"),
    (re.compile(r"^Opening the login page of (.+)$"), lambda db: f"فتح صفحة الدخول لـ {ltr(db)}"),
    (re.compile(r"^Copying (\S+) while Odoo keeps serving$"), lambda db: f"نسخ {ltr(db)} بينما يواصل Odoo الخدمة"),
    (
        re.compile(r"^Upgrading (\S+) on the copy of (\S+)$"),
        lambda modules, db: f"ترقية {ltr(modules)} على نسخة {ltr(db)}",
    ),
    (
        re.compile(r"^Waiting for (\S+) request\(s\) still running on the previous version$"),
        lambda n: f"انتظار {ltr(n)} من الطلبات الجارية على الإصدار السابق",
    ),
    (
        re.compile(r"^Upgrading the copy to Odoo (\S+) \(Odoo's upgrade service\)$"),
        lambda v: f"ترقية النسخة إلى Odoo {ltr(v)} (خدمة الترقية من Odoo)",
    ),
    (
        re.compile(r"^Upgrading the copy to Odoo (\S+) \(OpenUpgrade\)$"),
        lambda v: f"ترقية النسخة إلى Odoo {ltr(v)} (OpenUpgrade)",
    ),
    (
        re.compile(r"^Upgrading the database to Odoo (\S+) with Odoo's upgrade service$"),
        lambda v: f"ترقية قاعدة البيانات إلى Odoo {ltr(v)} بخدمة الترقية من Odoo",
    ),
    (
        re.compile(r"^Upgrading the database to Odoo (\S+) with OpenUpgrade$"),
        lambda v: f"ترقية قاعدة البيانات إلى Odoo {ltr(v)} باستخدام OpenUpgrade",
    ),
    (
        re.compile(r"^Switching to Odoo (\S+) and branch (\S+)$"),
        lambda v, b: f"التحويل إلى Odoo {ltr(v)} والفرع {ltr(b)}",
    ),
    (re.compile(r"^Switching to Odoo (\S+)$"), lambda v: f"التحويل إلى Odoo {ltr(v)}"),
    (re.compile(r"^Automatic update: new code on GitHub$"), lambda: "تحديث تلقائي: شيفرة جديدة على GitHub"),
    (re.compile(r"^Automatic update: new code$"), lambda: "تحديث تلقائي: شيفرة جديدة"),
    (re.compile(r"^Automatic update: new code of its apps$"), lambda: "تحديث تلقائي: شيفرة جديدة لتطبيقاتها"),
    (re.compile(r"^Switch off (.+) \(licence ended\)$"), lambda name: f"إطفاء {ltr(name)} (انتهى الترخيص)"),
    (
        re.compile(r"^Maintenance: Update the panel to version (\S+)$"),
        lambda version: f"صيانة: تحديث اللوحة إلى الإصدار {ltr(version)}",
    ),
    (re.compile(r"^Automatic new build: (.+)$"), lambda reason: f"بناء جديد تلقائي: {reason}"),
    (
        re.compile(r"^Automatic update: pull request #(\d+) updated$"),
        lambda number: f"تحديث تلقائي: تحديث طلب الدمج {ltr("#" + number)}",
    ),
    (re.compile(r"^Copying the data of (.+) \(production\)$"), lambda name: f"نسخ بيانات {ltr(name)} (الإنتاج)"),
    (re.compile(r"^Creating a new database (.+)$"), lambda db: f"إنشاء قاعدة بيانات جديدة {ltr(db)}"),
    (re.compile(r"^Creating the instance on (.+)$"), lambda engine: f"إنشاء البيئة على {ltr(engine)}"),
    (re.compile(r"^Removing the instance from (.+)$"), lambda engine: f"إزالة البيئة من {ltr(engine)}"),
    (re.compile(r"^Putting the instance back on (.+)$"), lambda engine: f"إعادة البيئة إلى {ltr(engine)}"),
    (re.compile(r"^Downloading the latest code of (.+)$"), lambda branch: f"تنزيل أحدث شيفرة للفرع {ltr(branch)}"),
    (re.compile(r"^Importing (.+)$"), lambda file: f"استيراد {ltr(file)}"),
    (re.compile(r"^Installing modules \((.+)\)$"), lambda n: f"تثبيت الوحدات ({n})"),
    (re.compile(r"^Installing the repository's modules \((\d+)\)$"), lambda n: f"تثبيت وحدات المستودع ({n})"),
    (re.compile(r"^Installing the chosen modules \((\d+)\)$"), lambda n: f"تثبيت الوحدات المختارة ({n})"),
    (re.compile(r"^Installing (.+)$"), lambda modules: f"تثبيت {ltr(modules)}"),
    (re.compile(r"^Uninstalling (.+)$"), lambda modules: f"إزالة {ltr(modules)}"),
    (re.compile(r"^Updating (.+)$"), lambda modules: f"تحديث {ltr(modules)}"),
    (re.compile(r"^Adding the code of (.+)$"), lambda name: f"إضافة شيفرة {ltr(name)}"),
    (re.compile(r"^Loading the copy into database (.+)$"), lambda db: f"تحميل النسخة في قاعدة البيانات {ltr(db)}"),
    (re.compile(r"^Upgrading the repository's modules \((\d+)\)$"), lambda n: f"ترقية وحدات المستودع ({n})"),
    (
        re.compile(r"^Using Odoo (\S+) \(each node of the cluster downloads it the first time it runs it\)$"),
        lambda version: f"استخدام Odoo {ltr(version)} (تنزّله كل عقدة في العنقود عند أول تشغيل له)",
    ),
    (
        re.compile(r"^Automatic update: push to (\S+) (\S+)$"),
        lambda repo, branch: f"تحديث تلقائي: دفع إلى {ltr(repo)} {ltr(branch)}",
    ),
    (re.compile(r"^Automatic update: (.+)$"), lambda reason: f"تحديث تلقائي: {reason}"),
    (
        re.compile(r"^Paused \(no visits for (\S+) hours\)$"),
        lambda hours: f"إيقاف مؤقت (لا زيارات منذ {ar_count(hours, HOURS)})",
    ),
    (
        re.compile(r"^Deleted automatically \((\S+) days after creation\)$"),
        lambda days: f"حذف تلقائي (بعد {ar_count(days, DAYS)} من إنشائها)",
    ),
    (re.compile(r"^Back up before (.+) stops$"), lambda name: f"نسخ احتياطي قبل توقف {ltr(name)}"),
    (re.compile(r"^Install (.+)$"), lambda name: f"تثبيت {ltr(name)}"),
    (re.compile(r"^End of subscription: (.+)$"), lambda name: f"نهاية الاشتراك: {ltr(name)}"),
    (re.compile(r"^Reactivate (.+)$"), lambda name: f"إعادة تفعيل {ltr(name)}"),
    (re.compile(r"^Update (.+)$"), lambda name: f"تحديث {ltr(name)}"),
    (re.compile(r"^Uninstall (.+)$"), lambda name: f"إلغاء تثبيت {ltr(name)}"),
    (re.compile(r"^Adding submodule (.+)$"), lambda path: f"إضافة الوحدة الفرعية {ltr(path)}"),
    (re.compile(r"^Removing submodule (.+)$"), lambda path: f"إزالة الوحدة الفرعية {ltr(path)}"),
    (
        re.compile(r"^Creating the Odoo (\S+) database \(about 1-2 minutes\)$"),
        lambda edition: f"إنشاء قاعدة بيانات Odoo {edition} (دقيقة إلى دقيقتين تقريبًا)",
    ),
    (
        re.compile(r"^Downloading Odoo (\S+), first time on this server$"),
        lambda version: f"تنزيل Odoo {ltr(version)}، أول مرة على هذا الخادم",
    ),
    (
        re.compile(r"^Using Odoo (\S+) already on this server$"),
        lambda version: f"استخدام Odoo {ltr(version)} الموجود على هذا الخادم",
    ),
    (
        re.compile(r"^Downloading (.+): (\d+) of (\d+) parts$"),
        lambda image, done, total: f"تنزيل {ltr(image)}: {done} من {total} أجزاء",
    ),
    (
        re.compile(r"^Unpacking (.+): (\d+) of (\d+) parts$"),
        lambda image, done, total: f"فك ضغط {ltr(image)}: {done} من {total} أجزاء",
    ),
    (re.compile(r"^Setting up the module (\S+)$"), lambda module: f"تجهيز الوحدة {ltr(module)}"),
    (
        re.compile(r"^Setting up the module (\S+): ([^ ,]+) of ([^ ,]+)$"),
        lambda module, n, total: f"تجهيز الوحدة {ltr(module)}: {n} من {total}",
    ),
    (
        re.compile(r"^Setting up the module (\S+): (\S+) of (\S+), nothing new for (\S+) minutes$"),
        lambda module, n, total, quiet: f"تجهيز الوحدة {ltr(module)}: {n} من {total}، لا جديد منذ {quiet} دقيقة",
    ),
    (
        re.compile(r"^The branch is not on GitHub yet: trying again in (.+) seconds \((.+) of (.+)\)$"),
        lambda seconds, n, total: f"الفرع غير ظاهر في GitHub بعد: محاولة جديدة بعد {ltr(seconds)} ثانية ({ltr(n)} من {ltr(total)})",
    ),
    (
        re.compile(r"^The branch is not in the repository yet: trying again in (.+) seconds \((.+) of (.+)\)$"),
        lambda seconds, n, total: f"الفرع غير ظاهر في المستودع بعد: محاولة جديدة بعد {ltr(seconds)} ثانية ({ltr(n)} من {ltr(total)})",
    ),
    (
        re.compile(r"^Downloading the code of (.+) \((.+)\) from GitHub$"),
        lambda repo, branch: f"تنزيل شيفرة {ltr(repo)} ({ltr(branch)}) من GitHub",
    ),
    (
        re.compile(r"^Loading the backup of (.+) of (.+) into database (.+)$"),
        lambda instance, taken, db: f"تحميل نسخة {ltr(instance)} الاحتياطية من {taken} في قاعدة البيانات {ltr(db)}",
    ),
    (
        re.compile(r"^Loading the backup of (.+) into database (.+)$"),
        lambda instance, db: f"تحميل نسخة {ltr(instance)} الاحتياطية في قاعدة البيانات {ltr(db)}",
    ),
    (
        re.compile(r"^Preparing the Odoo (\S+) Enterprise add-ons$"),
        lambda version: f"تجهيز إضافات Odoo {ltr(version)} Enterprise",
    ),
    (re.compile(r"^Putting the instance back to (.+)$"), lambda previous: f"إعادة البيئة إلى {ltr(previous)}"),
    (
        re.compile(r"^Restoring the backup of (.+) from (.+)$"),
        lambda taken, origin: f"استعادة النسخة الاحتياطية من {taken} من {ltr(origin)}",
    ),
    (re.compile(r"^Restoring the backup of (.+)$"), lambda taken: f"استعادة النسخة الاحتياطية من {taken}"),
    (re.compile(r"^Rolling back to (.+), before the restore$"), lambda taken: f"التراجع إلى {taken}، قبل الاستعادة"),
    (re.compile(r"^Switching the code to branch (.+)$"), lambda branch: f"تبديل الشيفرة إلى الفرع {ltr(branch)}"),
    (re.compile(r"^Switching the code to (.+)$"), lambda branch: f"تبديل الشيفرة إلى {ltr(branch)}"),
    (re.compile(r"^Use (.+) for production$"), lambda branch: f"استخدام {ltr(branch)} للإنتاج"),
    (re.compile(r"^Putting production back on (.+)$"), lambda branch: f"إعادة الإنتاج إلى {ltr(branch)}"),
    (re.compile(r"^Upgrading modules: changed modules$"), lambda: "ترقية الوحدات: الوحدات التي تغيّرت"),
    (re.compile(r"^Upgrading modules: (.+)$"), lambda modules: f"ترقية الوحدات: {ltr(modules)}"),
    (re.compile(r"^Downloading (\S+) (\S+)$"), lambda plugin, version: f"تنزيل {ltr(plugin)} {ltr(version)}"),
    (re.compile(r"^Off-site copy of (.+) \(again\)$"), lambda name: f"نسخ {ltr(name)} خارج الخادم (مجددًا)"),
    (re.compile(r"^Off-site copy of (.+)$"), lambda name: f"نسخ {ltr(name)} خارج الخادم"),
    (re.compile(r"^Check of the off-site copy (.+)$"), lambda id: f"فحص النسخة خارج الخادم {ltr(id)}"),
    (re.compile(r"^Copying (.+) to (.+)$"), lambda file, where: f"نسخ {ltr(file)} إلى {ltr(where)}"),
    (re.compile(r"^Downloading and checking (.+)$"), lambda file: f"تنزيل {ltr(file)} وفحصه"),
    (re.compile(r"^Restoring (\S+)$"), lambda file: f"استعادة {ltr(file)}"),
    (re.compile(r"^Restarting (.+)$"), lambda name: f"إعادة تشغيل {ltr(name)}"),
    (
        re.compile(r"^Removing (.+), its database and its files$"),
        lambda name: f"إزالة {ltr(name)} وقاعدة بياناته وملفاته",
    ),
    (re.compile(r"^Starting (.+)$"), lambda name: f"تشغيل {ltr(name)}"),
    (re.compile(r"^Stopping (.+)$"), lambda name: f"إيقاف {ltr(name)}"),
    (re.compile(r"^Telling (.+) its new address$"), lambda name: f"إبلاغ {ltr(name)} بعنوانه الجديد"),
    (re.compile(r"^Waiting for (.+) to be ready$"), lambda name: f"انتظار جاهزية {ltr(name)}"),
    (
        re.compile(r"^Recreating (.+) from the panel's configuration$"),
        lambda services: f"إعادة إنشاء {ltr(services)} من إعدادات اللوحة",
    ),
]


def translate(text: str) -> str:
    """The Arabic for a job or step title, or the title as it is when there is none (an older title that named a tool
    is reworded first: core/plain_titles.py)."""
    if not text:
        return text
    from sudoo.core.plain_titles import plain

    text = plain(text)
    if text in AR_EXACT:
        return AR_EXACT[text]
    for pattern, make in AR_PATTERNS:
        found = pattern.match(text)
        if found:
            return make(*found.groups())
    return text
