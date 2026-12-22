/** The field that asks for a repository, and the list of the connected ones below it. */
import { ltr } from "./plural.ts";

const en = {
  label: "Connected repositories",
  private: "private",
  by: {
    "github-app": "Connected with GitHub",
    "deploy-key": "Connected with a deploy key",
    public: "Public repository",
  },
  notYet: "Not connected yet",
  usedBy: (project: string) => `used by ${project}`,
  status: { unfinished: "Not finished", attention: "Needs attention" },
  another: "Connect another repository",
  first: "Connect a repository",
  none: "No repository is connected yet.",
  noMatch: (typed: string) => `No connected repository matches "${typed}".`,
  incomplete: "GitHub has not answered yet. Its other repositories are added when it does.",
  notListed: "Not listed? Choose which repositories GitHub gives the panel:",
};

const ar: typeof en = {
  label: "المستودعات المربوطة",
  private: "خاص",
  by: {
    "github-app": "مربوط عبر GitHub",
    "deploy-key": "مربوط بمفتاح نشر",
    public: "مستودع عام",
  },
  notYet: "لم يُربط بعد",
  usedBy: (project) => `يستخدمه ${project}`,
  status: { unfinished: "لم يكتمل", attention: "يحتاج إلى انتباه" },
  another: "اربط مستودعًا آخر",
  first: "اربط مستودعًا",
  none: "لا يوجد مستودع مربوط بعد.",
  noMatch: (typed) => `لا يطابق أي مستودع مربوط «${ltr(typed)}».`,
  incomplete: "لم يُجب GitHub بعد. تُضاف مستودعاته الأخرى عندما يجيب.",
  notListed: "غير موجود؟ اختر المستودعات التي يعطيها GitHub للوحة:",
};

export default { en, ar };
