import { describe, expect, it } from "vitest";
import {
  cleanName,
  friendlyName,
  hasHiddenCharacters,
  normalName,
  odooSeries,
  repositoryName,
  repositoryShortName,
} from "./naming";

describe("repositoryName", () => {
  it("reads GitHub addresses and owner/repo text as the server does", () => {
    expect(repositoryName("https://github.com/Acme/ERP")).toBe("Acme/ERP");
    expect(repositoryName(" https://github.com/acme/odoo-addons.git ")).toBe("acme/odoo-addons");
    expect(repositoryName("https://github.com/acme/shop/")).toBe("acme/shop");
    expect(repositoryName("git@github.com:OCA/web.git")).toBe("OCA/web");
    expect(repositoryName("acme/erp")).toBe("acme/erp");
  });

  it("refuses what is not a repository", () => {
    for (const text of ["", "acme", "https://gitlab.com/acme/erp", "https://github.com/acme", "acme/../erp", "a/b/c"])
      expect(repositoryName(text)).toBeNull();
  });
});

describe("odooSeries", () => {
  it("reads a version's series as the server does", () => {
    expect(odooSeries("18.0")).toBe("18.0");
    expect(odooSeries("17.0+e")).toBe("17.0");
    expect(odooSeries("saas~17.1")).toBe("17.1");
    expect(odooSeries("master")).toBeNull();
  });
});

describe("repositoryShortName", () => {
  it("is the repository's own name, or nothing", () => {
    expect(repositoryShortName("https://github.com/OCA/web")).toBe("web");
    expect(repositoryShortName("Acme/ERP")).toBe("ERP");
    expect(repositoryShortName("not a repository")).toBe("");
  });
});

describe("project names", () => {
  it("names a project after its repository in words", () => {
    expect(friendlyName("https://github.com/acme/daet-kall")).toBe("Daet Kall");
    expect(friendlyName("acme/odoo_17.addons")).toBe("Odoo 17 Addons");
    expect(friendlyName("Owner/ERP")).toBe("ERP");
    expect(friendlyName("not a repository")).toBe("");
  });

  it("compares names as the server does: NFKC, any case, spaces collapsed", () => {
    expect(cleanName("  Daet   Kall \t")).toBe("Daet Kall");
    expect(normalName("DAET kall")).toBe(normalName("daet  KALL"));
    expect(normalName("Ｄａｅｔ Ｋａｌｌ")).toBe(normalName("Daet Kall"));
    expect(normalName("ﻣﺸﺮﻭﻉ")).toBe(normalName("مشروع"));
    expect(normalName("Straße")).toBe(normalName("STRASSE"));
    expect(normalName("Daet Kall")).not.toBe(normalName("Daet Kall 2"));
  });
});

describe("hidden characters in names", () => {
  it("finds invisible and direction-changing characters, never Arabic letters", () => {
    for (const hidden of ["\u202e", "\u200b", "\u200f", "\u2066", "\ufeff", "\u061c", "\u0007", "\u2028"])
      expect(hasHiddenCharacters(`Inv${hidden}oice`)).toBe(true);
    expect(hasHiddenCharacters("مشروع المبيعات")).toBe(false);
    expect(hasHiddenCharacters("Café Ｄａｅｔ")).toBe(false);
  });

  it("drops them from a name as the server keeps it", () => {
    expect(cleanName("Inv\u202eoice\u200b Shop\u2066")).toBe("Invoice Shop");
    expect(cleanName("مشروع\u200f المبيعات")).toBe("مشروع المبيعات");
  });
});

describe("strictness", () => {
  it("reads only a whole address", () => {
    for (const text of [
      "see https://github.com/acme/erp",
      "https://github.com/acme/erp x",
      "https://github.com/ac me/erp",
    ])
      expect(repositoryName(text)).toBeNull();
    expect(odooSeries("v17.0")).toBeNull();
    expect(odooSeries(" 17.10 ")).toBe("17.10");
  });

  it("gives the compared form itself", () => {
    expect(normalName("Daet  KALL")).toBe("daet kall");
    expect(normalName("Straße")).toBe("strasse");
    expect(normalName("ΟΔΟΣ")).toBe("οδοσ"); // the final sigma is compared as σ, like Python's casefold()
    expect(friendlyName("acme/_web")).toBe("Web");
  });
});
