// Why code could not be built, in the reader's language: the server sends a code and what it found
// (core/build_reasons.py); the English sentences are the server's, word for word (tests/test_build_reasons.py).
import { ltr } from "./plural.ts";
import type { BuildFailure } from "@/api/types";

interface Words {
  reasons: Record<string, { what: string; todo: string }>;
  kept: { version: string; nothing: string };
  again: string;
}

const en: Words = {
  reasons: {
    package_missing: {
      what: "The app {app} needs the package {package}, which does not exist.",
      todo: "Correct the list of packages in the app, or ask its developer to.",
    },
    package_version: {
      what: "The app {app} needs the package {package}, and that version does not exist.",
      todo: "Correct the version in the app's list of packages, or ask its developer to.",
    },
    package_conflict: {
      what: "The packages the app {app} needs do not work together: {package} does not fit the others.",
      todo: "Correct the versions in the app's list of packages, or ask its developer to.",
    },
    python_version: {
      what: "The app {app} needs Python {needed}, and this instance has Python {found}.",
      todo: "Use a branch or release of the app that was made for this version.",
    },
    app_failed: {
      what: "The app {app} could not be installed.",
      todo: "People who may read the log see the app's own error there. Correct the app, or ask its developer to.",
    },
    app_needed: {
      what: "The app {app} needs the app {other}, which this instance does not have.",
      todo: "Use a version of the app that does not need it, or create an instance with both apps.",
    },
    app_version: {
      what: "The app {app} needs {other} {needed}, and this instance has {other} {found}.",
      todo: "Use a branch or release of the app that was made for this version.",
    },
    not_an_app: {
      what: "The code of {app} is not an app that can be installed: the file {file} is missing.",
      todo: "Check that its repository and its branch are the right ones.",
    },
    branch_missing: {
      what: "The app {app} follows the branch {branch}, which does not exist any more.",
      todo: "Bring the branch back, or create an instance that follows another branch.",
    },
    release_missing: {
      what: "The app {app} has no release {release}.",
      todo: "Choose a release that exists.",
    },
    no_access: {
      what: "The code of the app {app} could not be read: its repository does not exist, or the panel has no access to it.",
      todo: "Give the panel access to the repository on the Code access page.",
    },
    app_download: {
      what: "The code of the app {app} could not be downloaded.",
      todo: "Check the server's internet connection, and the panel's access to the repository.",
    },
    conflicts: {
      what: "The new code has merge conflicts that were not resolved: {files}.",
      todo: "Resolve them and push again.",
    },
    disk: {
      what: "The server's disk has no room for the new code.",
      todo: "Delete instances or backups that are no longer needed.",
    },
    memory_short: {
      what: "The server has too little free memory for the new code: {needed} are needed, {free} are free.",
      todo: "Pause instances nobody uses. An administrator can ask for less with the setting {setting}.",
    },
    disk_short: {
      what: "The server has too little free disk for the new code: {needed} are needed, {free} are free.",
      todo: "Delete instances or backups that are no longer needed. An administrator can ask for less with the setting {setting}.",
    },
    download: {
      what: "Not everything the apps need could be downloaded.",
      todo: "Check the server's internet connection. What was downloaded so far is kept where possible.",
    },
    stalled: {
      what: "It was stopped, because nothing was downloaded or computed for {minutes} minutes.",
      todo: "Check the server's internet connection.",
    },
    time: {
      what: "It was stopped after {minutes} minutes, the most it may take.",
      todo: "A slow internet connection can be the reason. An administrator can allow more time with the setting {setting}.",
    },
    memory: {
      what: "It needed more memory than it may take ({limit}).",
      todo: "An administrator can allow more with the setting {setting}, if the server has it to spare.",
    },
    blocked: {
      what: "An app asked for an address it may not reach while it is prepared.",
      todo: "An administrator finds the address in the server's log, and can allow it when it is needed.",
    },
    address: {
      what: "The address of the app {app}'s repository cannot be used.",
      todo: "Use a repository on a public host, and check its address for typing mistakes.",
    },
    not_a_release: {
      what: "The app {app} is at {release}, which is not a release.",
      todo: "Choose one of its releases.",
    },
    app_unreadable: {
      what: "The app {app} does not say clearly which versions it is for.",
      todo: "Correct that in the app, or ask its developer to.",
    },
    other_app: {
      what: "An app that belongs to another project of this panel could not be prepared.",
      todo: "Ask someone who looks after that project, or an administrator.",
    },
    unknown: {
      what: "The new code could not be prepared, and the panel did not recognise the reason.",
      todo: "People who may read the log see the last lines there.",
    },
  },
  kept: {
    version: "The instance was not changed: it still has the version from before.",
    nothing: "No instance was created.",
  },
  again: "Then try again.",
};

const ar: typeof en = {
  reasons: {
    package_missing: {
      what: "يحتاج التطبيق {app} إلى الحزمة {package}، وهي غير موجودة.",
      todo: "صحّح قائمة الحزم في التطبيق، أو اطلب ذلك من مطوّره.",
    },
    package_version: {
      what: "يحتاج التطبيق {app} إلى الحزمة {package}، وهذا الإصدار غير موجود.",
      todo: "صحّح الإصدار في قائمة حزم التطبيق، أو اطلب ذلك من مطوّره.",
    },
    package_conflict: {
      what: "الحزم التي يحتاجها التطبيق {app} لا تعمل معًا: {package} لا تتوافق مع البقية.",
      todo: "صحّح الإصدارات في قائمة حزم التطبيق، أو اطلب ذلك من مطوّره.",
    },
    python_version: {
      what: "يحتاج التطبيق {app} إلى بايثون {needed}، وفي هذه البيئة بايثون {found}.",
      todo: "استخدم فرعًا أو إصدارًا من التطبيق أُعدّ لهذا الإصدار.",
    },
    app_failed: {
      what: "تعذّر تثبيت التطبيق {app}.",
      todo: "من يحق له قراءة السجل يجد فيه خطأ التطبيق نفسه. صحّح التطبيق، أو اطلب ذلك من مطوّره.",
    },
    app_needed: {
      what: "يحتاج التطبيق {app} إلى التطبيق {other}، وهو غير موجود في هذه البيئة.",
      todo: "استخدم إصدارًا من التطبيق لا يحتاجه، أو أنشئ بيئة فيها التطبيقان معًا.",
    },
    app_version: {
      what: "يحتاج التطبيق {app} إلى {other} {needed}، وفي هذه البيئة {other} {found}.",
      todo: "استخدم فرعًا أو إصدارًا من التطبيق أُعدّ لهذا الإصدار.",
    },
    not_an_app: {
      what: "شيفرة {app} ليست تطبيقًا يمكن تثبيته: الملف {file} غير موجود.",
      todo: "تأكد من أن المستودع والفرع هما الصحيحان.",
    },
    branch_missing: {
      what: "يتبع التطبيق {app} الفرع {branch}، ولم يعد هذا الفرع موجودًا.",
      todo: "أعد الفرع، أو أنشئ بيئة تتبع فرعًا آخر.",
    },
    release_missing: {
      what: "لا يوجد للتطبيق {app} إصدار {release}.",
      todo: "اختر إصدارًا موجودًا.",
    },
    no_access: {
      what: "تعذّرت قراءة شيفرة التطبيق {app}: مستودعه غير موجود، أو لا تملك اللوحة وصولًا إليه.",
      todo: "امنح اللوحة وصولًا إلى المستودع من صفحة الوصول إلى الشيفرة.",
    },
    app_download: {
      what: "تعذّر تنزيل شيفرة التطبيق {app}.",
      todo: "تحقق من اتصال الخادم بالإنترنت، ومن وصول اللوحة إلى المستودع.",
    },
    conflicts: {
      what: "في الشيفرة الجديدة تعارضات دمج لم تُحل: {files}.",
      todo: "حُلّها وادفع من جديد.",
    },
    disk: {
      what: "لا مكان للشيفرة الجديدة على قرص الخادم.",
      todo: "احذف بيئات أو نسخًا احتياطية لم تعد مطلوبة.",
    },
    memory_short: {
      what: "ذاكرة الخادم الحرة لا تكفي للشيفرة الجديدة: المطلوب {needed} والمتاح {free}.",
      todo: "أوقف مؤقتًا بيئات لا يستخدمها أحد. ويستطيع المدير تقليل المطلوب بالإعداد {setting}.",
    },
    disk_short: {
      what: "مساحة قرص الخادم الحرة لا تكفي للشيفرة الجديدة: المطلوب {needed} والمتاح {free}.",
      todo: "احذف بيئات أو نسخًا احتياطية لم تعد مطلوبة. ويستطيع المدير تقليل المطلوب بالإعداد {setting}.",
    },
    download: {
      what: "تعذّر تنزيل كل ما تحتاجه التطبيقات.",
      todo: "تحقق من اتصال الخادم بالإنترنت. يُحتفظ بما نُزّل حتى الآن حيث أمكن.",
    },
    stalled: {
      what: "أُوقف العمل لأن شيئًا لم يُنزَّل أو يُحسب مدة {minutes} دقيقة.",
      todo: "تحقق من اتصال الخادم بالإنترنت.",
    },
    time: {
      what: "أُوقف العمل بعد {minutes} دقيقة، وهي أقصى مدة مسموح بها.",
      todo: "قد يكون السبب بطء الاتصال بالإنترنت. يستطيع المدير السماح بوقت أطول من الإعداد {setting}.",
    },
    memory: {
      what: "احتاج العمل إلى ذاكرة أكبر من المسموح بها ({limit}).",
      todo: "يستطيع المدير السماح بأكثر من الإعداد {setting}، إن كان لدى الخادم ما يكفي.",
    },
    blocked: {
      what: "طلب أحد التطبيقات أثناء تجهيزه عنوانًا لا يُسمح له بالوصول إليه.",
      todo: "يجد المدير العنوان في سجل الخادم، ويستطيع السماح به إن كان مطلوبًا.",
    },
    address: {
      what: "لا يمكن استخدام عنوان مستودع التطبيق {app}.",
      todo: "استخدم مستودعًا على خادم عام، وتحقق من عدم وجود خطأ في كتابة عنوانه.",
    },
    not_a_release: {
      what: "التطبيق {app} على {release}، وهو ليس إصدارًا.",
      todo: "اختر أحد إصداراته.",
    },
    app_unreadable: {
      what: "لا يوضح التطبيق {app} الإصدارات التي أُعدّ لها.",
      todo: "صحّح ذلك في التطبيق، أو اطلب ذلك من مطوّره.",
    },
    other_app: {
      what: "تعذّر تجهيز تطبيق يتبع مشروعًا آخر في هذه اللوحة.",
      todo: "اسأل من يتولى ذلك المشروع، أو أحد المديرين.",
    },
    unknown: {
      what: "تعذّر تجهيز الشيفرة الجديدة، ولم تتعرف اللوحة على السبب.",
      todo: "من يحق له قراءة السجل يجد فيه الأسطر الأخيرة.",
    },
  },
  kept: {
    version: "لم تتغير البيئة: ما زالت على الإصدار السابق.",
    nothing: "لم تُنشأ أي بيئة.",
  },
  again: "ثم أعد المحاولة.",
};

export default { en, ar };

/** What was missing, what is in use now, and what to do; null when this web app knows none of the reasons (the
 *  server's own English then says it). */
export function buildText(t: Words, found: BuildFailure): { reason: string; kept: string; todo: string } | null {
  const known = found.reasons.filter((r) => t.reasons[r.code]);
  if (!known.length || known.length < found.reasons.length) return null;
  const said = (part: "what" | "todo") =>
    [...new Set(known.map((r) => t.reasons[r.code]![part].replace(/\{(\w+)\}/g, (_, key) => ltr(r[key] ?? ""))))].join(
      " ",
    );
  return {
    reason: said("what"),
    kept: found.kept ? t.kept[found.kept] : "",
    todo: `${said("todo")} ${t.again}`,
  };
}
