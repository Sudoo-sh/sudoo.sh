// The words of the "Open Odoo" card on a project's and a branch's Settings tab (components/OpenOdooSettings.tsx).

import { ltr } from "./plural.ts";

const en = {
  title: "Open Odoo",
  projectText:
    "Open Odoo signs in to this project's instances as the user below, with a link that works once, for one minute, and is recorded in the activity log. Branches can choose their own.",
  aloneText:
    "Open Odoo signs in to this project's instances as the user below, with a link that works once, for one minute, and is recorded in the activity log.",
  branchText:
    "Open Odoo signs in to this branch's instances as the user below, with a link that works once, for one minute, and is recorded in the activity log.",
  defaultUser: "Default user",
  defaultUserHint:
    "The login of an Odoo user. When it does not exist or is not an active internal user, the person chooses one instead.",
  inheritPlaceholder: (login: string) => `${ltr(login)} (inherited)`,
  production: "Confirmation in production",
  productionHint:
    "What Open Odoo asks before it signs in to a production instance. Development and staging ask nothing more than the right to connect.",
  nonProductionAsks: "The server setting also asks for Confirm it's you in development and staging.",
  inherit: (value: string) => `Inherit (${value})`,
  values: {
    any_second_factor: "Confirm it's you, any method",
    passkey_only: "Confirm it's you with a passkey",
    off: "Not asked",
  } as Record<string, string>,
  valueHints: {
    any_second_factor: "A passkey, the authenticator app, an e-mailed code or a recovery code.",
    passkey_only: "Only a passkey. Connect as in production then needs one too.",
    off: "The right to connect is enough.",
  } as Record<string, string>,
  weaker: "Weaker than the locked value",
  lockBranches: "Branches cannot choose a weaker confirmation",
  lockBranchesHint: "Branches can still choose a stricter one.",
  sources: {
    setOnProject: "Set on this project",
    setOnBranch: "Set on this branch",
    requiredByServer: "Required by the server setting",
    requiredByProject: "Required by the project",
    fromServer: "From the server setting",
    fromProject: "From the project",
  },
  atLeast: (value: string, by: "server" | "project") =>
    by === "server" ? `The server setting requires at least: ${value}.` : `The project requires at least: ${value}.`,
  ignored: "A weaker value saved here does not apply: a lock above requires more.",
  save: "Save",
  saved: "Saved",
  reset: "Inherit again",
  notSaved: "The Open Odoo settings were not saved",
  readOnly: "Changing these settings needs the right to change the project's settings.",
  productionReadOnly: "Changing the production confirmation needs the rights to production.",
  changed: (who: string, when: string) => `Changed by ${who} ${when}`,
};

const ar: typeof en = {
  title: "افتح أودو",
  projectText:
    "يسجّل «افتح أودو» الدخول إلى بيئات هذا المشروع باسم المستخدم أدناه، برابط يعمل مرة واحدة لمدة دقيقة ويُسجَّل في سجل النشاط. يمكن لكل فرع أن يختار مستخدمه.",
  aloneText:
    "يسجّل «افتح أودو» الدخول إلى بيئات هذا المشروع باسم المستخدم أدناه، برابط يعمل مرة واحدة لمدة دقيقة ويُسجَّل في سجل النشاط.",
  branchText:
    "يسجّل «افتح أودو» الدخول إلى بيئات هذا الفرع باسم المستخدم أدناه، برابط يعمل مرة واحدة لمدة دقيقة ويُسجَّل في سجل النشاط.",
  defaultUser: "المستخدم الافتراضي",
  defaultUserHint:
    "اسم الدخول لمستخدم في أودو. إذا لم يكن موجودًا أو لم يكن مستخدمًا داخليًا نشطًا، يختار الشخص مستخدمًا آخر.",
  inheritPlaceholder: (login) => `${ltr(login)} (موروث)`,
  production: "التأكيد في الإنتاج",
  productionHint: "ما يطلبه «افتح أودو» قبل الدخول إلى بيئة إنتاج. لا يطلب التطوير والتجهيز أكثر من صلاحية الدخول.",
  nonProductionAsks: "يطلب إعداد الخادم أيضًا تأكيد الهوية في التطوير والتجهيز.",
  inherit: (value) => `وراثة (${value})`,
  values: {
    any_second_factor: "تأكيد الهوية بأي طريقة",
    passkey_only: "تأكيد الهوية بمفتاح المرور",
    off: "لا يُطلب شيء",
  },
  valueHints: {
    any_second_factor: "مفتاح مرور، أو تطبيق المصادقة، أو رمز بالبريد، أو رمز استرداد.",
    passkey_only: "مفتاح المرور فقط. ويحتاج حينها «الدخول باسم مستخدم» في الإنتاج إليه أيضًا.",
    off: "تكفي صلاحية الدخول.",
  },
  weaker: "أضعف من القيمة المقفلة",
  lockBranches: "لا يمكن للفروع اختيار تأكيد أضعف",
  lockBranchesHint: "ويمكنها اختيار تأكيد أقوى.",
  sources: {
    setOnProject: "محدد في هذا المشروع",
    setOnBranch: "محدد في هذا الفرع",
    requiredByServer: "يفرضه إعداد الخادم",
    requiredByProject: "يفرضه المشروع",
    fromServer: "من إعداد الخادم",
    fromProject: "من المشروع",
  },
  atLeast: (value, by) =>
    by === "server" ? `يفرض إعداد الخادم على الأقل: ${value}.` : `يفرض المشروع على الأقل: ${value}.`,
  ignored: "القيمة الأضعف المحفوظة هنا لا تُطبَّق: قفل في مستوى أعلى يطلب أكثر.",
  save: "احفظ",
  saved: "حُفظ",
  reset: "عُد إلى الوراثة",
  notSaved: "لم تُحفظ إعدادات «افتح أودو»",
  readOnly: "يحتاج تغيير هذه الإعدادات إلى صلاحية تغيير إعدادات المشروع.",
  productionReadOnly: "يحتاج تغيير تأكيد الإنتاج إلى صلاحيات الإنتاج.",
  changed: (who, when) => `غيّره ${who} ${when}`,
};

export default { en, ar };
