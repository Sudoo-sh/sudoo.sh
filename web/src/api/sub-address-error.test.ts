// @vitest-environment jsdom
import { afterEach, describe, expect, it } from "vitest";
import { setLocale } from "@/i18n";
import { ApiError, errorText } from "./client";

describe("a refused sub-addressed e-mail address", () => {
  afterEach(() => setLocale("en", false));

  it("reads in the reader's language, with the address to use instead", () => {
    const tag = new ApiError(422, "server text", undefined, undefined, "sub_address_tag", {
      base: "mrash@example.com",
    });
    expect(errorText(tag)).toContain("mrash@example.com");
    expect(errorText(tag)).toContain("without the tag");
    setLocale("ar", false);
    expect(errorText(tag)).toContain("لا تقبل هذه اللوحة");
    expect(errorText(new ApiError(422, "x", undefined, undefined, "sub_address_shared"))).toContain("صندوق البريد");
  });

  it("says in the reader's language why an unfinished copy does not become a production instance", () => {
    const refused = new ApiError(409, "server text", undefined, undefined, "copy_unfinished");
    expect(errorText(refused)).toContain("cannot become a production instance");
    setLocale("ar", false);
    expect(errorText(refused)).toContain("لا يمكن أن تصبح بيئة إنتاج");
  });

  it("says in the reader's language that the stage is not theirs to change", () => {
    const refused = new ApiError(403, "server text", undefined, undefined, "stage_not_allowed");
    expect(errorText(refused)).toContain("cannot change the stage");
    setLocale("ar", false);
    expect(errorText(refused)).toContain("تغيير مرحلة هذه البيئة");
  });

  it("leaves other refusals as the server wrote them", () => {
    expect(errorText(new ApiError(400, "Enter a valid e-mail address."))).toBe("Enter a valid e-mail address.");
  });
});
