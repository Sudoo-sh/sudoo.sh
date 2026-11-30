/** A project's icon and banner: the card in its settings (components/ProjectPictures.tsx). The icon is "الأيقونة", the
 *  banner "الغلاف". */

const en = {
  title: "Icon and banner",
  text: "Shown on the project's card, at the top of its page and in the search. Without one, a drawn icon (the initials of the name) and a soft banner are used.",
  icon: "Icon",
  iconHelp: "Square, PNG, JPEG or SVG, at most 256 KB, at least 64 x 64.",
  banner: "Banner",
  bannerHelp: "Wide, PNG, JPEG or WebP, at least 1200 x 300, at most 1 MB.",
  upload: "Upload",
  replace: "Replace",
  remove: "Use the drawn one",
  uploaded: "Picture saved.",
  removed: "Back to the drawn picture.",
  notSaved: "The picture was not saved.",
  tooBig: (kind: string, kb: number) => `The ${kind} may be at most ${kb} KB.`,
  wrongType: "Choose a PNG, JPEG, SVG or WebP file.",
};

const ar: typeof en = {
  title: "الأيقونة والغلاف",
  text: "تظهر على بطاقة المشروع وفي أعلى صفحته وفي البحث. وإن لم تُرفع صورة، تُرسم أيقونة من الحروف الأولى من الاسم وغلاف هادئ.",
  icon: "الأيقونة",
  iconHelp: "مربعة، بصيغة PNG أو JPEG أو SVG، حتى 256 كيلوبايت، وبحجم 64 × 64 على الأقل.",
  banner: "الغلاف",
  bannerHelp: "عريض، بصيغة PNG أو JPEG أو WebP، بحجم 1200 × 300 على الأقل، حتى 1 ميغابايت.",
  upload: "رفع",
  replace: "استبدال",
  remove: "استخدام المرسومة",
  uploaded: "حُفظت الصورة.",
  removed: "عادت الصورة المرسومة.",
  notSaved: "لم تُحفظ الصورة.",
  tooBig: (kind: string, kb: number) => `يجب ألا يتجاوز ${kind} ${kb} كيلوبايت.`,
  wrongType: "اختر ملف PNG أو JPEG أو SVG أو WebP.",
};

export default { en, ar };
