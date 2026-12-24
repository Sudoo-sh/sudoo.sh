// Every address of the panel that the web app links to or goes to has a page: the addresses written in the source
// (<Link to>, <Navigate to>, navigate(), and `to:` in the lists links are drawn from) are matched with the routes of
// router.tsx. One that only the "This page does not exist" route takes fails here, with its file.

// @vitest-environment jsdom
import { matchRoutes, type RouteObject } from "react-router";
import { describe, expect, it } from "vitest";
import { branchPath } from "@/components/ProjectWorkspace";
import { manualPath } from "@/lib/tour";
import { routes } from "./router";

/** The client's portal draws its own pages for these (pages/ClientPortal.tsx), in the panel's frame. */
const PORTAL: RouteObject[] = ["/p", "/p/:id", "/p/:id/activity", "/p/:id/shell/:instance", "/demo"].map((path) => ({
  path,
}));
const PORTAL_FILES = ["./pages/ClientPortal.tsx", "./components/PortalSales.tsx"];

const sources = import.meta.glob<string>("./**/*.{ts,tsx}", { query: "?raw", import: "default", eager: true });
const files = Object.keys(sources).filter((file) => !/\.test\.tsx?$|^\.\/(demo|test)\//.test(file));

const page = (address: string) => address.replace(/[?#].*$/s, "");
const known = (address: string, list: RouteObject[] = routes) => {
  const last = matchRoutes(list, page(address))?.at(-1);
  return !!last && last.route.path !== "*";
};

/** The text written at `start` (a quote or a backtick) and where it ends. A value in a template stands as "x" where it
 *  is a whole part of the address, and as nothing behind other text (`/plugins${tab ? `/${tab}` : ""}`). */
function textAt(source: string, start: number): { text: string; end: number } {
  const quote = source[start]!;
  let text = "";
  for (let i = start + 1; i < source.length; i++) {
    if (source[i] === "\\") text += source[++i];
    else if (source[i] === quote) return { text, end: i };
    else if (quote === "`" && source.startsWith("${", i)) {
      i = scan(source, i + 2).end;
      if (/[/=]$/.test(text)) text += "x";
    } else text += source[i];
  }
  return { text, end: source.length };
}

/** The texts from `start` to the bracket that closes what it is in, or to the comma or semicolon before that. */
function scan(source: string, start: number, stops = ""): { texts: string[]; end: number } {
  const texts: string[] = [];
  let depth = 0;
  for (let i = start; i < source.length; i++) {
    const char = source[i]!;
    if (`"'\``.includes(char)) {
      const found = textAt(source, i);
      texts.push(found.text);
      i = found.end;
    } else if ("([{".includes(char)) depth++;
    else if (")]}".includes(char) && depth-- === 0) return { texts, end: i };
    else if (depth === 0 && stops.includes(char)) return { texts, end: i };
  }
  return { texts, end: source.length };
}

/** The panel's own addresses in `source`, as written there. */
function addresses(source: string): string[] {
  const found: string[] = [];
  for (const place of source.matchAll(/\bto=(?=["{])|\bnavigate\(|\bto: (?=[^;]*["'`]\/)/g)) {
    const from = place.index + place[0].length;
    if (source[from] === '"') found.push(textAt(source, from).text);
    else if (source[from] === "{") found.push(...scan(source, from + 1).texts);
    else found.push(...scan(source, from, ",;").texts);
  }
  // "/x": nothing but a value (the top bar's link to the page its own address starts with)
  return found.filter((text) => /^\/(?!\/|api\/)/.test(text) && text !== "/x");
}

describe("the addresses the web app links to", () => {
  it("are read from the source as they are written", () => {
    expect(addresses('<Link to="/projects">')).toEqual(["/projects"]);
    expect(addresses("<Link to={`/i/${encodeURIComponent(a.name)}/logs`} viewTransition>")).toEqual(["/i/x/logs"]);
    expect(addresses('<Link to={mine ? "/account" : `/p/${id}`}>')).toEqual(["/account", "/p/x"]);
    expect(addresses('<Link to={`/plugins${id ? `/${id}` : ""}`}>')).toEqual(["/plugins"]);
    expect(addresses("navigate(`/i/${job.instance}?job=${job.id}`, { replace: true })")).toEqual(["/i/x?job=x"]);
    expect(addresses('[{ to: "/new", label: "/" }, { to: person }]')).toEqual(["/new"]);
  });

  it("are told from one without a page", () => {
    expect(
      ["/", "/i/shop", "/projects/shop/builds", "/settings?tab=plan", "/help/docs/A.md#b"].filter((address) =>
        known(address),
      ),
    ).toHaveLength(5);
    expect(["/instances/shop", "/audit", "/no-such-page"].some((address) => known(address))).toBe(false);
  });

  it("each have a page", () => {
    const all = files.flatMap((file) => addresses(sources[file]!).map((address) => ({ file, address })));
    expect(all.length).toBeGreaterThan(100); // it did read them
    const lost = all.filter(
      ({ file, address }) => !known(address) && !(PORTAL_FILES.includes(file) && known(address, PORTAL)),
    );
    expect(lost.map(({ file, address }) => `${file}: ${address}`)).toEqual([]);
  });

  it("have a page when a helper makes them", () => {
    const made = [
      branchPath("shop", "main"),
      branchPath("shop", "feature/a b", "logs", "shop-2"),
      manualPath("USER_MANUAL.md#backups"),
    ];
    expect(made.filter((address) => !known(address))).toEqual([]);
  });
});
