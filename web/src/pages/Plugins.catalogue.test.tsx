import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { renderToStaticMarkup } from "react-dom/server";
import { MemoryRouter } from "react-router";
import { describe, expect, it, vi } from "vitest";
import type { CatalogPlugin } from "@/api/types";

// the words in the language the test chooses
const language = vi.hoisted(() => ({ current: "en" as "en" | "ar" }));
vi.mock("@/i18n", () => ({
  useT: (dict: Record<string, unknown>) => dict[language.current],
  words: (dict: Record<string, unknown>) => dict[language.current],
  useLocale: () => language.current,
  getLocale: () => language.current,
}));
vi.mock("@/lib/format", async (importOriginal) => ({
  ...(await importOriginal<object>()),
  ago: () => "2 hours ago",
  day: () => "1 Dec",
  money: (cents: number) => `$${cents / 100}`,
  number: (n: number) => String(n),
  dateTime: () => "",
  fullDateTime: () => "",
}));

const feed = vi.hoisted(() => ({
  enabled: true,
  pending: false,
  error: null as Error | null,
  plugins: [] as unknown[],
  categories: [] as { type: string; count: number }[],
  recommended: [] as unknown[],
  lastQuery: "",
}));
vi.mock("@/api/queries", async (importOriginal) => ({
  ...(await importOriginal<object>()),
  useMarketplace: () => ({ data: { enabled: feed.enabled } }),
  useCatalog: (query: string) => {
    feed.lastQuery = query;
    return { data: feed.pending ? undefined : feed.plugins, error: feed.error, isPending: feed.pending };
  },
  useCategories: () => ({ data: feed.categories }),
  useRecommendations: () => ({ data: feed.recommended }),
}));
vi.mock("@/components/Shell", () => ({
  Page: ({ children }: { children: unknown }) => children,
  PageHead: () => null,
  useCan: () => () => true,
}));
vi.mock("@/components/Session", () => ({ useCan: () => () => true, useMe: () => ({ role: "admin" }) }));

import { PluginWorkProvider } from "@/components/PluginWork";
import dict from "@/i18n/plugins";
import { Catalogue, catalogueEmpty, catalogueQuery } from "./Plugins";

const official = { name: "Sudoo.sh", slug: "sudoo", verified: true, official: true };
const plain = { name: "Sample Works", slug: "sample-works", verified: false, official: false };
const plugin = (id: string, name: string, tier: "free" | "paid", extra: Partial<CatalogPlugin> = {}): CatalogPlugin =>
  ({
    id,
    name,
    description: `${name} for the tests.`,
    type: "mailer",
    tier,
    tags: [],
    icon_url: null,
    homepage: null,
    source_url: null,
    featured: false,
    price_cents: tier === "paid" ? 900 : null,
    currency: "usd",
    requires: [],
    avg_rating: 4.5,
    rating_count: 3,
    install_count: 12,
    created_at: "2026-01-01T00:00:00Z",
    updated_at: "2026-01-01T00:00:00Z",
    publisher: official,
    countries: [],
    languages: [],
    odoo_versions: [],
    local: null,
    plans: [],
    latest_version: null,
    compatible_version: null,
    installed_version: null,
    license: null,
    action: tier === "free" ? "install" : "buy",
    ...extra,
  }) as CatalogPlugin;

function render(locale: "en" | "ar" = "en") {
  language.current = locale;
  return renderToStaticMarkup(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter>
        <PluginWorkProvider>
          <Catalogue installed={[]} />
        </PluginWorkProvider>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}
function reset() {
  Object.assign(feed, {
    enabled: true,
    pending: false,
    error: null,
    plugins: [],
    categories: [],
    recommended: [],
    lastQuery: "",
  });
}

describe("the marketplace tab", () => {
  it("says the marketplace is empty when nothing is searched and nothing is listed", () => {
    reset();
    const html = render();
    expect(html).toContain(dict.en.catalogue.emptyMarketplace);
    expect(html).toContain(dict.en.catalogue.emptyMarketplaceText);
    expect(html).not.toContain(dict.en.catalogue.noneFound);
    expect(html).not.toContain("Try another word");
  });

  it("says it in Arabic too", () => {
    reset();
    const html = render("ar");
    expect(html).toContain(dict.ar.catalogue.emptyMarketplace);
    expect(html).not.toContain(dict.ar.catalogue.noneFound);
  });

  it("shows an announced plugin without a price, installs or a rating, in the reader's language", () => {
    reset();
    const announced = plugin("com.sample.helper", "Sample helper", "free", {
      tier: null,
      action: "coming_soon",
      install_count: 0,
      rating_count: 0,
      name_ar: "مساعد تجريبي",
      description_ar: "نص تجريبي بالعربية.",
    });
    feed.plugins = [announced];
    const html = render();
    expect(html).toContain("Sample helper");
    expect(html).toContain(dict.en.actionTags.coming_soon);
    const card = html.slice(html.indexOf("pc-foot"));
    expect(card).not.toContain(dict.en.price.free);
    expect(card).not.toContain(dict.en.price.paid);
    expect(card).not.toContain("installs");
    const arabic = render("ar");
    expect(arabic).toContain("مساعد تجريبي");
    expect(arabic).toContain("نص تجريبي بالعربية.");
    expect(arabic).toContain(dict.ar.actionTags.coming_soon!);
  });

  it("asks for another word only when a search or a filter found nothing", () => {
    expect(catalogueEmpty(dict.en.catalogue, true).title).toBe("No plugins in the marketplace yet");
    expect(catalogueEmpty(dict.en.catalogue, false)).toEqual({
      title: "No plugins found",
      text: "Try another word or category.",
    });
    expect(catalogueEmpty(dict.ar.catalogue, true).title).toBe(dict.ar.catalogue.emptyMarketplace);
    expect(catalogueEmpty(dict.ar.catalogue, false).text).toBe(dict.ar.catalogue.noneFoundText);
  });

  it("lists real entries with their publisher badge, price and categories", () => {
    reset();
    feed.plugins = [
      plugin("com.sudoo.mailer", "Sample mailer", "free"),
      plugin("com.sampleworks.pro", "Pro backups", "paid", {
        type: "backup",
        publisher: plain,
        plans: [
          {
            id: "p1",
            kind: "monthly",
            price_cents: 900,
            currency: "usd",
            period_days: null,
            interval: "month",
            perpetual: false,
            monthly_equivalent_cents: 900,
            savings_percent: null,
          },
        ],
      }),
      plugin("com.sampleworks.nolist", "Unpriced tool", "paid"),
    ];
    feed.categories = [
      { type: "mailer", count: 1 },
      { type: "backup", count: 1 },
    ];
    const html = render();
    expect(html).toContain("Sample mailer");
    expect(html).toContain("Pro backups");
    expect(html).toContain("Sudoo.sh");
    expect(html).toContain("Sample Works");
    expect(html).toContain(dict.en.price.free);
    expect(html).toContain(dict.en.price.perMonth("$9")); // the cheapest plan, without ".00"
    expect(html).toContain(`>${dict.en.price.paid}<`); // a paid plugin with no plan listed says only "Paid"
    // a card is not a button that holds a button: its name opens it, and its action is a button of its own
    expect(html).not.toMatch(/<button(?:(?!<\/button>)[^])*<button/);
    expect(html).toContain('aria-label="Install: Sample mailer"');
    expect(html).toContain('aria-label="Buy: Pro backups"');
    expect(html).toContain(dict.en.catalogue.allCategories);
    expect(html).toContain(`${dict.en.types.backup} (1)`);
    expect(html).not.toContain(dict.en.catalogue.emptyMarketplace);
  });

  it("offers the free and paid filter and the sort order", () => {
    reset();
    const html = render();
    expect(html).toContain(dict.en.catalogue.all);
    expect(html).toContain(dict.en.price.free);
    expect(html).toContain(dict.en.price.paid);
    expect(html).toContain(dict.en.catalogue.sort.trusted);
    expect(html).toContain(dict.en.catalogue.sort.popular);
    expect(feed.lastQuery).toBe("sort=trusted&limit=60");
  });

  it("shows suggestions only while browsing, and the reason for each", () => {
    reset();
    const pick = plugin("com.sudoo.mailer", "Sample mailer", "free");
    feed.recommended = [{ plugin: pick, score: 0.9, reasons: ["Popular with Odoo integrators"] }];
    feed.plugins = [pick]; // a small store: the list below shows it already
    expect(render()).not.toContain(dict.en.catalogue.recommended);
    feed.plugins = [pick, ...Array.from({ length: 9 }, (_, i) => plugin(`com.sample.p${i}`, `Sample ${i}`, "free"))];
    const html = render();
    expect(html).toContain(dict.en.catalogue.recommended);
    expect(html).toContain("Popular with Odoo integrators");
  });

  it("shows a placeholder while loading and the error when the hub does not answer", () => {
    reset();
    feed.pending = true;
    const loading = render();
    expect(loading).toContain("skeleton");
    expect(loading).not.toContain(dict.en.catalogue.emptyMarketplace);
    reset();
    feed.error = new Error("The marketplace did not answer.");
    const failed = render();
    expect(failed).toContain("The marketplace did not answer.");
    expect(failed).not.toContain(dict.en.catalogue.emptyMarketplace);
  });

  it("shows nothing while the marketplace is switched off", () => {
    reset();
    feed.enabled = false;
    expect(render()).not.toContain("toolbar");
  });
});

describe("the catalogue request", () => {
  it("sends only what was typed or chosen", () => {
    const base = { q: "", type: "", tier: "" as const, sort: "trusted" };
    expect(catalogueQuery(base)).toBe("sort=trusted&limit=60");
    expect(catalogueQuery({ ...base, q: "mail" })).toBe("sort=trusted&limit=60&q=mail");
    expect(catalogueQuery({ ...base, type: "backup", tier: "paid", sort: "popular" })).toBe(
      "sort=popular&limit=60&type=backup&tier=paid",
    );
  });

  it("encodes a word that is not plain text", () => {
    const query = catalogueQuery({ q: "مرسل & more", type: "", tier: "", sort: "name" });
    expect(new URLSearchParams(query).get("q")).toBe("مرسل & more");
    expect(query).not.toContain(" ");
  });
});
