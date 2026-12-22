import type { ReactElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { MemoryRouter } from "react-router";
import { describe, expect, it, vi } from "vitest";

const locale = { current: "en" as "en" | "ar" };
vi.mock("@/i18n", () => ({ useT: (words: Record<string, unknown>) => words[locale.current] }));

import { DockerNetworkingNotice } from "./DockerNetworkingNotice";

const render = (node: ReactElement) => renderToStaticMarkup(<MemoryRouter>{node}</MemoryRouter>);

describe("DockerNetworkingNotice", () => {
  it("explains reported defaults and stopped instances on restart in plain words, with the guide instead of a command", () => {
    const html = render(<DockerNetworkingNotice networking={{ address_pools: "built_in", live_restore: false }} />);
    expect(html).toContain("built-in network address ranges");
    expect(html).toContain("a restart can stop them");
    expect(html).toContain('href="/help/docs/ADMIN_GUIDE.md#docker-network-defaults"');
    expect(html.replace(/href="[^"]*"/g, "")).not.toMatch(/docker|container|sudo /i);
  });

  it("does not treat missing data as proof of defaults", () => {
    const html = render(<DockerNetworkingNotice networking={{ address_pools: "not_reported", live_restore: null }} />);
    expect(html).toContain("did not report");
    expect(html).not.toContain("a restart can stop them");
    expect(render(<DockerNetworkingNotice />)).toBe("");
    expect(render(<DockerNetworkingNotice networking={{ address_pools: "custom", live_restore: true }} />)).toBe("");
  });

  it("renders the same warning in Arabic", () => {
    locale.current = "ar";
    const html = render(<DockerNetworkingNotice networking={{ address_pools: "built_in", live_restore: false }} />);
    expect(html).toContain("شبكات البيئات");
    expect(html).toContain("قد توقفها إعادة التشغيل");
    expect(html.replace(/href="[^"]*"/g, "")).not.toMatch(/docker|sudo /i);
  });
});
