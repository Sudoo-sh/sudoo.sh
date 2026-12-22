// The code access check of the create forms (components/CodeAccessCheck.tsx): can the panel read the repository, the
// branch and every submodule's repository. Plain words, without the names of the tools behind them.
import { ltr } from "./plural.ts";

const en = {
  checking: "Checking that the panel can read the code…",
  ok: "The panel can read the repository, the branch and every submodule.",
  title: "The instance cannot be created yet",
  waiting: "Create waits until this is solved.",
  couldNotCheck: "The code access could not be checked now. The creation checks it again first.",
  checkAgain: "Check again",
  openCodeAccess: "Open code access",
  problems: {
    access: (repository: string) => `The panel cannot read the code repository ${repository}.`,
    accessHint: "Give the panel access to it on the Code access page, then check again.",
    branch: (branch: string, repository: string) =>
      `The branch ${branch} does not exist in the code repository ${repository}.`,
    branchHint: "Check the branch name, or push the branch again, then check again.",
    submoduleAccess: (path: string, repository: string) =>
      `The panel cannot read the repository of the submodule ${path} (${repository}).`,
    submoduleAccessHint: (repository: string) =>
      `Give the panel access to ${repository} on the Code access page, then check again.`,
  },
};

const ar: typeof en = {
  checking: "جارٍ التحقق من أن اللوحة تستطيع قراءة الشيفرة…",
  ok: "تستطيع اللوحة قراءة المستودع والفرع وكل الوحدات الفرعية.",
  title: "لا يمكن إنشاء النسخة بعد",
  waiting: "ينتظر زر الإنشاء حتى تُحل هذه المشكلة.",
  couldNotCheck: "تعذّر التحقق من الوصول إلى الشيفرة الآن. يتحقق الإنشاء منه أولًا من جديد.",
  checkAgain: "تحقّق من جديد",
  openCodeAccess: "فتح الوصول إلى الشيفرة",
  problems: {
    access: (repository) => `لا تستطيع اللوحة قراءة مستودع الشيفرة ${ltr(repository)}.`,
    accessHint: "امنح اللوحة صلاحية الوصول إليه من صفحة الوصول إلى الشيفرة، ثم تحقّق من جديد.",
    branch: (branch, repository) => `الفرع ${ltr(branch)} غير موجود في مستودع الشيفرة ${ltr(repository)}.`,
    branchHint: "تحقّق من اسم الفرع، أو ادفع الفرع من جديد، ثم تحقّق من جديد.",
    submoduleAccess: (path, repository) =>
      `لا تستطيع اللوحة قراءة مستودع الوحدة الفرعية ${ltr(path)} (${ltr(repository)}).`,
    submoduleAccessHint: (repository) =>
      `امنح اللوحة صلاحية الوصول إلى ${ltr(repository)} من صفحة الوصول إلى الشيفرة، ثم تحقّق من جديد.`,
  },
};

export default { en, ar };
