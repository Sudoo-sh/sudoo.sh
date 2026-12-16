/** The dot before each branch in a project's branch list (components/BranchDot): what state the branch's instance is
 *  in, read out and shown on hover, and the legend that explains every look. */

const en = {
  reason: {
    running: "Running",
    creating: "Being created",
    starting: "Starting",
    working: "Working",
    workingOn: (action: string) => `Working: ${action}`,
    paused: "Paused — starts when opened",
    switchedOff: "Switched off",
    stopped: "Stopped",
    expired: "Switched off — waiting for deletion",
    checking: "Checking",
    unreachable: "Its server is offline",
    gatewayError: "Cannot be reached",
    buildFailed: "Last build failed",
    buildFailedRolledBack: "Last build failed — the previous code is still in use",
    none: "No instance yet",
  },
  legend: {
    title: "What the dots mean",
    running: "Running",
    working: "Being created, starting or building",
    paused: "Paused — starts when opened",
    off: "Switched off or stopped",
    expired: "Switched off — waiting for deletion",
    checking: "Being checked",
    failed: "Last build failed, or cannot be reached",
    none: "No instance yet",
  },
};

const ar: typeof en = {
  reason: {
    running: "تعمل",
    creating: "قيد الإنشاء",
    starting: "قيد التشغيل",
    working: "قيد العمل",
    workingOn: (action) => `قيد العمل: ${action}`,
    paused: "متوقفة مؤقتًا — تعمل عند فتحها",
    switchedOff: "مطفأة",
    stopped: "متوقفة",
    expired: "مطفأة — تنتظر الحذف",
    checking: "قيد الفحص",
    unreachable: "خادمها غير متصل",
    gatewayError: "يتعذّر الوصول إليها",
    buildFailed: "فشل آخر بناء",
    buildFailedRolledBack: "فشل آخر بناء — ما زالت الشيفرة السابقة مستخدمة",
    none: "لا بيئة بعد",
  },
  legend: {
    title: "ماذا تعني النقاط",
    running: "تعمل",
    working: "قيد الإنشاء أو التشغيل أو البناء",
    paused: "متوقفة مؤقتًا — تعمل عند فتحها",
    off: "مطفأة أو متوقفة",
    expired: "مطفأة — تنتظر الحذف",
    checking: "قيد الفحص",
    failed: "فشل آخر بناء، أو يتعذّر الوصول إليها",
    none: "لا بيئة بعد",
  },
};

export default { en, ar };
