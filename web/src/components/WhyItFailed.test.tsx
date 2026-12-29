import { renderToStaticMarkup } from "react-dom/server";
import { MemoryRouter } from "react-router";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { Failure } from "@/api/types";

const lang = { current: "en" as "en" | "ar" };
vi.mock("@/i18n", async () => {
  const words = (await import("@/i18n/failure")).default;
  const pick = (all?: Record<"en" | "ar", unknown>) => (all ?? words)[lang.current];
  return { useT: pick, words: pick, getLocale: () => lang.current };
});
vi.mock("@/i18n/jobs", () => ({ stepTitle: (s: string) => s }));
vi.mock("./Session", () => ({ useCan: () => () => false }));
vi.mock("@/api/queries", () => ({ useCall: () => ({ mutate: () => {}, isPending: false }), useInstance: () => ({}) }));
vi.mock("@/api/client", () => ({ api: {}, errorText: (e: unknown) => String(e) }));

import words from "@/i18n/failure";
import { submoduleSettingsLink, submoduleText, useShortReason, WhyItFailed } from "./WhyItFailed";

const base: Failure = {
  step: "Upgrading modules",
  reason: "The update failed.",
  kind: "odoo",
  details: ["ERROR odoo: something"],
  repository: null,
};
const withRule: Failure = {
  ...base,
  rule: {
    id: "odoo_xml_parse_error",
    title: "server english title",
    explanation: "server english explanation",
    fix: "server english fix",
    captured: { file: "shop/views/a.xml", line: "42" },
    excerpt_line: 1,
  },
};

beforeEach(() => {
  lang.current = "en";
});

describe("WhyItFailed last lines", () => {
  it("shows the kept lines folded away, in a monospace box read left to right", () => {
    const html = renderToStaticMarkup(
      <WhyItFailed failure={{ ...base, lines: ["$ git clone -b v20_x", "fatal: the last line"] }} />,
    );
    expect(html).toContain('<details class="why-last');
    expect(html).toContain(words.en.lastLines(2));
    expect(html).toContain('<pre class="why-lines" dir="ltr"');
    expect(html).toContain("fatal: the last line");
    expect(html).toContain(words.en.lastLinesHint);
  });
  it("shows nothing when the server sent no lines (someone who may not read the logs, or an older failure)", () => {
    expect(renderToStaticMarkup(<WhyItFailed failure={{ ...base, lines: [] }} />)).not.toContain("why-last");
    expect(renderToStaticMarkup(<WhyItFailed failure={base} />)).not.toContain("why-last");
  });
  it("says it in Arabic too, and never sends people to the server's log", () => {
    lang.current = "ar";
    const html = renderToStaticMarkup(<WhyItFailed failure={{ ...base, lines: ["fatal: x"] }} />);
    expect(html).toContain(words.ar.lastLines(1));
    for (const text of [words.en.detailsHint, words.en.noReason]) expect(text).not.toContain("server's log");
  });
  it("names the branch a git rule found", () => {
    const failure: Failure = {
      ...base,
      kind: "git",
      rule: { id: "git_branch_not_found", title: "t", explanation: "e", fix: "f", captured: { branch: "v20_x" } },
    };
    const html = renderToStaticMarkup(<WhyItFailed failure={failure} />);
    expect(html).toContain(words.en.rules.git_branch_not_found.title);
    expect(html).toContain(words.en.ruleLabels.branch);
    expect(html).toContain("v20_x");
  });
});

describe("WhyItFailed cause", () => {
  it("shows the recognised cause with what the log named", () => {
    const html = renderToStaticMarkup(<WhyItFailed failure={withRule} />);
    expect(html).toContain(words.en.rules.odoo_xml_parse_error.title);
    expect(html).toContain("shop/views/a.xml");
    expect(html).toContain("42");
    expect(html).toContain(words.en.rules.odoo_xml_parse_error.fix);
  });
  it("marks the matched line of the shown details and says it is a line of the details, not of the file", () => {
    const html = renderToStaticMarkup(<WhyItFailed failure={withRule} />);
    expect(html).toContain('id="why-line-1" class="why-mark"');
    expect(html).toContain(words.en.ruleLabels.excerptLine);
    expect(html).toContain(words.en.ruleLabels.line);
    expect(words.en.ruleLabels.excerptLine).not.toBe(words.en.ruleLabels.line);
  });
  it("does not say the cause twice: the reason that is the rule's own text is left to the card", () => {
    const own = { ...withRule, reason: "server english title. server english explanation" };
    expect(renderToStaticMarkup(<WhyItFailed failure={own} />)).not.toContain("server english title. server");
    const other = { ...withRule, reason: "The update failed and was put back." };
    expect(renderToStaticMarkup(<WhyItFailed failure={other} />)).toContain("The update failed and was put back.");
  });
  it("marks nothing when the server gave no excerpt line", () => {
    const html = renderToStaticMarkup(
      <WhyItFailed failure={{ ...withRule, rule: { ...withRule.rule!, excerpt_line: undefined } }} />,
    );
    expect(html).not.toContain("why-mark");
    expect(html).not.toContain(words.en.ruleLabels.excerptLine);
  });
  it("shows the Arabic text of the same rule", () => {
    lang.current = "ar";
    const html = renderToStaticMarkup(<WhyItFailed failure={withRule} />);
    expect(html).toContain(words.ar.rules.odoo_xml_parse_error.title);
    expect(html).not.toContain("server english title");
  });
  it("falls back to the server's text for a rule this web app does not know", () => {
    const html = renderToStaticMarkup(
      <WhyItFailed failure={{ ...withRule, rule: { ...withRule.rule!, id: "future_rule" } }} />,
    );
    expect(html).toContain("server english title");
  });
  it("renders an older entry without a rule exactly as before", () => {
    const html = renderToStaticMarkup(<WhyItFailed failure={base} />);
    expect(html).not.toContain("why-cause");
    expect(html).toContain("The update failed.");
    expect(html).toContain("ERROR odoo: something");
  });
  it("has Arabic for every rule id, as many as English", () => {
    expect(Object.keys(words.ar.rules).sort()).toEqual(Object.keys(words.en.rules).sort());
  });
});

const refused: Failure = {
  step: "Downloading the code",
  reason:
    "The submodule car_rent (OdooTec/car_rent) is the repository of the project Car Rent, so it was not downloaded.",
  kind: "other",
  details: [],
  repository: null,
  submodule: {
    code: "other_project",
    path: "car_rent",
    address: "git@github.com:OdooTec/car_rent.git",
    repository: "OdooTec/car_rent",
    host: null,
    project: { id: "car-rent", name: "Car Rent" },
    home: "demos",
  },
};

const render = (failure: Failure) =>
  renderToStaticMarkup(
    <MemoryRouter>
      <WhyItFailed failure={failure} />
    </MemoryRouter>,
  );

describe("WhyItFailed for a submodule that was not downloaded", () => {
  it("names the submodule, its repository and project, what to do, and links to the setting", () => {
    const html = render(refused);
    expect(html).toContain(
      "The submodule car_rent (OdooTec/car_rent) is the repository of the project Car Rent, so it was not downloaded.",
    );
    expect(html).toContain("add Car Rent under Settings &gt; Projects allowed as submodules");
    expect(html).toContain('href="/projects/demos/settings#submodule-projects"');
    expect(html).toContain(words.en.submodule.open);
  });
  it("says it in Arabic too", () => {
    lang.current = "ar";
    const html = render(refused);
    expect(html).toContain(words.ar.submodule.open);
    expect(html).toContain("Car Rent");
    expect(html).not.toContain("so it was not downloaded");
  });
  it("offers no setting when the code is not a project's, and says what to do instead", () => {
    const html = render({ ...refused, submodule: { ...refused.submodule!, home: null } });
    expect(html).not.toContain("#submodule-projects");
    expect(html).toContain("ask a super admin to turn on Submodules of other projects");
  });
  it("gives the path and the next step for the other refusals", () => {
    const text = submoduleText(words.en, {
      code: "private_address",
      path: "vendor/lib",
      address: "https://10.0.0.5/lib.git",
      repository: null,
      host: "10.0.0.5",
      project: null,
      home: "demos",
    });
    expect(text.reason).toContain("vendor/lib");
    expect(text.reason).toContain("10.0.0.5");
    expect(text.todo).toContain(".gitmodules");
    const html = render({
      ...refused,
      submodule: {
        ...refused.submodule!,
        code: "host_not_found",
        repository: null,
        project: null,
        host: "git.nowhere",
      },
    });
    expect(html).toContain("The host of the submodule car_rent (git.nowhere) could not be found");
    expect(html).not.toContain("#submodule-projects");
  });
  it("a project's build list says it short, in the reader's language", () => {
    lang.current = "ar";
    expect(submoduleText(words.ar, refused.submodule!).reason).toContain("Car Rent");
    expect(submoduleSettingsLink("a b")).toBe("/projects/a%20b/settings#submodule-projects");
  });
});

it("says the network problem in plain Arabic, with the administrator's guide instead of a command", () => {
  lang.current = "ar";
  const html = renderToStaticMarkup(
    <MemoryRouter>
      <WhyItFailed failure={{ ...withRule, rule: { ...withRule.rule!, id: "docker_network_pool_exhausted" } }} />
    </MemoryRouter>,
  );
  expect(html).toContain(words.ar.rules.docker_network_pool_exhausted.title);
  expect(html).toContain('href="/help/docs/ADMIN_GUIDE.md#docker-network-defaults"');
  expect(html.replace(/href="[^"]*"/g, "").replace(/data-rule="[^"]*"/g, "")).not.toMatch(/docker|sudo /i);
});

it("shows the technical reason folded away only when the server sends it", () => {
  const plain = renderToStaticMarkup(
    <MemoryRouter>
      <WhyItFailed failure={{ ...base, reason: "Downloading the code stopped." }} />
    </MemoryRouter>,
  );
  expect(plain).not.toContain(words.en.technical);
  const html = renderToStaticMarkup(
    <MemoryRouter>
      <WhyItFailed failure={{ ...base, technical: "fatal: could not read Username" }} />
    </MemoryRouter>,
  );
  expect(html).toContain(`<summary>${words.en.technical}</summary>`);
  expect(html).toContain("fatal: could not read Username");
});

it("links the fix a check before a build or a creation names", () => {
  const html = renderToStaticMarkup(
    <MemoryRouter>
      <WhyItFailed failure={{ ...base, fix: { url: "/github", label: "Open code access" } }} />
    </MemoryRouter>,
  );
  expect(html).toContain('href="/github"');
  expect(html).toContain("Open code access");
});

describe("WhyItFailed for code that could not be built", () => {
  const failure: Failure = {
    ...base,
    kind: "git",
    reason: "the server's English",
    build: {
      kept: "version",
      reasons: [{ code: "package_missing", app: "payments (develop)", package: "fancy-lib 9.9" }],
    },
  };
  it("says what was missing, that the old version is in use, and what to do", () => {
    const html = renderToStaticMarkup(<WhyItFailed failure={failure} build={{ project: "p", id: "1" }} />);
    expect(html).toContain("payments (develop)");
    expect(html).toContain("fancy-lib 9.9");
    expect(html).toContain("The instance was not changed: it still has the version from before.");
    expect(html).toContain("Correct the list of packages in the app, or ask its developer to. Then try again.");
    expect(html).not.toContain("the server&#x27;s English");
  });
  it("says it in Arabic, with names read left to right", () => {
    lang.current = "ar";
    const html = renderToStaticMarkup(<WhyItFailed failure={failure} />);
    expect(html).toContain("يحتاج التطبيق \u2066payments (develop)\u2069 إلى الحزمة \u2066fancy-lib 9.9\u2069");
    expect(html).toContain("لم تتغير البيئة: ما زالت على الإصدار السابق.");
  });
  it("gives a list one line in the reader's language, and the server's words for every other failure", () => {
    const short = useShortReason();
    expect(short(failure)).toContain("which does not exist. The instance was not changed");
    expect(short(failure)).not.toContain("Correct the list");
    expect(short(base)).toBe("The update failed.");
    expect(short(null, "from before")).toBe("from before");
    expect(short(null)).toBe("");
    lang.current = "ar";
    expect(useShortReason()(failure)).toContain("لم تتغير البيئة");
  });
  it("shows the server's words for a reason this web app does not know", () => {
    const newer = { ...failure, build: { kept: null, reasons: [{ code: "something_new" }] } };
    expect(renderToStaticMarkup(<WhyItFailed failure={newer} />)).toContain("the server&#x27;s English");
  });
});

describe("a reason the server only has in English", () => {
  const reason =
    "The update to a1b2c3d failed at starting Odoo; the instance was put back to 9f8e7d6. The server's disk is full. Delete instances that are no longer needed.";
  function Short({ failure }: { failure: Failure | null }) {
    return <p>{useShortReason()(failure, reason)}</p>;
  }
  it("is shown in Arabic in the box and in the lists, with its names as they are", () => {
    lang.current = "ar";
    vi.stubGlobal("document", { documentElement: { lang: "ar" } });
    const arabic =
      "فشل التحديث إلى ⁦a1b2c3d⁩ عند تشغيل Odoo، وأُعيدت البيئة إلى ⁦9f8e7d6⁩. قرص الخادم ممتلئ. احذف البيئات التي لم تعد مطلوبة.";
    try {
      expect(renderToStaticMarkup(<WhyItFailed failure={{ ...base, reason }} />)).toContain(arabic);
      expect(renderToStaticMarkup(<WhyItFailed failure={null} fallback={reason} />)).toContain(arabic);
      expect(renderToStaticMarkup(<Short failure={null} />)).toContain(arabic);
    } finally {
      vi.unstubAllGlobals();
    }
    expect(renderToStaticMarkup(<Short failure={null} />)).toContain("The update to a1b2c3d failed at starting Odoo");
  });
});
