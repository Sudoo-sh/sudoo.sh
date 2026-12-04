import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

import type { ClientAccess } from "@/api/types";

const lang = { current: "en" as "en" | "ar" };

vi.mock("@/i18n", async () => {
  const clients = (await import("@/i18n/clients")).default;
  const pick = () => clients[lang.current];
  return { useT: pick, words: pick };
});
vi.mock("./Session", () => ({ useCan: () => true, useMe: () => ({ name: "x", role: "admin" }) }));

import { ClientTag } from "./ClientAccess";

const base: ClientAccess = {
  state: "closed",
  until: null,
  scope: "branch",
  changed_by: "cp-client",
  changed_at: null,
  emergency_allowed: true,
  clients: 1,
  locked: null,
};

describe("ClientTag (the badge of a branch closed or locked by its client)", () => {
  it("shows a text badge for a lock, with its reason on hover and for screen readers, and can take focus", () => {
    const html = renderToStaticMarkup(
      <ClientTag
        access={{ ...base, locked: { by: "cp-client", at: null, reason: "Invoice unpaid", scope: "branch" } }}
      />,
    );
    expect(html).toContain("Locked by client");
    expect(html).toContain("Reason: Invoice unpaid");
    expect(html).toContain('tabindex="0"');
    expect(html).toContain('aria-label="Locked by client: Invoice unpaid"');
  });

  it("says the reason of a closure and has an Arabic badge", () => {
    const closed = renderToStaticMarkup(<ClientTag access={{ ...base, reason: "Paused until June" }} />);
    expect(closed).toContain("Closed by client");
    expect(closed).toContain("Reason: Paused until June");
    lang.current = "ar";
    const locked = renderToStaticMarkup(
      <ClientTag access={{ ...base, locked: { by: "c", at: null, reason: "سبب", scope: "branch" } }} />,
    );
    expect(locked).toContain("أقفله العميل");
    expect(locked).toContain("السبب: سبب");
    lang.current = "en";
  });

  it("shows nothing for an open branch", () => {
    expect(renderToStaticMarkup(<ClientTag access={{ ...base, state: "open" }} />)).toBe("");
  });
});
