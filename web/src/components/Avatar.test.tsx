import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { Avatar, hueOf, initialsOfName } from "./Avatar";

describe("the avatar", () => {
  it("shows the initials when the person has no picture", () => {
    for (const picture of [undefined, null]) {
      const html = renderToStaticMarkup(<Avatar name="Sara Nassar" picture={picture} />);
      expect(html).toContain('data-picture="no"');
      expect(html).toContain("<bdi>SN</bdi>");
      expect(html).not.toContain("<img");
    }
  });

  it("shows the picture, hidden from screen readers, when there is one", () => {
    const html = renderToStaticMarkup(<Avatar name="Sara Nassar" picture="/api/v1/accounts/sara/picture?v=ab" />);
    expect(html).toContain('data-picture="yes"');
    expect(html).toContain('src="/api/v1/accounts/sara/picture?v=ab"');
    expect(html).toContain('alt=""');
    expect(html).toContain('aria-hidden="true"');
  });

  it("names a lone avatar for screen readers", () => {
    const html = renderToStaticMarkup(<Avatar name="Omar" label="Omar's picture" />);
    expect(html).toContain('role="img"');
    expect(html).toContain('aria-label="Omar&#x27;s picture"');
  });

  it("takes initials from names and account names, and keeps one colour per name", () => {
    expect(initialsOfName("acme.reviewer")).toBe("AR");
    expect(initialsOfName("omar")).toBe("O");
    expect(initialsOfName("")).toBe("?");
    expect(hueOf("lena")).toBe(hueOf("lena"));
  });
});
