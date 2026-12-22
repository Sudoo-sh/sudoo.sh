/** Instant updates on the GitHub access page: a repository's own webhook, its secret, and whether its messages arrive. */
import type { ReactNode } from "react";
import { ltr } from "./plural.ts";

const en = {
  title: "Instant updates",
  sub: "a push updates in seconds",
  text: "GitHub can tell this panel about every push at once, so nobody waits for the next check. Set it up once for each repository; it takes about a minute on GitHub, and nothing restarts.",
  none: "No repositories yet",
  noneText: "Repositories with a deploy key or a project are listed here.",
  setUp: "Set up",
  another: "Another repository",
  newSecret: "New secret",
  remove: "Remove",
  page: "Webhooks on GitHub",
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
  repository: "Repository",
  repositoryHint: "https://github.com/owner/repository, or owner/repository",
  addTitle: "Set up Instant updates",
  notDone: "Not changed",
  removed: "Instant updates removed",
  confirmRemove: (repo: string) =>
    `Remove Instant updates for ${ltr(repo)}? Its messages are refused from now on, and new commits are found by the regular check. Delete the webhook on GitHub too.`,
  confirmSecret: (repo: string) =>
    `Make a new secret for ${ltr(repo)}? The present one stops working at once: enter the new one on GitHub right after.`,
  stepsTitle: (repo: string) => `Tell GitHub about this panel: ${ltr(repo)}`,
  stepsText:
    "Anyone with admin rights on this one repository on GitHub can do this. Being an owner of the organisation is not needed.",
  once: "The secret is shown only now. If it is lost, make a new one.",
  address: "Address",
  secret: "Secret",
  open: "Open the page on GitHub",
  steps: (word: (text: string) => ReactNode): ReactNode[][] => [
    ["Open the repository's webhook page on GitHub with the button below."],
    ["Paste the address into ", word("Payload URL"), "."],
    ["Under ", word("Content type"), " choose ", word("application/json"), "."],
    ["Paste the secret into ", word("Secret"), "."],
    ["Leave ", word("Just the push event"), " chosen: it also tells about new and deleted branches."],
    ["Press ", word("Add webhook"), "."],
  ],
  changeSteps: (word: (text: string) => ReactNode): ReactNode[][] => [
    ["Open the repository's webhooks on GitHub with the button below, and press ", word("Edit"), " next to this one."],
    ["Check that ", word("Payload URL"), " is the address above."],
    ["Paste the new secret into ", word("Secret"), " and press ", word("Update webhook"), "."],
  ],
  after: "GitHub sends a first message at once, and the repository's line here then says that it is connected.",
  someoneElse:
    "Does someone else have these rights? Copy the steps and send them. The secret is not in the text: send it to them separately, in a private way.",
  copySteps: "Copy the steps to send",
  stepsCopied: "Steps copied",
  stepsCopiedText: "They do not contain the secret.",
  sendTitle: (repo: string) =>
    `Tell our Sudoo.sh panel about pushes to ${repo} (needs admin rights on this repository)`,
  sendAddress: (address: string) => `Address: ${address}`,
  sendOpen: (url: string) => `Open ${url}`,
  sendSecret: "The secret comes to you separately.",
};

const ar: typeof en = {
  title: "التحديثات الفورية",
  sub: "يصل الدفع خلال ثوانٍ",
  text: "يستطيع GitHub إخبار هذه اللوحة بكل دفع فور حدوثه، فلا ينتظر أحد الفحص التالي. اضبط ذلك مرة واحدة لكل مستودع؛ يستغرق نحو دقيقة على GitHub، ولا يُعاد تشغيل شيء.",
  none: "لا توجد مستودعات بعد",
  noneText: "تظهر هنا المستودعات التي لها مفتاح نشر أو مشروع.",
  setUp: "اضبط",
  another: "مستودع آخر",
  newSecret: "سرّ جديد",
  remove: "أزل",
  page: "صفحة Webhooks على GitHub",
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
  repository: "المستودع",
  repositoryHint: "https://github.com/owner/repository، أو owner/repository",
  addTitle: "اضبط التحديثات الفورية",
  notDone: "لم يتغيّر شيء",
  removed: "أُزيلت التحديثات الفورية",
  confirmRemove: (repo) =>
    `إزالة التحديثات الفورية لـ${ltr(repo)}؟ تُرفض رسائله من الآن، ويجد الفحص الدوري الإيداعات الجديدة. احذف الـwebhook على GitHub أيضًا.`,
  confirmSecret: (repo) =>
    `إنشاء سرّ جديد لـ${ltr(repo)}؟ يتوقف السرّ الحالي عن العمل فورًا: أدخل الجديد على GitHub بعد ذلك مباشرة.`,
  stepsTitle: (repo) => `أخبر GitHub بهذه اللوحة: ${ltr(repo)}`,
  stepsText: "يستطيع ذلك كل من له صلاحيات الإدارة على هذا المستودع وحده في GitHub، ولا يلزم أن يكون من مالكي المؤسسة.",
  once: "لا يُعرض السرّ إلا الآن. إذا ضاع فأنشئ سرًّا جديدًا.",
  address: "العنوان",
  secret: "السرّ",
  open: "افتح الصفحة على GitHub",
  steps: (word) => [
    ["افتح صفحة الـwebhook للمستودع على GitHub بالزر أدناه."],
    ["ألصق العنوان في ", word("Payload URL"), "."],
    ["في ", word("Content type"), " اختر ", word("application/json"), "."],
    ["ألصق السرّ في ", word("Secret"), "."],
    ["اترك ", word("Just the push event"), " محددًا: فهو يخبر أيضًا بالفروع الجديدة والمحذوفة."],
    ["اضغط ", word("Add webhook"), "."],
  ],
  changeSteps: (word) => [
    ["افتح صفحة Webhooks للمستودع على GitHub بالزر أدناه، واضغط ", word("Edit"), " بجانب هذا الـwebhook."],
    ["تأكد أن ", word("Payload URL"), " هو العنوان المذكور أعلاه."],
    ["ألصق السرّ الجديد في ", word("Secret"), " واضغط ", word("Update webhook"), "."],
  ],
  after: "يرسل GitHub رسالة أولى فورًا، ثم يذكر سطر المستودع هنا أنه متصل.",
  someoneElse:
    "هل يملك شخص آخر هذه الصلاحيات؟ انسخ الخطوات وأرسلها إليه. لا يتضمن النص السرّ: أرسله إليه على حدة بطريقة خاصة.",
  copySteps: "انسخ الخطوات لإرسالها",
  stepsCopied: "نُسخت الخطوات",
  stepsCopiedText: "لا تتضمن السرّ.",
  sendTitle: (repo) => `إخبار لوحة Sudoo.sh بعمليات الدفع إلى ${repo} (يلزم صلاحيات الإدارة على هذا المستودع)`,
  sendAddress: (address) => `العنوان: ${address}`,
  sendOpen: (url) => `افتح ${url}`,
  sendSecret: "يصلك السرّ على حدة.",
};

export default { en, ar };
