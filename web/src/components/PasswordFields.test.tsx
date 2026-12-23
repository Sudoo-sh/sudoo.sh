import { renderToString } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

vi.mock("@/i18n", () => ({
  useT: (d: { en: unknown }) => d.en,
  words: (d: { en: unknown }) => d.en,
}));

import { PasswordFields } from "./PasswordFields";

const noor = { email: "noor@example.org", names: ["Noor", "Kamal"] };
const marks = (password: string, person = {}) =>
  [
    ...renderToString(<PasswordFields value={[password, ""]} onChange={() => {}} person={person} />).matchAll(
      /data-mark="(\w+)"/g,
    ),
  ].map((m) => m[1]);

describe("the rules under a new password", () => {
  it("have no marks while the field is empty", () => {
    expect(marks("", noor)).toEqual(["none", "none", "none", "none", "none"]);
  });

  it("tick what is met and stay quiet about the rest while typing", () => {
    expect(marks("gr", noor)).toEqual(["none", "none", "met", "met", "met"]);
    expect(marks("green river 77 tulips", noor)).toEqual(["met", "met", "met", "met", "met"]);
    expect(marks("green noor river 77", noor)).toEqual(["met", "met", "met", "met", "none"]);
  });

  it("do not tick the rule about the name before the account has one", () => {
    expect(marks("green river 77 tulips", { email: "", names: ["", ""] })[4]).toBe("none");
    expect(marks("green river 77 tulips", { username: "bob", names: ["", ""] })[4]).toBe("met");
  });

  it("belong to their field", () => {
    const html = renderToString(<PasswordFields value={["", ""]} onChange={() => {}} label="New password" />);
    const list = /<ul id="([^"]+)"/.exec(html)![1];
    expect(html).toContain(`aria-describedby="${list}"`);
    const label = /<label[^>]* for="([^"]+)"[^>]*>New password</.exec(html)![1];
    expect(html).toContain(`id="${label}"`);
  });
});
