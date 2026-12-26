// The choice under a new instance's backup: shown when the server offers it, asked again for another backup, name or
// stage, and otherwise what is missing for it.

// @vitest-environment jsdom
import { act, useState } from "react";
import { createRoot, type Root } from "react-dom/client";
import { fireEvent } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import type { KeepDataOffer } from "@/api/types";
import words from "@/i18n/new-instance";

let offer: KeepDataOffer | undefined;
vi.mock("@/api/queries", () => ({ useKeepDataOffer: () => ({ data: offer }) }));
import { BackupText, KeepData } from "./KeepData";

let root: Root;
let host: HTMLElement;
let kept = false;
afterEach(() => {
  act(() => root.unmount());
  host.remove();
});

function Form({ name, stage = "production" }: { name: string; stage?: string }) {
  const [keep, setKeep] = useState(false);
  kept = keep;
  return <KeepData file="a.zip" request={{ name, stage }} value={keep} onChange={setKeep} />;
}
function show(name: string, stage?: string) {
  if (!host?.isConnected) {
    host = document.body.appendChild(document.createElement("div"));
    root = createRoot(host);
  }
  act(() => root.render(<Form name={name} stage={stage} />));
}
const t = words.en;
const box = () => host.querySelector<HTMLElement>('[role="switch"], input[type="checkbox"]');

it("is off until chosen, warns when chosen, and is asked again when the instance changes", () => {
  offer = { offered: true, instance: "shop-main", code: null, reason: null };
  show("shop-main");
  expect(host.textContent).toContain(t.keepData);
  expect(kept).toBe(false);
  act(() => void fireEvent.click(box()!));
  expect(kept).toBe(true);
  expect(host.textContent).toContain(t.keepDataOn);
  expect(host.textContent).not.toContain(t.keepDataOnElsewhere);
  show("shop-main", "staging");
  expect(kept).toBe(false); // another stage: asked again
  act(() => void fireEvent.click(box()!));
  expect(host.textContent).toContain(t.keepDataOnElsewhere);
  show("shop-other");
  expect(kept).toBe(false);
});

it("says what is missing for it, and nothing for an instance that still exists", () => {
  offer = { offered: false, instance: "shop-main", code: "name", reason: "x" };
  show("another");
  expect(box()).toBeNull();
  expect(host.textContent).toContain(t.keepDataNot.name("shop-main"));
  offer = { ...offer, code: "exists" };
  show("another-2");
  expect(host.textContent).toBe("");
});

it("says that the data is neutralised only while it is", () => {
  host = document.body.appendChild(document.createElement("div"));
  root = createRoot(host);
  act(() => root.render(<BackupText version="18.0" kept={false} />));
  expect(host.textContent).toContain(t.backupNeutralised);
  act(() => root.render(<BackupText version="18.0" kept />));
  expect(host.textContent).toBe(t.backupText("18.0"));
});
