// A settings row names its control after its title and describes it with its explanation, whatever the control is
// (components/app/setting-row.tsx). Run with `npm test`.

// @vitest-environment jsdom
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { Input } from "@/components/ui/input";
import { Switch } from "./basics";
import { SelectBox } from "./select";
import { SettingRow } from "./setting-row";

// the words read the chosen language from the page when they load: no page here
vi.mock("@/i18n", () => ({ useT: () => ({ common: { clear: "Clear", close: "Close" } }) }));

afterEach(cleanup);

describe("SettingRow", () => {
  it("names a switch after the row's title and describes it with the explanation", () => {
    render(
      <SettingRow name="Update automatically" description="Pulls each push and restarts the instance.">
        <Switch checked={false} onChange={() => {}} />
      </SettingRow>,
    );
    const control = screen.getByRole("switch", { name: "Update automatically" });
    expect(control.getAttribute("aria-describedby")).toBeTruthy();
    expect(document.getElementById(control.getAttribute("aria-describedby")!)?.textContent).toBe(
      "Pulls each push and restarts the instance.",
    );
  });

  it("names a text field, leaving the tags after the title out of the name", () => {
    render(
      <SettingRow
        idBase="setting-panel_url"
        name="Panel address"
        tags={<span>Set</span>}
        description="Where it answers"
      >
        <Input value="" onChange={() => {}} />
      </SettingRow>,
    );
    const field = screen.getByRole("textbox", { name: "Panel address" });
    // stable ids, from the setting's key
    expect(field.getAttribute("aria-labelledby")).toBe("setting-panel_url-name");
    expect(field.getAttribute("aria-describedby")).toBe("setting-panel_url-desc");
  });

  it("names a list to choose from and gives every explanation as its description", () => {
    render(
      <SettingRow name="When a branch is deleted" description={["Follows the panel", "Or keep the instance"]}>
        <SelectBox value="keep" onValueChange={() => {}}>
          <option value="keep">Keep</option>
          <option value="delete">Delete</option>
        </SelectBox>
      </SettingRow>,
    );
    const select = screen.getByRole("combobox", { name: "When a branch is deleted" });
    const described = select.getAttribute("aria-describedby")!.split(" ");
    expect(described.map((id) => document.getElementById(id)?.textContent)).toEqual([
      "Follows the panel",
      "Or keep the instance",
    ]);
  });

  it("keeps a control's own name", () => {
    render(
      <SettingRow name="Brand colour" description="The panel's accent">
        <Input aria-label="Colour code" value="" onChange={() => {}} />
      </SettingRow>,
    );
    const field = screen.getByRole("textbox", { name: "Colour code" });
    expect(field.hasAttribute("aria-labelledby")).toBe(false);
    expect(field.getAttribute("aria-describedby")).toBeTruthy();
  });

  it("leaves controls outside a row as they were", () => {
    render(<Switch checked onChange={() => {}} label="Mute all sounds" />);
    const control = screen.getByRole("switch", { name: "Mute all sounds" });
    expect(control.hasAttribute("aria-labelledby")).toBe(false);
    expect(control.hasAttribute("aria-describedby")).toBe(false);
  });
});
