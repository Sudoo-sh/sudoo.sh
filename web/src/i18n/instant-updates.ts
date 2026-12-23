/** Whether a repository's push messages arrive, on the Code access page. The steps are in connect-repository.ts. */
import { ltr } from "./plural.ts";

const en = {
  remove: "Remove",
  states: {
    off: "Off",
    waiting: "Waiting for the first message",
    ready: "Connected, no push yet",
    working: "Working",
    missed: "A push was missed",
    failing: "Failing",
  },
  viaApp: "through the GitHub App",
  viaShared: "through the shared webhook",
  lastPush: (when: string, branch: string) => `Last push received ${when} (${ltr(branch)})`,
  noPush: "No push received yet",
  missed: (when: string, branch: string) =>
    `A change of ${ltr(branch)} was found ${when} that no message announced. The repository is checked as often as the others until a message arrives. On GitHub, look at the webhook's Recent Deliveries.`,
  lastRefused: (when: string, why: string) => `Last message refused ${when}: ${why}`,
  reasons: {
    signature: "its signature did not match. The secret on GitHub is not the one shown here last; make a new secret.",
    repository: "it was about another repository. Each repository has its own address and secret.",
    too_large: "it was larger than the limit in Settings.",
    too_old: "it was more than a day old.",
    unreadable: "it could not be read. Choose the content type application/json on GitHub.",
    too_many: "too many messages arrived in one minute.",
    branch_exists: "it said a branch was deleted, but the branch still exists.",
  } as Record<string, string>,
  addressChanged:
    "The panel's address has changed since this was set up, so messages go to the old one. Make a new secret and enter the new address and secret on GitHub.",
  mayChange:
    "This panel's address changes when its tunnel restarts, and the address on GitHub must then be changed by hand. With a fixed address (Settings) that is not needed. Pushes are still found by the regular check meanwhile.",
  everyMinutes: (n: string) => `Checked every ${n} min`,
  notDone: "Not changed",
  removed: "Instant updates removed",
  confirmRemove: (repo: string) =>
    `Remove Instant updates for ${ltr(repo)}? Its messages are refused from now on, and new commits are found by the regular check. Delete the webhook on GitHub too.`,
};

const ar: typeof en = {
  remove: "أزل",
  states: {
    off: "متوقفة",
    waiting: "بانتظار أول رسالة",
    ready: "متصلة، ولم يصل دفع بعد",
    working: "تعمل",
    missed: "فاتت رسالة دفع",
    failing: "تتعثّر",
  },
  viaApp: "عبر تطبيق GitHub",
  viaShared: "عبر الـwebhook المشترك",
  lastPush: (when, branch) => `آخر دفع وصل ${when} (${ltr(branch)})`,
  noPush: "لم يصل أي دفع بعد",
  missed: (when, branch) =>
    `عُثر ${when} على تغيير في ${ltr(branch)} لم تعلنه أي رسالة. يُفحص المستودع بوتيرة غيره حتى تصل رسالة. راجع Recent Deliveries في صفحة الـwebhook على GitHub.`,
  lastRefused: (when, why) => `آخر رسالة رُفضت ${when}: ${why}`,
  reasons: {
    signature: "توقيعها غير مطابق. السرّ على GitHub ليس آخر سرّ عُرض هنا؛ أنشئ سرًّا جديدًا.",
    repository: "كانت عن مستودع آخر. لكل مستودع عنوانه وسرّه.",
    too_large: "حجمها أكبر من الحد المضبوط في الإعدادات.",
    too_old: "مضى عليها أكثر من يوم.",
    unreadable: "تعذّرت قراءتها. اختر نوع المحتوى application/json على GitHub.",
    too_many: "وصلت رسائل كثيرة جدًا في دقيقة واحدة.",
    branch_exists: "ذكرت أن فرعًا حُذف، لكنه ما زال موجودًا.",
  },
  addressChanged:
    "تغيّر عنوان اللوحة منذ ضبط هذا المستودع، فتذهب الرسائل إلى العنوان القديم. أنشئ سرًّا جديدًا وأدخل العنوان والسرّ الجديدين على GitHub.",
  mayChange:
    "يتغيّر عنوان هذه اللوحة عند إعادة تشغيل نفقها، وعندها يجب تغيير العنوان على GitHub يدويًا. ولا يلزم ذلك مع عنوان ثابت (الإعدادات). ويظل الفحص الدوري يجد عمليات الدفع في هذه الأثناء.",
  everyMinutes: (n) => `يُفحص كل ${n} د`,
  notDone: "لم يتغيّر شيء",
  removed: "أُزيلت التحديثات الفورية",
  confirmRemove: (repo) =>
    `إزالة التحديثات الفورية لـ${ltr(repo)}؟ تُرفض رسائله من الآن، ويجد الفحص الدوري الإيداعات الجديدة. احذف الـwebhook على GitHub أيضًا.`,
};

export default { en, ar };
