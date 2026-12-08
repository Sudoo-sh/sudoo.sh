/** Typing the instance's name before a dangerous action (components/app/typed-confirm.tsx). */

import type { ReactNode } from "react";

const en = {
  typeName: (name: ReactNode) => ["Type ", name, " to confirm"],
  typeProduction: (word: ReactNode) => ["Type ", word, " as well"],
  why: "This keeps the wrong instance from being changed by mistake.",
};

const ar: typeof en = {
  typeName: (name) => ["اكتب ", name, " للتأكيد"],
  typeProduction: (word) => ["واكتب ", word, " أيضًا"],
  why: "هذا يمنع تغيير بيئة أخرى عن طريق الخطأ.",
};

export default { en, ar };
