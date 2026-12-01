/** Settings › Addresses and domains: the guided switch from the quick tunnel to your own domain (Task 101).
 *  "Tunnel" is "نفق", "connector" "موصل", "domain" "نطاق". */
import { countIn } from "./plural.ts";

const en = {
  title: "Move to your own domain",
  text: "Stable addresses on your domain through a Cloudflare Tunnel, instead of random quick-tunnel addresses. Nothing the people use changes until you confirm.",
  help: "You need a free Cloudflare account with your domain's DNS on Cloudflare. Create the tunnel in the Cloudflare dashboard, save its token and your domain above, then start here. Your instances keep running through every step.",
  steps: {
    save: "Save the tunnel token and your domain",
    start: "Start the new connector",
    check: "Open the new addresses and check them",
    confirm: "Confirm: the old connectors are removed",
  },
  state: {
    idle: "Not started",
    started: "New connector running next to the old ones",
    confirmed: "Confirmed: restart the panel to finish",
  },
  needToken: "Save the tunnel token first.",
  needDomain: "Save your domain first, for example sudoo.cloud.",
  panel: "Panel",
  columns: { name: "Name", old: "Old address", next: "New address" },
  none: "No instances yet.",
  oldConnectors: (count: number) =>
    count === 1 ? "1 old connector stays until you confirm." : `${count} old connectors stay until you confirm.`,
  start: "Start",
  back: "Back",
  confirm: "Confirm and remove the old connectors",
  cancel: "Cancel and keep the old ones",
  confirmTitle: "Remove the old connectors?",
  confirmText:
    "The panel saves the new address mode and removes the old quick-tunnel connectors. Their random addresses stop working. Instances are not stopped. Restart the panel afterwards to apply the change.",
  started: "The new connector is running.",
  confirmed: "Saved. Restart the panel to apply it.",
  cancelled: "Cancelled. The old connectors were not touched.",
  failed: "Not done.",
  dashboardNote:
    "Add the two public hostnames in Cloudflare before you check the new addresses (see Public addresses in the admin guide).",
};

const ar: typeof en = {
  title: "الانتقال إلى نطاقك الخاص",
  text: "عناوين ثابتة على نطاقك عبر نفق Cloudflare بدل عناوين النفق السريع العشوائية. لا يتغير شيء مما يستخدمه الناس حتى تؤكد.",
  help: "تحتاج حساب Cloudflare مجانيًا وسجلات DNS لنطاقك عليه. أنشئ النفق في لوحة Cloudflare، واحفظ رمزه ونطاقك أعلاه، ثم ابدأ من هنا. تبقى بيئاتك تعمل في كل الخطوات.",
  steps: {
    save: "احفظ رمز النفق ونطاقك",
    start: "شغّل الموصل الجديد",
    check: "افتح العناوين الجديدة وتحقق منها",
    confirm: "أكّد: تُحذف الموصلات القديمة",
  },
  state: {
    idle: "لم يبدأ",
    started: "الموصل الجديد يعمل بجانب القديمة",
    confirmed: "تم التأكيد: أعد تشغيل اللوحة لإكماله",
  },
  needToken: "احفظ رمز النفق أولًا.",
  needDomain: "احفظ نطاقك أولًا، مثل sudoo.cloud.",
  panel: "اللوحة",
  columns: { name: "الاسم", old: "العنوان القديم", next: "العنوان الجديد" },
  none: "لا توجد بيئات بعد.",
  oldConnectors: (count: number) =>
    countIn("ar", count, {
      one: "يبقى موصل قديم واحد حتى تؤكد.",
      two: "يبقى موصلان قديمان حتى تؤكد.",
      few: "تبقى # موصلات قديمة حتى تؤكد.",
      many: "يبقى # موصلًا قديمًا حتى تؤكد.",
      other: "يبقى # موصل قديم حتى تؤكد.",
    }),
  start: "ابدأ",
  back: "رجوع",
  confirm: "أكّد واحذف الموصلات القديمة",
  cancel: "ألغِ وأبقِ القديمة",
  confirmTitle: "حذف الموصلات القديمة؟",
  confirmText:
    "تحفظ اللوحة نمط العناوين الجديد وتحذف موصلات النفق السريع القديمة. تتوقف عناوينها العشوائية. لا تتوقف البيئات. أعد تشغيل اللوحة بعد ذلك لتطبيق التغيير.",
  started: "الموصل الجديد يعمل.",
  confirmed: "تم الحفظ. أعد تشغيل اللوحة لتطبيقه.",
  cancelled: "تم الإلغاء. لم تُمس الموصلات القديمة.",
  failed: "لم يتم.",
  dashboardNote:
    "أضف اسمي المضيف العامين في Cloudflare قبل أن تفحص العناوين الجديدة (راجع «العناوين العامة» في دليل المسؤول).",
};

export default { en, ar };
