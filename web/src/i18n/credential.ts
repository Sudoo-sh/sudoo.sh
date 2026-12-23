/** Instance passwords on the Access tab (confirming it is you: i18n/confirm.ts). */

const en = {
  access: {
    reason: "Reason",
    reasons: {
      restore: "Restore",
      incident: "Incident",
      "support-request": "Support request",
      migration: "Migration",
      audit: "Audit",
      "security-review": "Security review",
    } as Record<string, string>,
    ticket: "Ticket (optional)",
    showAdmin: "Show the Odoo admin password",
    showAdministrator: "Show the administrator's password",
    showMaster: "Show the master password",
    masterOnly: "Only a super admin can read the master password. Each reading is recorded with its reason.",
    hidesIn: (seconds: number) =>
      `Shown for ${seconds} s more, then hidden. This page does not save it. Copying it leaves a copy in your clipboard.`,
    hideNow: "Hide now",
    hidden: "Hidden",
    pending: "A change of the password is not finished. Set a new password to finish it.",
    uncertain: (runs: string) =>
      `The last change may or may not have reached ${runs}. No password is shown. Set a new one to finish it.`,
    unreadable: "The password cannot be read.",
    notShown: "Not shown",
    stateOwn: "This instance has its own admin password.",
    stateLegacy: "This instance still uses the password from before. Reading it needs the same check.",
  },
  change: {
    button: "Set a new password",
    running: "Setting a new password…",
    title: "Set a new administrator's password?",
    text: "The panel makes a new password for the administrator. The old one stops working at once, and whoever is signed in with it may have to sign in again.",
    done: "The administrator has a new password",
    doneText: "You can show it here.",
    notStarted: "The password was not changed",
  },
};

const ar: typeof en = {
  access: {
    reason: "السبب",
    reasons: {
      restore: "استرجاع",
      incident: "حادثة",
      "support-request": "طلب دعم",
      migration: "ترحيل",
      audit: "تدقيق",
      "security-review": "مراجعة أمنية",
    },
    ticket: "رقم التذكرة (اختياري)",
    showAdmin: "اعرض كلمة مرور مدير Odoo",
    showAdministrator: "اعرض كلمة مرور المدير",
    showMaster: "اعرض كلمة المرور الرئيسية",
    masterOnly: "المسؤول الأعلى وحده يقرأ كلمة المرور الرئيسية. تُسجَّل كل قراءة مع سببها.",
    hidesIn: (seconds: number) => `تُعرض ${seconds} ث أخرى ثم تُخفى. لا تحفظها هذه الصفحة. نسخها يترك نسخة في الحافظة.`,
    hideNow: "أخفِ الآن",
    hidden: "مخفية",
    pending: "لم ينتهِ تغيير كلمة المرور. عيّن كلمة مرور جديدة لإنهائه.",
    uncertain: (runs: string) =>
      `قد يكون آخر تغيير وصل إلى ${runs} وقد لا يكون. لا تُعرض كلمة مرور. عيّن كلمة جديدة لإنهائه.`,
    unreadable: "تعذّرت قراءة كلمة المرور.",
    notShown: "غير معروضة",
    stateOwn: "لهذه البيئة كلمة مرور مدير خاصة بها.",
    stateLegacy: "ما زالت هذه البيئة تستخدم كلمة المرور القديمة. تحتاج قراءتها إلى التحقق نفسه.",
  },
  change: {
    button: "عيّن كلمة مرور جديدة",
    running: "يجري تعيين كلمة مرور جديدة…",
    title: "تعيين كلمة مرور جديدة للمدير؟",
    text: "تنشئ اللوحة كلمة مرور جديدة للمدير. تتوقف القديمة عن العمل فورًا، وقد يحتاج من سجّل الدخول بها إلى تسجيل الدخول من جديد.",
    done: "صارت للمدير كلمة مرور جديدة",
    doneText: "يمكنك عرضها هنا.",
    notStarted: "لم تتغيّر كلمة المرور",
  },
};

export default { en, ar };
