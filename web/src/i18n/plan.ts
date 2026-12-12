/** Settings › Plan and the plan's banners: the panel's Sudoo.sh plan from the hub's signed licence. A plan is
 *  "خطة", a production branch "فرع إنتاج", the account site "موقع الحساب". Plan names stay as they are (Free, Pro). */
import { countIn, iso, ltr, type Plural } from "./plural.ts";

const BRANCHES_EN: Plural = { one: "# production branch", other: "# production branches" };
const BRANCHES_AR: Plural = {
  zero: "# فرع إنتاج",
  one: "فرع إنتاج واحد",
  two: "فرعا إنتاج",
  few: "# فروع إنتاج",
  many: "# فرع إنتاج",
  other: "# فرع إنتاج",
};

const DAYS_EN: Plural = { one: "# day", other: "# days" };
const DAYS_AR: Plural = { zero: "# يوم", one: "يوم واحد", two: "يومان", few: "# أيام", many: "# يومًا", other: "# يوم" };

const en = {
  title: "Plan",
  text: "What this panel's Sudoo.sh plan allows, as the signed licence from the hub says, and what the panel uses.",
  plan: (name: string) => `${iso(name)} plan`,
  sources: {
    hub: "Confirmed by Sudoo.sh",
    grace: "Sudoo.sh cannot be reached: the last licence applies",
    expired: "Not confirmed for too long: no new production branches",
    unlinked: "Not linked: the Free plan of the licence",
    default: "Linked, waiting for the first licence: the Free plan",
  },
  account: (name: string) => `Account: ${iso(name)}`,
  validUntil: (when: string) => `Licence valid until ${when}`,
  heardAt: (when: string) => `Last confirmed ${when}`,
  managePlan: "Manage the plan",
  comparePlans: "Compare plans",
  linkPanel: "Link this panel",
  entitlements: "What the plan allows",
  usage: "What this panel uses",
  productionBranches: "Production branches",
  additionalServers: "Additional servers",
  additionalServersOver: (joined: number, allowed: number) =>
    `${joined} additional servers are joined and the plan includes ${allowed}. They keep working. New servers cannot join until the count is under the allowance: lower it, buy the extra server add-on, or upgrade.`,
  servers: "Servers",
  projects: "Projects",
  unlimited: "Unlimited",
  of: (used: number, limit: string) => `${used} of ${limit}`,
  features: "Features",
  sellingDescription:
    "Sell Odoo Solutions to your customers from your own store, with orders, approvals and automatic installation. Included in the Partner plan.",
  feature: {
    teams: "Teams",
    per_project_access: "Access per project and per branch",
    custom_domains: "Custom domains",
    offsite_backups: "Off-site backups",
  },
  included: "Included",
  notIncluded: "Not on this plan",
  support: "Support",
  supportLevels: { community: "Community", email: "E-mail", priority: "Priority" } as Record<string, string>,
  addons: "Add-ons",
  addon: (code: string, n: number) => `${code.replace(/_/g, " ")} × ${n}`,
  period: "Billing period",
  periods: { month: "Monthly", year: "12 months", two_years: "24 months" } as Record<string, string>,
  renewal: "Renews",
  trialLabel: "Extended trial",
  instancesByStage: "Instances by stage",
  stages: { production: "Production", staging: "Staging", development: "Development" },
  branchNames: "Production branches counted",
  noProduction: "No production branch yet.",
  withheld: "New production branches are withheld",
  withheldReasons: {
    declaration_required: "The account has not said yet how it uses Sudoo.sh. Do it on the account site.",
    verification_required:
      "The company of the account is not verified yet. Finish its verification on the account site.",
    licence_acceptance_required: "The account has not accepted the current licence agreement yet.",
  } as Record<string, string>,
  withheldKeep: "The production branches you have keep serving; only new ones wait.",
  banned:
    "The Sudoo.sh account of this panel is suspended. What runs keeps serving; no new production branch can be made.",
  overLimit: "This panel runs more than its plan allows.",
  leaving:
    "After the downgrade, these production branches are not kept and become development branches (nothing is deleted):",
  leavingNone:
    "Choose which production branches to keep on the account site; the others become development branches when the downgrade applies.",
  chooseKept: "Choose the branches to keep",
  kept: (names: string) => `Kept: ${names}`,
  refusal: "One more production branch:",
  unlinkedBanner: (n: number) =>
    `This panel is not linked to a Sudoo.sh account, so it has the Free plan of the licence: ${countIn("en", n, BRANCHES_EN)} and the paid features off.`,
  unlinkedAction: "Link it in Settings, Marketplace",
  linkTitle: (days: number) => `Link this panel to your Sudoo.sh account — ${countIn("en", days, DAYS_EN)} left.`,
  linkText: "Panels are linked within the first days after they start. Until then everything works.",
  linkOverdue: "Link this panel to your Sudoo.sh account.",
  linkOverdueText:
    "The days to link it have passed: new instances, moving to production and updates wait until it is linked. Instances keep serving and backups keep running.",
  linkButton: "Link this panel",
  linkAskSuperAdmin: "A super admin links it in Settings, Marketplace.",
  expiredBanner:
    "The panel could not confirm its plan with Sudoo.sh for too long. Everything keeps running; new production branches wait until the hub is reached.",
  leavingBanner: (names: string) => `After the plan's downgrade, ${names} will become development branches.`,
  upsell: (feature: string) => `${feature} come with the Pro and Business plans.`,
  upsellOne: (feature: string) => `${feature} comes with the Pro and Business plans.`,
};

const ar: typeof en = {
  title: "الخطة",
  text: "ما تسمح به خطة Sudoo.sh لهذه اللوحة، كما تقول الرخصة الموقّعة من المركز، وما تستخدمه اللوحة.",
  plan: (name: string) => `خطة ${iso(name)}`,
  sources: {
    hub: "أكّدتها Sudoo.sh",
    grace: "لا يمكن الوصول إلى Sudoo.sh: تُطبَّق آخر رخصة",
    expired: "لم تُؤكَّد مدة طويلة: لا فروع إنتاج جديدة",
    unlinked: "غير مرتبطة: خطة Free في الرخصة",
    default: "مرتبطة، بانتظار أول رخصة: خطة Free",
  },
  account: (name: string) => `الحساب: ${iso(name)}`,
  validUntil: (when: string) => `الرخصة صالحة حتى ${when}`,
  heardAt: (when: string) => `آخر تأكيد ${when}`,
  managePlan: "إدارة الخطة",
  comparePlans: "قارن الخطط",
  linkPanel: "اربط هذه اللوحة",
  entitlements: "ما تسمح به الخطة",
  usage: "ما تستخدمه هذه اللوحة",
  productionBranches: "فروع الإنتاج",
  additionalServers: "الخوادم الإضافية",
  additionalServersOver: (joined: number, allowed: number) =>
    `عدد الخوادم الإضافية المنضمة ${joined}، والخطة تشمل ${allowed}. تبقى كلها تعمل. لا يمكن ضم خوادم جديدة حتى ينخفض العدد عن الحد: قلّل العدد أو اشترِ إضافة الخادم الإضافي أو رقِّ الخطة.`,
  servers: "الخوادم",
  projects: "المشاريع",
  unlimited: "بلا حد",
  of: (used: number, limit: string) => `${used} من ${limit}`,
  features: "الميزات",
  sellingDescription:
    "بِع حلول Odoo لعملائك من متجرك الخاص، مع الطلبات والموافقات والتثبيت التلقائي. هذه الميزة مشمولة في خطة الشريك (Partner).",
  feature: {
    teams: "الفرق",
    per_project_access: "الوصول لكل مشروع ولكل فرع",
    custom_domains: "النطاقات المخصصة",
    offsite_backups: "النسخ الاحتياطية خارج الخادم",
  },
  included: "مشمولة",
  notIncluded: "ليست في هذه الخطة",
  support: "الدعم",
  supportLevels: { community: "المجتمع", email: "البريد الإلكتروني", priority: "أولوية" } as Record<string, string>,
  addons: "الإضافات",
  addon: (code: string, n: number) => `${ltr(code)} × ${n}`,
  period: "فترة الفوترة",
  periods: { month: "شهرية", year: "12 شهرًا", two_years: "24 شهرًا" } as Record<string, string>,
  renewal: "التجديد",
  trialLabel: "فترة تجريبية ممددة",
  instancesByStage: "النسخ حسب المرحلة",
  stages: { production: "الإنتاج", staging: "الاختبار", development: "التطوير" },
  branchNames: "فروع الإنتاج المحسوبة",
  noProduction: "لا يوجد فرع إنتاج بعد.",
  withheld: "فروع الإنتاج الجديدة موقوفة",
  withheldReasons: {
    declaration_required: "لم يذكر الحساب بعد كيف يستخدم Sudoo.sh. افعل ذلك في موقع الحساب.",
    verification_required: "لم يُتحقَّق بعد من شركة الحساب. أكمل التحقق في موقع الحساب.",
    licence_acceptance_required: "لم يقبل الحساب اتفاقية الترخيص الحالية بعد.",
  } as Record<string, string>,
  withheldKeep: "تستمر فروع الإنتاج الموجودة في الخدمة؛ وتنتظر الجديدة فقط.",
  banned: "حساب Sudoo.sh لهذه اللوحة معلّق. يستمر ما يعمل في الخدمة؛ ولا يمكن إنشاء فرع إنتاج جديد.",
  overLimit: "تشغّل هذه اللوحة أكثر مما تسمح به خطتها.",
  leaving: "بعد تخفيض الخطة، لا تبقى فروع الإنتاج هذه وتصبح فروع تطوير (لا يُحذف شيء):",
  leavingNone: "اختر فروع الإنتاج التي تبقى في موقع الحساب؛ وتصبح الأخرى فروع تطوير حين يُطبَّق التخفيض.",
  chooseKept: "اختر الفروع التي تبقى",
  kept: (names: string) => `تبقى: ${names}`,
  refusal: "فرع إنتاج إضافي:",
  unlinkedBanner: (n: number) =>
    `هذه اللوحة غير مرتبطة بحساب Sudoo.sh، لذا لها خطة Free في الرخصة: ${countIn("ar", n, BRANCHES_AR)} والميزات المدفوعة متوقفة.`,
  unlinkedAction: "اربطها من الإعدادات، متجر الإضافات",
  linkTitle: (days: number) => `اربط هذه اللوحة بحساب Sudoo.sh الخاص بك — بقي ${countIn("ar", days, DAYS_AR)}.`,
  linkText: "تُربط اللوحات خلال الأيام الأولى بعد تشغيلها. وحتى ذلك الحين يعمل كل شيء.",
  linkOverdue: "اربط هذه اللوحة بحساب Sudoo.sh الخاص بك.",
  linkOverdueText:
    "انقضت أيام الربط: تنتظر البيئات الجديدة والنقل إلى الإنتاج والتحديثات حتى تُربط. تستمر البيئات في الخدمة ويستمر النسخ الاحتياطي.",
  linkButton: "اربط هذه اللوحة",
  linkAskSuperAdmin: "يربطها مسؤول أعلى من الإعدادات، متجر الإضافات.",
  expiredBanner:
    "لم تستطع اللوحة تأكيد خطتها مع Sudoo.sh مدة طويلة. يستمر كل شيء في العمل؛ وتنتظر فروع الإنتاج الجديدة حتى يُتاح الوصول إلى المركز.",
  leavingBanner: (names: string) => `بعد تخفيض الخطة ستصبح ${names} فروع تطوير.`,
  upsell: (feature: string) => `${feature} متاحة في خطتي Pro وBusiness.`,
  upsellOne: (feature: string) => `${feature} متاح في خطتي Pro وBusiness.`,
};

export default { en, ar };
