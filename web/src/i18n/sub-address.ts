/** A refused sub-addressed e-mail address (SUB_ADDRESS_POLICY=refuse, src/sudoo/sub_address.py): the API's problem
 *  codes in the reader's language. */
import { iso } from "./plural.ts";

const en = {
  sub_address_tag: (base: string) =>
    `This panel does not accept sub-addressed e-mail addresses (with a tag such as name+tag@). Use the address without the tag${base ? `: ${base}` : ""}.`,
  sub_address_shared: "This address reaches the same inbox as an existing account. Use another address.",
};

const ar: typeof en = {
  sub_address_tag: (base) =>
    `لا تقبل هذه اللوحة عناوين البريد الفرعية (التي فيها وسم مثل name+tag@). استخدم العنوان بلا الوسم${base ? `: ${iso(base)}` : ""}.`,
  sub_address_shared: "يصل هذا العنوان إلى صندوق البريد نفسه لحساب موجود. استخدم عنوانًا آخر.",
};

export default { en, ar };
