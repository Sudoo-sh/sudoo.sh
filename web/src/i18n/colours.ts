// Colour plugins: My account (components/Colours.tsx) and the Colours tab of the Plugins page (pages/Colours.tsx).
import { iso } from "./plural.ts";

const en = {
  account: {
    title: "Colours",
    text: "Your administrator has turned on another colouring for this panel. This choice is only for you, on every browser you use.",
    use: (name: string) => `Use “${name}”`,
    hint: "Off: the panel's own colours.",
  },
  page: {
    text: "Another colouring for the whole panel, made from its own accent colour. Text stays readable, logs and status colours stay as they are, and everyone can turn it off for themselves.",
    notAllowed: "Colour plugins are not allowed on this panel. Turn on “Colour plugins” in Settings, General, first.",
    unreachable: "The marketplace is off or could not be reached, so only installed colours are listed.",
    none: "No colours yet",
    noneText: "Colours appear here when the marketplace has them.",
    noPreview: "The preview shows once the colours are installed",
    turnOn: "Turn on",
    turnOff: "Turn off",
    options: "Options",
    open: "See in the marketplace",
    superAdminOnly: "Only a super admin can turn colours on or off.",
    offForYou: "On for this panel, but you turned colours off in My account.",
    status: {
      showing: "On, showing now",
      off: "Off",
      not_allowed: "On, but not allowed in Settings",
      refused: "Cannot be shown",
      behind: "On, other colours show",
    } as Record<string, string>,
  },
  options: {
    title: (name: string) => `${name}: options`,
    dark: "Strength in dark mode, percent",
    light: "Strength in light mode, percent",
    hint: "100 is how the colours were made, 0 leaves the panel's own. From 0 to 150.",
    save: "Save",
    saved: "Options saved",
    notChanged: "The colours were not changed",
  },
};

const ar: typeof en = {
  account: {
    title: "الألوان",
    text: "شغّل المسؤول تلوينًا آخر لهذه اللوحة. هذا الخيار لك وحدك، على كل متصفح تستخدمه.",
    use: (name) => `استخدام «${iso(name)}»`,
    hint: "عند الإيقاف: ألوان اللوحة نفسها.",
  },
  page: {
    text: "تلوين آخر للوحة كلها، مصنوع من لون التمييز فيها. تبقى النصوص مقروءة، وتبقى السجلات وألوان الحالات كما هي، ويستطيع كل شخص إيقافه لنفسه.",
    notAllowed: "إضافات الألوان غير مسموحة في هذه اللوحة. شغّل «إضافات الألوان» من الإعدادات، عام، أولًا.",
    unreachable: "المتجر متوقف أو تعذر الوصول إليه، لذلك تظهر الألوان المثبّتة فقط.",
    none: "لا توجد ألوان بعد",
    noneText: "تظهر الألوان هنا عندما تتوفر في المتجر.",
    noPreview: "تظهر المعاينة بعد تثبيت الألوان",
    turnOn: "تشغيل",
    turnOff: "إيقاف",
    options: "الخيارات",
    open: "عرض في المتجر",
    superAdminOnly: "المسؤول الأعلى وحده يستطيع تشغيل الألوان أو إيقافها.",
    offForYou: "تعمل في هذه اللوحة، لكنك أوقفت الألوان لنفسك من حسابي.",
    status: {
      showing: "تعمل وتظهر الآن",
      off: "متوقفة",
      not_allowed: "تعمل، لكنها غير مسموحة في الإعدادات",
      refused: "لا يمكن عرضها",
      behind: "تعمل، وتظهر ألوان أخرى",
    },
  },
  options: {
    title: (name) => `خيارات ${iso(name)}`,
    dark: "القوة في الوضع الداكن بالنسبة المئوية",
    light: "القوة في الوضع الفاتح بالنسبة المئوية",
    hint: "100 هي القوة التي صُممت بها الألوان، و0 تترك ألوان اللوحة نفسها. من 0 إلى 150.",
    save: "حفظ",
    saved: "حُفظت الخيارات",
    notChanged: "لم تتغير الألوان",
  },
};

export default { en, ar };
