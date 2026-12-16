// @vitest-environment jsdom
// Deleting a backup or an off-site copy by hand (BackupDelete.tsx): a kept backup shows why instead of a question, a
// production one asks with its own words and sends "confirm_production", in English and in Arabic.

import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import type { ReactNode } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";

const language = vi.hoisted(() => ({ current: "en" as "en" | "ar" }));
vi.mock("@/i18n", () => ({
  useT: (d: Record<string, unknown>) => d[language.current],
  words: (d: Record<string, unknown>) => d[language.current],
}));
vi.mock("@/lib/format", () => ({ dateTime: (value: string) => `at ${value}` }));
vi.mock("@/components/app/overlay", () => ({
  Modal: ({ title, description, footer }: { title: ReactNode; description: ReactNode; footer: ReactNode }) => (
    <div role="dialog">
      <h2>{title}</h2>
      <p>{description}</p>
      {footer}
    </div>
  ),
}));

import { ApiError } from "@/api/client";
import words from "@/i18n/backup-delete";
import { deleteFailure, keptReason, useBackupDeletion, type Deletable } from "./BackupDelete";

function Harness({
  item,
  copy = false,
  onAnswer,
}: {
  item: Deletable;
  copy?: boolean;
  onAnswer: (a: unknown) => void;
}) {
  const [ask, dialog] = useBackupDeletion();
  return (
    <>
      <button onClick={() => void ask(item, copy, { text: "Delete it?", action: "Delete" }).then(onAnswer)}>
        open
      </button>
      {dialog}
    </>
  );
}

const TOO_NEW = { code: "backup_too_new" as const, detail: "", hours: 24, deletable_at: "2026-12-17T10:00:00Z" };

afterEach(() => {
  cleanup();
  language.current = "en";
});

describe("why a backup is kept", () => {
  it("says it is the newest, or when it can go, in both languages", () => {
    expect(keptReason(words.en, { code: "backup_newest", detail: "" }, "shop")).toContain("newest backup of shop");
    expect(keptReason(words.en, { code: "backup_newest", detail: "" }, "shop", true)).toContain("newest off-site copy");
    expect(keptReason(words.en, TOO_NEW, "shop")).toContain("younger than 24 hours");
    expect(keptReason(words.en, TOO_NEW, "shop")).toContain("at 2026-12-17T10:00:00Z");
    expect(keptReason(words.ar, { code: "backup_newest", detail: "" }, "shop")).toContain("أحدث نسخة احتياطية");
    expect(keptReason(words.ar, TOO_NEW, "shop")).toContain("أقل من 24 ساعة");
  });

  it("turns the server's refusal into the same words, and leaves other errors as they are", () => {
    const refused = new ApiError(409, "kept", undefined, undefined, "backup_too_new", { hours: 6, deletable_at: "x" });
    expect(deleteFailure(words.en, refused, "shop")).toContain("younger than 6 hours");
    expect(deleteFailure(words.en, new ApiError(500, "Broken"), "shop")).toBe("Broken");
  });
});

describe("the dialog", () => {
  it("shows the reason, and nothing to delete with, for a kept backup", async () => {
    const answered = vi.fn();
    render(<Harness item={{ file: "a.zip", instance: "shop", delete_refusal: TOO_NEW }} onAnswer={answered} />);
    fireEvent.click(screen.getByText("open"));
    expect(screen.getByRole("heading").textContent).toBe("This backup is kept");
    expect(screen.queryByText("Delete")).toBeNull();
    await act(async () => fireEvent.click(screen.getByText("Close")));
    expect(answered).toHaveBeenCalledWith(null);
  });

  it("asks with production words and sends confirm_production", async () => {
    const answered = vi.fn();
    render(<Harness item={{ file: "p.zip", instance: "prod", production: true }} onAnswer={answered} />);
    fireEvent.click(screen.getByText("open"));
    expect(screen.getByRole("heading").textContent).toBe("Delete a production backup?");
    expect(screen.getByRole("dialog").textContent).toContain("confirm it's you");
    await act(async () => fireEvent.click(screen.getByText("Delete")));
    expect(answered).toHaveBeenCalledWith({ body: { confirm_production: true } });
  });

  it("asks the usual question for any other backup, in Arabic too", async () => {
    language.current = "ar";
    const answered = vi.fn();
    render(<Harness item={{ file: "d.zip", instance: "dev" }} copy onAnswer={answered} />);
    fireEvent.click(screen.getByText("open"));
    expect(screen.getByRole("dialog").textContent).toContain("Delete it?");
    await act(async () => fireEvent.click(screen.getByText("Delete")));
    expect(answered).toHaveBeenCalledWith({ body: undefined });
    render(<Harness item={{ file: "c.zip", instance: "prod", production: true }} copy onAnswer={answered} />);
    fireEvent.click(screen.getAllByText("open")[1]!);
    expect(screen.getByRole("heading").textContent).toBe("حذف نسخة خارجية من الإنتاج؟");
  });
});
