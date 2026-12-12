const en = {
  title: "Search history",
  enable: "Save recent destinations",
  hint: "Saves the panel pages and projects you open from Search to this account for up to 90 days. Search text is never saved. Turning this off clears the history.",
  clear: "Clear history",
  remove: (name: string) => `Remove ${name} from search history`,
};
const ar: typeof en = {
  title: "سجل البحث",
  enable: "حفظ الوجهات الأخيرة",
  hint: "يحفظ في هذا الحساب صفحات اللوحة والمشاريع التي تفتحها من البحث لمدة تصل إلى 90 يومًا. لا يُحفظ نص البحث. يؤدي إيقاف الخيار إلى مسح السجل.",
  clear: "مسح السجل",
  remove: (name: string) => `إزالة ${name} من سجل البحث`,
};
export default { en, ar };
