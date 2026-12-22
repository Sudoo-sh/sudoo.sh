/** An instance whose branch was deleted from the repository (pages/Instance.tsx, also inside a project's branch
 *  pane): what that means, and what can be done with the instance (components/DeletedBranch.tsx). */

const en = {
  title: "Deleted from the repository",
  text: "This branch no longer exists in the repository, so this instance gets no new code. Keep a copy of its data before you switch it off or delete it.",
  production: "This is a production instance: it is never switched off or deleted because its branch is gone.",
  archivedTitle: "Backed up and switched off",
  archivedText: (when: string) =>
    `The project backed this instance up and switched it off ${when}, because its branch was deleted. Start it again whenever you need it.`,
  download: "Download the backup",
  openBackups: "See the backups",
  backUp: "Back up and download",
  backingUp: "Backing up…",
  ready: "The backup is ready",
  switchOff: "Switch off",
  delete: "Delete instance",
};

const ar: typeof en = {
  title: "حُذف من المستودع",
  text: "لم يعد هذا الفرع موجودًا في المستودع، فلا تصل هذه البيئة أي شيفرة جديدة. احتفظ بنسخة من بياناتها قبل أن توقفها أو تحذفها.",
  production: "هذه بيئة إنتاج: لا تُوقف ولا تُحذف أبدًا لأن فرعها حُذف.",
  archivedTitle: "نُسخت احتياطيًا وأُوقفت",
  archivedText: (when) =>
    `نسخ المشروع هذه البيئة احتياطيًا وأوقفها ${when}، لأن فرعها حُذف. شغّلها من جديد متى احتجت إليها.`,
  download: "نزّل النسخة الاحتياطية",
  openBackups: "اعرض النسخ الاحتياطية",
  backUp: "انسخ احتياطيًا ونزّل",
  backingUp: "جارٍ النسخ الاحتياطي…",
  ready: "النسخة الاحتياطية جاهزة",
  switchOff: "أوقف",
  delete: "احذف البيئة",
};

export default { en, ar };
