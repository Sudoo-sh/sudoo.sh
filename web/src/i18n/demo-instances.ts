/** The Demos page's tabs: the demo instances (made for booked demos) and the booking requests. */

const en = {
  tabs: { label: "Demos", instances: "Demo instances", requests: "Booking requests" },
  lead: "The demo instances made for booked demos, and the requests to book one.",
  columns: { name: "Instance", product: "Product and project", status: "Status", expires: "Ends", open: "Link" },
  forRequest: (who: string) => `for ${who}`,
  status: {
    online: "Running",
    starting: "Starting",
    busy: "Working",
    creating: "Being created",
    paused: "Sleeping (paused)",
    switched_off: "Switched off",
    stopped: "Stopped",
    unknown: "Unknown",
    unreachable: "Unreachable",
  } as Record<string, string>,
  wakes: "Wakes up on the next visit",
  ended: "Ended, waiting for deletion",
  never: "Kept until deleted",
  open: "Open",
  openLabel: (name: string) => `Open the demo ${name}`,
  gone: "Deleted",
  none: "No demo instances",
  noneText: "A demo instance is made when a demo is booked for a Product. It shows here with its status and link.",
};

const ar: typeof en = {
  tabs: { label: "العروض التجريبية", instances: "بيئات العروض", requests: "طلبات الحجز" },
  lead: "بيئات العروض التجريبية التي أُنشئت للعروض المحجوزة، وطلبات حجز عرض.",
  columns: { name: "البيئة", product: "المنتج والمشروع", status: "الحالة", expires: "تنتهي", open: "الرابط" },
  forRequest: (who) => `لـ ${who}`,
  status: {
    online: "تعمل",
    starting: "قيد التشغيل",
    busy: "قيد العمل",
    creating: "قيد الإنشاء",
    paused: "نائمة (متوقفة مؤقتًا)",
    switched_off: "مطفأة",
    stopped: "متوقفة",
    unknown: "غير معروفة",
    unreachable: "يتعذّر الوصول إليها",
  },
  wakes: "تستيقظ عند الزيارة التالية",
  ended: "انتهت مدتها، تنتظر الحذف",
  never: "تبقى حتى تُحذف",
  open: "فتح",
  openLabel: (name) => `فتح العرض ${name}`,
  gone: "محذوفة",
  none: "لا بيئات عروض",
  noneText: "تُنشأ بيئة العرض عند حجز عرض لمنتج. تظهر هنا مع حالتها ورابطها.",
};

export default { en, ar };
