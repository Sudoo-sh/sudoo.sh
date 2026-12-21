import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

const locale = { current: "en" as "en" | "ar" };
vi.mock("@/i18n", () => ({ useT: (words: Record<string, unknown>) => words[locale.current] }));

import { DockerNetworkingNotice } from "./DockerNetworkingNotice";

describe("DockerNetworkingNotice", () => {
  it("explains reported defaults and disabled live restore, with a left-to-right command", () => {
    const html = renderToStaticMarkup(
      <DockerNetworkingNotice networking={{ address_pools: "built_in", live_restore: false }} />,
    );
    expect(html).toContain("built-in address pools");
    expect(html).toContain("live restore is off");
    expect(html).toContain('<code dir="ltr">sudo sudoo-install docker defaults</code>');
  });

  it("does not treat missing data as proof of defaults", () => {
    const html = renderToStaticMarkup(
      <DockerNetworkingNotice networking={{ address_pools: "not_reported", live_restore: null }} />,
    );
    expect(html).toContain("did not report");
    expect(html).not.toContain("live restore is off");
    expect(renderToStaticMarkup(<DockerNetworkingNotice />)).toBe("");
    expect(
      renderToStaticMarkup(<DockerNetworkingNotice networking={{ address_pools: "custom", live_restore: true }} />),
    ).toBe("");
  });

  it("renders the same warning in Arabic", () => {
    locale.current = "ar";
    const html = renderToStaticMarkup(
      <DockerNetworkingNotice networking={{ address_pools: "built_in", live_restore: false }} />,
    );
    expect(html).toContain("شبكات Docker");
    expect(html).toContain("ميزة إبقاء الحاويات قيد التشغيل معطّلة");
    expect(html).toContain("sudo sudoo-install docker defaults");
  });
});
