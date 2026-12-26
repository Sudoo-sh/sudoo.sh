// The dialog that imports an ERPNext site, against the demo backend: the files of a backup go up one after the other,
// what is missing is said before the import begins, and production is typed.

// @vitest-environment jsdom
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";

import type { Instance } from "@/api/types";
import words from "@/i18n/import-site";
import { seedProjects } from "@/demo/backend/projects";
import { instances, seedAll } from "@/demo/backend/state";
import { startDemo } from "@/test/demo-page";
import { ImportSiteButton } from "./ImportSite";

const asked: { method: string; path: string; body: unknown }[] = [];
beforeAll(() => {
  startDemo();
  const demo = globalThis.fetch;
  vi.stubGlobal("fetch", async (input: RequestInfo | URL, init?: RequestInit) => {
    const { pathname, search } = new URL(String(input), "http://panel.test/");
    asked.push({
      method: init?.method ?? "GET",
      path: pathname + search,
      body: typeof init?.body === "string" ? JSON.parse(init.body) : init?.body,
    });
    // a piece of a file: the demo backend only needs its size (demo/transport.ts)
    const piece = init?.body instanceof Blob ? { ...init, body: JSON.stringify({ size: init.body.size }) } : init;
    return demo(input, piece);
  });
});

let root: Root;
let host: HTMLElement;
beforeEach(() => {
  asked.length = 0;
  localStorage.clear();
  seedAll();
  seedProjects();
  host = document.createElement("div");
  document.body.appendChild(host);
  root = createRoot(host);
});
afterEach(() => {
  act(() => root.unmount());
  document.body.innerHTML = "";
});

const t = words.en;
const wait = () => act(async () => void (await new Promise((resolve) => setTimeout(resolve, 25))));
async function until<T>(what: string, find: () => T | null | undefined | false): Promise<T> {
  for (let round = 0; round < 80; round++) {
    const found = find();
    if (found) return found;
    await wait();
  }
  throw new Error(`not there: ${what}: ${document.body.textContent}`);
}
const button = (text: string) =>
  [...document.querySelectorAll("button")].filter((one) => one.textContent?.trim() === text).at(-1);
const enabled = (text: string) => until(text, () => !button(text)?.disabled && button(text));

async function open(stage: Instance["stage"]) {
  const instance = [...instances.values()].find((one) => !one.odoo && one.stage === stage)!;
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  await act(async () =>
    root.render(
      <QueryClientProvider client={client}>
        <MemoryRouter>
          <ImportSiteButton instance={instance} busy={false} />
        </MemoryRouter>
      </QueryClientProvider>,
    ),
  );
  await act(async () => button(t.button)!.click());
  return instance;
}
const NAMES = ["database.sql.gz", "files.tar", "private-files.tar", "site_config_backup.json"];
async function choose(names: string[]) {
  const input = await until("the files", () => document.querySelector<HTMLInputElement>('input[type="file"]'));
  const files = names.map((name) => new File(["0123456789"], `20261225-old-${name}`));
  await act(async () => fireEvent.change(input, { target: { files } }));
}
async function type(...values: string[]) {
  const typed = [...document.querySelectorAll<HTMLInputElement>('input:not([type="file"])')];
  for (const [index, value] of values.entries())
    await act(async () => void fireEvent.change(typed[index]!, { target: { value } }));
}
const imported = () => asked.filter((one) => one.path.endsWith("/restore"));

describe("importing a site", () => {
  it("sends the four files and imports them together", async () => {
    const instance = await open("staging");
    expect(document.body.textContent).toContain(t.command);
    expect(document.body.textContent).toContain(t.safe);
    expect(button(t.upload)!.disabled).toBe(true);
    await choose(NAMES);
    await type(instance.name);
    const go = await enabled(t.upload);
    await act(async () => go.click());
    const { path, body } = await until("the import", () => imported()[0]);
    const announced = asked.filter((one) => one.method === "POST" && one.path.endsWith("/imports"));
    expect(announced.map((one) => (one.body as { file_name: string }).file_name)).toEqual(
      NAMES.map((name) => `20261225-old-${name}`),
    );
    expect(path).toMatch(/\/imports\/[^/]+\/restore$/);
    expect((body as { uploads: string[] }).uploads).toHaveLength(3);
    expect(body).not.toHaveProperty("accept_missing");
    expect(body).not.toHaveProperty("confirm_production");
    await until("the dialog closes", () => !document.querySelector('input[type="file"]'));
    expect(Object.keys(localStorage).filter((key) => key.startsWith("sudoo.import."))).toEqual([]);
  });

  it("says what is missing first, and goes on only when asked", async () => {
    const instance = await open("staging");
    await choose(["database.sql.gz", "files.tar", "notes.txt"]);
    await type(instance.name);
    expect(document.body.textContent).toContain(t.notPart("20261225-old-notes.txt"));
    await act(async () => (await enabled(t.upload)).click());
    const again = await enabled(t.goOn);
    expect(document.body.textContent).toContain(t.missing.config_only);
    expect(document.body.textContent).toContain(t.missing.private_files);
    const sent = asked.filter((one) => one.method === "PUT").length;
    await act(async () => again.click());
    await until("the import", () => imported()[1]);
    expect(imported()[1]!.body).toMatchObject({ accept_missing: true });
    expect(asked.filter((one) => one.method === "PUT")).toHaveLength(sent); // nothing is uploaded twice
  });

  it("asks production to be typed, and warns that nothing is switched off", async () => {
    const instance = await open("production");
    await choose(NAMES);
    expect(document.body.textContent).toContain(t.productionWarning);
    expect(document.body.textContent).not.toContain(t.safe);
    await wait();
    expect(button(t.upload)!.disabled).toBe(true);
    await type(instance.name);
    expect(button(t.upload)!.disabled).toBe(true);
    await type(instance.name, "production");
    await act(async () => (await enabled(t.upload)).click());
    await until("the import", () => imported()[0]);
    expect(imported()[0]!.body).toMatchObject({ confirm_production: true, confirm_stage: "production" });
  });
});
