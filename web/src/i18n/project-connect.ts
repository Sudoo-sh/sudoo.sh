/** Connecting a repository to a plain project (the button of the project's page). "Repository" is "مستودع". */

const en = {
  button: "Connect a repository",
  help: "How connecting works",
  title: "Connect a repository",
  text: "This project has no repository. Give it one from GitHub and it becomes that repository's project.",
  keeps:
    "Its instances keep running plain Odoo, as they are. New instances and branches of the project come from the repository. Nothing is deleted.",
  repository: "Repository",
  hint: "An address such as https://github.com/company/repository, or company/repository. A repository that has a project already cannot be used.",
  connect: "Connect",
  connected: "Repository connected",
  notConnected: "The repository was not connected",
  cancel: "Cancel",
  plainInstances: "Plain Odoo instances",
  /** of a project that runs something else than Odoo */
  instances: "Instances",
  none: "No instances yet",
  noneText: "The instances of this project are listed here, with their stage, state and address.",
  newInstance: "New instance",
  open: "Open",
  ended: "Its lifetime ended",
  openLabel: (name: string) => `Open ${name}`,
  noRepository: "This project has no repository.",
};

const ar: typeof en = {
  button: "ربط مستودع",
  help: "كيف يعمل الربط",
  title: "ربط مستودع",
  text: "هذا المشروع بلا مستودع. أعطه مستودعًا من GitHub فيصير مشروع ذلك المستودع.",
  keeps: "تبقى بيئاته تعمل بأودو عادي كما هي. وتأتي البيئات والفروع الجديدة للمشروع من المستودع. لا يُحذف شيء.",
  repository: "المستودع",
  hint: "عنوان مثل https://github.com/company/repository أو company/repository. المستودع الذي له مشروع لا يصلح.",
  connect: "ربط",
  connected: "رُبط المستودع",
  notConnected: "لم يُربط المستودع",
  cancel: "إلغاء",
  plainInstances: "بيئات أودو عادي",
  instances: "البيئات",
  none: "لا بيئات بعد",
  noneText: "تُعرض هنا بيئات هذا المشروع مع مرحلة كل منها وحالتها وعنوانها.",
  newInstance: "بيئة جديدة",
  open: "فتح",
  ended: "انتهى عمرها",
  openLabel: (name) => `فتح ${name}`,
  noRepository: "هذا المشروع بلا مستودع.",
};

export default { en, ar };
