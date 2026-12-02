// The languages Odoo offers, and the countries and currencies of the world, with their names in the language shown:
// what the starter data editor's pickers list. Names come from the browser (Intl.DisplayNames), so nothing is
// translated by hand; the codes are what Odoo stores (res.lang's code, res.country's ISO code, res.currency's ISO code).

/** The languages Odoo ships (base/data/res.lang.csv): their codes as Odoo writes them. */
export const ODOO_LANGUAGES = [
  "am_ET", "ar_001", "ar_SY", "az_AZ", "be_BY", "bg_BG", "bn_IN", "bs_BA", "ca_ES", "cs_CZ", "da_DK", "de_CH",
  "de_DE", "el_GR", "en_AU", "en_CA", "en_GB", "en_IN", "en_NZ", "en_US", "es_419", "es_AR", "es_BO", "es_CL",
  "es_CO", "es_CR", "es_DO", "es_EC", "es_ES", "es_GT", "es_MX", "es_PA", "es_PE", "es_PY", "es_UY", "es_VE",
  "et_EE", "eu_ES", "fa_IR", "fi_FI", "fr_BE", "fr_CA", "fr_CH", "fr_FR", "gl_ES", "gu_IN", "he_IL", "hi_IN",
  "hr_HR", "hu_HU", "id_ID", "it_IT", "ja_JP", "ka_GE", "kab_DZ", "km_KH", "ko_KP", "ko_KR", "lb_LU", "lo_LA",
  "lt_LT", "lv_LV", "mk_MK", "ml_IN", "mn_MN", "ms_MY", "my_MM", "nb_NO", "nl_BE", "nl_NL", "pl_PL", "pt_AO",
  "pt_BR", "pt_PT", "ro_RO", "ru_RU", "sk_SK", "sl_SI", "sq_AL", "sr@latin", "sr_RS", "sv_SE", "sw", "te_IN",
  "th_TH", "tl_PH", "tr_TR", "uk_UA", "ur_PK", "vi_VN", "zh_CN", "zh_HK", "zh_TW",
]; // prettier-ignore

export interface Choice {
  value: string;
  label: string;
}

function names(locale: string, type: Intl.DisplayNamesType): Intl.DisplayNames | null {
  try {
    return new Intl.DisplayNames([locale], { type, fallback: "none" });
  } catch {
    return null;
  }
}

/** "Arabic (ar_001)": a language's name in `locale`, with Odoo's code. */
export function languages(locale: string): Choice[] {
  const found = names(locale, "language");
  return ODOO_LANGUAGES.map((code) => {
    // "ar_001" is Odoo's Arabic: named as the language itself, not "Modern Standard Arabic"
    const tag = code.endsWith("_001") ? code.slice(0, -4) : code.replace("@latin", "-Latn").replace("_", "-");
    let name: string | undefined;
    try {
      name = found?.of(tag);
    } catch {
      name = undefined;
    }
    return { value: code, label: `${name ?? code} (${code})` };
  }).sort((a, b) => a.label.localeCompare(b.label, locale));
}

/** Codes that are no country: private use, unknown, and groups (the EU, the eurozone, the UN). */
const NOT_COUNTRIES = /^(AA|ZZ|Q[M-Z]|X[A-JL-Z]|EU|EZ|UN)$/;

/** Every country the browser knows, "Saudi Arabia (SA)". */
export function countries(locale: string): Choice[] {
  const found = names(locale, "region");
  const out: Choice[] = [];
  const seen = new Set<string>();
  for (let a = 65; a <= 90; a++)
    for (let b = 65; b <= 90; b++) {
      const code = String.fromCharCode(a, b);
      if (NOT_COUNTRIES.test(code)) continue;
      let name: string | undefined;
      try {
        name = found?.of(code);
      } catch {
        name = undefined;
      }
      // a former code (ZR for CD) has the same name as today's: the first, current one is kept
      if (name && name !== code && !seen.has(name)) {
        seen.add(name);
        out.push({ value: code, label: `${name} (${code})` });
      }
    }
  return out.sort((a, b) => a.label.localeCompare(b.label, locale));
}

/** Every currency the browser knows, "Saudi Riyal (SAR)". */
export function currencies(locale: string): Choice[] {
  const found = names(locale, "currency");
  let codes: string[] = [];
  try {
    codes = Intl.supportedValuesOf("currency");
  } catch {
    codes = ["EUR", "USD", "SAR", "AED", "EGP", "GBP"];
  }
  return codes
    .map((code) => {
      let name: string | undefined;
      try {
        name = found?.of(code);
      } catch {
        name = undefined;
      }
      return { value: code, label: `${name ?? code} (${code})` };
    })
    .sort((a, b) => a.label.localeCompare(b.label, locale));
}
