import { readFileSync } from "node:fs";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

const contact = { name: "Sam Admin", email: "sam@example.com", phone: "+1 555 0100" };
const asked = { count: 0 };

vi.mock("@/i18n", async () => {
  const auth = (await import("@/i18n/auth")).default;
  const common = (await import("@/i18n/common")).default;
  return {
    useT: (d: unknown) => (d === common ? common.en : auth.en),
    words: (d: unknown) => (d === common ? common.en : auth.en),
  };
});
vi.mock("@/api/queries", () => ({
  useAdminContact: () => {
    asked.count += 1;
    return { data: { ...contact }, error: null, isPending: false };
  },
}));
vi.mock("@/api/client", () => ({ errorText: (e: unknown) => String(e) }));
vi.mock("@/components/app/overlay", () => ({
  Modal: ({ title, description, children }: { title: string; description: string; children: React.ReactNode }) => (
    <div role="dialog">
      <h2>{title}</h2>
      <p>{description}</p>
      {children}
    </div>
  ),
}));

import { AdminContactCard, ForgotPassword } from "./AdminContact";

/** The words a person sees: the markup without its tags and attributes. */
const visible = (html: string) => html.replace(/<[^>]*>/g, " ");

describe("ForgotPassword (the sign-in page's line)", () => {
  it("names no e-mail address or phone number until the card is opened", () => {
    asked.count = 0;
    const html = renderToStaticMarkup(<ForgotPassword />);
    expect(visible(html)).toContain("Forgot your password?");
    expect(html).toMatch(/<button[^>]*aria-haspopup="dialog"[^>]*>the administrator<\/button>/);
    expect(html).not.toContain(contact.email);
    expect(html).not.toContain(contact.phone);
    expect(html).not.toContain(contact.name);
    expect(html).not.toContain('role="dialog"');
    expect(asked.count).toBe(0); // the details are not even asked for
  });

  it("is the only contact line of the sign-in page (the panel's and the client portal's)", () => {
    const login = readFileSync(new URL("../pages/Login.tsx", import.meta.url), "utf8");
    expect(login).toContain("<ForgotPassword />");
    expect(login).not.toMatch(/setup\??\.contact/); // the old sentence with the phone and e-mail
  });
});

describe("AdminContactCard", () => {
  it("shows the name, the e-mail and the phone, each with its action and a copy button", () => {
    const html = renderToStaticMarkup(<AdminContactCard onClose={() => {}} />);
    const text = visible(html);
    expect(text).toContain("Contact the administrator");
    expect(text).toContain("Ask them to reset your password from the Accounts page.");
    expect(text).toContain("Sam Admin");
    expect(text).toContain("sam@example.com");
    expect(text).toContain("+1 555 0100");
    expect(html).toContain('href="mailto:sam@example.com"');
    expect(html).toContain('href="tel:+15550100"');
    expect(text).toContain("Send an e-mail");
    expect(text).toContain("Call");
    expect(html).toContain('aria-label="Copy the e-mail address: sam@example.com"');
    expect(html).toContain('aria-label="Copy the phone number: +1 555 0100"');
    expect(text).not.toContain("Ask the person who manages this panel.");
  });

  it("shows only the details that are set", () => {
    Object.assign(contact, { name: "the administrator", phone: "" });
    const html = renderToStaticMarkup(<AdminContactCard onClose={() => {}} />);
    Object.assign(contact, { name: "Sam Admin", phone: "+1 555 0100" });
    expect(html).toContain("sam@example.com");
    expect(html).not.toContain("tel:");
    expect(html).not.toContain("admin-contact-name"); // the unset default is not a name
  });

  it("says plainly whom to ask when nothing is set", () => {
    Object.assign(contact, { name: "", email: "", phone: "" });
    const html = renderToStaticMarkup(<AdminContactCard onClose={() => {}} />);
    Object.assign(contact, { name: "Sam Admin", email: "sam@example.com", phone: "+1 555 0100" });
    expect(visible(html)).toContain("Ask the person who manages this panel.");
    expect(html).not.toContain("mailto:");
    expect(html).not.toContain("tel:");
  });
});
