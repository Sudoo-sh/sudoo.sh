import { describe, expect, it } from "vitest";
import type { OfferedApp } from "@/api/types";
import { appNameOf, wantedApps } from "./new-apps";

const app = (name: string, required = false, releases = ["v16.2.0", "v16.1.0"]): OfferedApp => ({
  name,
  url: `https://example.com/${name}`,
  required,
  releases,
  problem: null,
});
const offered = [app("frappe", true), app("erpnext")];
const extra = { key: 1, url: " https://example.com/team/shop ", name: "shop", ref: "main" };
const sent = (found: ReturnType<typeof wantedApps>) => found?.map((one) => `${one.name} ${one.ref}`);

describe("the apps of a new instance", () => {
  it("are those offered, each at its newest release", () => {
    expect(sent(wantedApps(offered, [], {}, []))).toEqual(["frappe v16.2.0", "erpnext v16.2.0"]);
  });

  it("can be at another release, left out unless required, and joined by others", () => {
    const found = wantedApps(offered, ["erpnext", "frappe"], { frappe: "v16.1.0" }, [extra]);
    expect(sent(found)).toEqual(["frappe v16.1.0", "shop main"]);
    expect(found?.[1]?.url).toBe("https://example.com/team/shop");
  });

  it("cannot be sent while something is missing or there twice", () => {
    expect(wantedApps([], [], {}, [])).toBeNull();
    expect(wantedApps([app("frappe", true, [])], [], {}, [])).toBeNull();
    expect(wantedApps(offered, [], {}, [{ ...extra, ref: "" }])).toBeNull();
    expect(wantedApps(offered, [], {}, [{ ...extra, name: "Shop App" }])).toBeNull();
    expect(wantedApps(offered, [], {}, [{ ...extra, name: "erpnext" }])).toBeNull();
  });

  it("are named after their repository", () => {
    expect(appNameOf("https://github.com/acme/My-Shop.git")).toBe("my_shop");
    expect(appNameOf("https://github.com/acme/3d_view/")).toBe("d_view");
  });
});
