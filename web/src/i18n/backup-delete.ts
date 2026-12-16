/** Deleting a backup or an off-site copy by hand: why it is kept (the newest of its instance, or too new), and the
 *  question asked before a production one is deleted. */
import { ltr } from "./plural.ts";

const en = {
  keptTitle: "This backup is kept",
  keptCopyTitle: "This copy is kept",
  newest: (instance: string) =>
    `This is the newest backup of ${instance}. It cannot be deleted by hand, so ${instance} always has one to restore. It can be deleted once a newer backup exists.`,
  newestCopy: (instance: string) =>
    `This is the newest off-site copy of ${instance}. It cannot be deleted by hand, so ${instance} always has one to restore. It can be deleted once a newer copy exists.`,
  tooNew: (hours: number, when: string) =>
    `This backup is younger than ${hours} hours, so it cannot be deleted yet. It can be deleted from ${when}. An administrator sets this in Settings, Backups.`,
  close: "Close",
  productionTitle: "Delete a production backup?",
  productionCopyTitle: "Delete a production off-site copy?",
  productionText: (file: string, instance: string) =>
    `${file} is a backup of the production instance ${instance}. Deleting it cannot be undone. Next, confirm it's you.`,
};

const ar: typeof en = {
  keptTitle: "هذه النسخة الاحتياطية محفوظة",
  keptCopyTitle: "هذه النسخة محفوظة",
  newest: (instance) =>
    `هذه أحدث نسخة احتياطية من ${ltr(instance)}. لا يمكن حذفها يدويًا، حتى تبقى لدى ${ltr(instance)} دائمًا نسخة للاستعادة. يمكن حذفها عند وجود نسخة أحدث.`,
  newestCopy: (instance) =>
    `هذه أحدث نسخة خارجية من ${ltr(instance)}. لا يمكن حذفها يدويًا، حتى تبقى لدى ${ltr(instance)} دائمًا نسخة للاستعادة. يمكن حذفها عند وجود نسخة أحدث.`,
  tooNew: (hours, when) =>
    `عمر هذه النسخة الاحتياطية أقل من ${hours} ساعة، لذلك لا يمكن حذفها الآن. يمكن حذفها ابتداءً من ${when}. يحدد المسؤول ذلك في الإعدادات، النسخ الاحتياطية.`,
  close: "إغلاق",
  productionTitle: "حذف نسخة احتياطية من الإنتاج؟",
  productionCopyTitle: "حذف نسخة خارجية من الإنتاج؟",
  productionText: (file, instance) =>
    `${ltr(file)} نسخة احتياطية من بيئة الإنتاج ${ltr(instance)}. لا يمكن التراجع عن الحذف. بعد ذلك، أكّد هويتك.`,
};

export default { en, ar };
