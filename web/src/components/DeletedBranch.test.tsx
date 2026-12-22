import { renderToStaticMarkup } from "react-dom/server";
import { MemoryRouter } from "react-router";
import { describe, expect, it, vi } from "vitest";
import type { Instance } from "@/api/types";
import ar from "@/i18n/deleted-branch";

vi.mock("@/i18n", () => ({ useT: (w: { en: unknown }) => w.en }));
vi.mock("@/lib/format", () => ({ ago: () => "yesterday" }));

import { DeletedBranch } from "./DeletedBranch";

const instance = (over: Partial<Instance> = {}, git: Partial<Instance["git"]> = {}): Instance =>
  ({
    name: "acme-gift-cards",
    stage: "development",
    status: "online",
    backups: [],
    git: { repository: "https://github.com/acme/retail", branch: "gift-cards", branch_deleted_on_github: true, ...git },
    ...over,
  }) as unknown as Instance;

const render = (shown: Instance, rights = { backUp: true, operate: true, remove: true }) =>
  renderToStaticMarkup(
    <MemoryRouter>
      <DeletedBranch
        instance={shown}
        busy={false}
        canBackUp={rights.backUp}
        canOperate={rights.operate}
        canDelete={rights.remove}
        onBackUp={() => {}}
        onSwitchOff={() => {}}
        onDelete={() => {}}
      />
    </MemoryRouter>,
  );

describe("DeletedBranch", () => {
  it("says the branch was deleted from the repository and offers the three actions", () => {
    const html = render(instance());
    expect(html).toContain("Deleted from the repository");
    expect(html).toContain("Back up and download");
    expect(html).toContain("Switch off");
    expect(html).toContain("Delete instance");
    expect(html).not.toContain("GitHub");
  });

  it("never offers Delete for production, nor Switch off for an instance already off", () => {
    const html = render(instance({ stage: "production", status: "switched_off" } as Partial<Instance>));
    expect(html).toContain("This is a production instance");
    expect(html).not.toContain("Delete instance");
    expect(html).not.toContain(">Switch off<");
  });

  it("offers only what the person may do", () => {
    const html = render(instance(), { backUp: false, operate: false, remove: false });
    expect(html).toContain("Deleted from the repository");
    expect(html).not.toContain("Back up and download");
    expect(html).not.toContain("Delete instance");
  });

  it("shows Backed up and switched off with the backup's download link once the project archived it", () => {
    const file = "acme-gift-cards__acme_gift_cards__20261221-0300__manual.zip";
    const html = render(
      instance({ status: "switched_off" } as Partial<Instance>, {
        branch_archived: { at: 1_766_000_000, backup: file },
      }),
    );
    expect(html).toContain("Backed up and switched off");
    expect(html).toContain("switched it off yesterday");
    expect(html).toContain(`href="/api/v1/backups/${file}"`);
    expect(html).toContain("Download the backup");
  });

  it("links the Backups tab when it is not certain which backup the archive made", () => {
    const html = render(
      instance({ status: "switched_off" } as Partial<Instance>, {
        branch_archived: { at: 1_766_000_000, backup: null },
      }),
    );
    expect(html).toContain("Backed up and switched off");
    expect(html).toContain('href="/i/acme-gift-cards/backups"');
    expect(html).not.toContain("/api/v1/backups/");
  });

  it("has every sentence in Arabic too", () => {
    expect(Object.keys(ar.ar).sort()).toEqual(Object.keys(ar.en).sort());
    expect(ar.ar.title).toBe("حُذف من المستودع");
  });
});
