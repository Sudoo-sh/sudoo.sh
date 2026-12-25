/** The keep policy of local backups, said in words on the Backups pages (components/KeepPolicy.tsx). */

import type { Period } from "@/lib/keep-policy";

const enPeriod: Record<Period, string> = { daily: "daily", weekly: "weekly", monthly: "monthly" };
const arPeriod: Record<Period, string> = { daily: "يومية", weekly: "أسبوعية", monthly: "شهرية" };

const list = (parts: [Period, number][], names: Record<Period, string>, comma: string) =>
  parts.map(([period, n]) => `${n} ${names[period]}`).join(comma);

const en = {
  title: "Keep policy",
  kept: (parts: [Period, number][]) => `Kept: ${list(parts, enPeriod, ", ")}`,
  keptFor: (who: string, parts: [Period, number][]) => `Kept for ${who}: ${list(parts, enPeriod, ", ")}`,
  production: "production",
  others: "staging and development",
  dailyNote: (day: string) =>
    `Daily backups: the newest of each of the most recent days, weeks (starting on ${day}) and months that have one. A day without a backup does not count.`,
  days: {
    monday: "Monday",
    tuesday: "Tuesday",
    wednesday: "Wednesday",
    thursday: "Thursday",
    friday: "Friday",
    saturday: "Saturday",
    sunday: "Sunday",
  } as Record<string, string>,
  rules: (manual: number, production: number, other: number, odoo = true) =>
    `Manual backups and the backups taken before a deletion follow their own rule: kept ${manual} days. Backups taken before an update${odoo ? ", a repair or an Odoo upgrade" : " or a repair"}, and copies for staging: kept ${production} days for production, ${other} days for the others. The newest good backup of each instance is always kept.`,
  upgradeRule: (days: number) => `Backups taken before an Odoo upgrade: kept ${days} days.`,
  off: "Kept: the latest daily backup of each instance. Nothing else is deleted automatically: backup retention is off.",
  offAdmin: "An administrator can turn on backup retention in Settings to keep daily, weekly and monthly backups.",
};

const ar: typeof en = {
  title: "سياسة الاحتفاظ",
  kept: (parts) => `يُحتفظ بـ: ${list(parts, arPeriod, "، ")}`,
  keptFor: (who, parts) => `يُحتفظ في ${who} بـ: ${list(parts, arPeriod, "، ")}`,
  production: "الإنتاج",
  others: "التجهيز والتطوير",
  dailyNote: (day) =>
    `النسخ اليومية: أحدث نسخة من كل يوم وأسبوع (يبدأ يوم ${day}) وشهر من الأحدث التي فيها نسخة. اليوم الذي لا نسخة فيه لا يُحسب.`,
  days: {
    monday: "الإثنين",
    tuesday: "الثلاثاء",
    wednesday: "الأربعاء",
    thursday: "الخميس",
    friday: "الجمعة",
    saturday: "السبت",
    sunday: "الأحد",
  },
  rules: (manual, production, other, odoo = true) =>
    `للنسخ اليدوية والنسخ المأخوذة قبل الحذف قاعدتها الخاصة: يُحتفظ بها ${manual} يومًا. النسخ المأخوذة قبل تحديث أو إصلاح${odoo ? " أو ترقية أودو" : ""}، ونسخ التجهيز: يُحتفظ بها ${production} يومًا للإنتاج و${other} يومًا لغيره. أحدث نسخة سليمة لكل بيئة تبقى دائمًا.`,
  upgradeRule: (days) => `النسخ المأخوذة قبل ترقية أودو: يُحتفظ بها ${days} يومًا.`,
  off: "يُحتفظ بـ: أحدث نسخة يومية لكل بيئة. لا يُحذف شيء آخر تلقائيًا: الاحتفاظ بالنسخ الاحتياطية متوقف.",
  offAdmin: "يستطيع المسؤول تشغيل الاحتفاظ بالنسخ الاحتياطية من الإعدادات للاحتفاظ بنسخ يومية وأسبوعية وشهرية.",
};

export default { en, ar };
