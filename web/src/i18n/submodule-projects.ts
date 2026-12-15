/** Projects allowed as submodules (components/SubmoduleProjects.tsx): the other projects whose repository a project's
 *  code may use as a git submodule. A submodule is "وحدة فرعية", a project "مشروع". */

const en = {
  title: "Projects allowed as submodules",
  text: "A submodule that is the repository of another project of this panel is not downloaded, so nobody gets a project's code through another one. List here the projects this project's code may use as submodules.",
  warning:
    "Everyone who works in this project gets the code of the projects listed here. Adding one needs access to that whole project.",
  none: "None. Only submodules that are not projects of this panel are downloaded.",
  hidden: "A project you do not have access to",
  add: "Add a project",
  edit: "Choose projects",
  remove: "Remove",
  removeLabel: (name: string) => `Remove ${name}`,
  modalTitle: "Projects allowed as submodules",
  modalText:
    "Tick the projects whose repository this project's code uses as a submodule. Only projects you have access to are shown.",
  noOthers: "There is no other project you have access to.",
  save: "Save",
  saved: "Projects allowed as submodules saved",
};

const ar: typeof en = {
  title: "المشاريع المسموح بها كوحدات فرعية",
  text: "لا تُنزَّل الوحدة الفرعية التي تكون مستودع مشروع آخر في هذه اللوحة، حتى لا يحصل أحد على شيفرة مشروع عبر مشروع آخر. اذكر هنا المشاريع التي يجوز لشيفرة هذا المشروع استخدامها كوحدات فرعية.",
  warning:
    "كل من يعمل في هذا المشروع يحصل على شيفرة المشاريع المذكورة هنا. وتحتاج إضافة مشروع إلى صلاحية الوصول إليه كاملًا.",
  none: "لا شيء. تُنزَّل فقط الوحدات الفرعية التي ليست مشاريع في هذه اللوحة.",
  hidden: "مشروع ليس لديك وصول إليه",
  add: "إضافة مشروع",
  edit: "اختيار المشاريع",
  remove: "إزالة",
  removeLabel: (name) => `إزالة ${name}`,
  modalTitle: "المشاريع المسموح بها كوحدات فرعية",
  modalText: "حدّد المشاريع التي تستخدم شيفرة هذا المشروع مستودعها كوحدة فرعية. تظهر فقط المشاريع التي لديك وصول إليها.",
  noOthers: "لا يوجد مشروع آخر لديك وصول إليه.",
  save: "حفظ",
  saved: "حُفظت المشاريع المسموح بها كوحدات فرعية",
};

export default { en, ar };
