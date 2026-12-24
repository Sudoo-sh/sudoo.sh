// @vitest-environment jsdom
// The rule that keeps the play out of the way of work: a press is the snow's only where nothing else wants it.

import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { touchable } from "./touchable";

let root: HTMLElement;
beforeEach(() => {
  document.body.innerHTML = `
    <aside><a href="/x" id="beside">Projects</a></aside>
    <div class="main"><header class="topbar"><span id="bar"></span></header><main tabindex="-1">
      <button id="button"><svg><path id="icon"></path></svg></button><a id="link" href="/x"><b id="in-link"></b></a>
      <input id="input"><select id="select"></select><label id="label"></label><textarea id="textarea"></textarea>
      <div role="switch" id="switch"></div><div role="menuitem" id="menuitem"></div><pre id="log"></pre>
      <div tabindex="0" id="focusable"></div><div draggable="true" id="draggable"></div>
      <div contenteditable="true" id="editable"></div><canvas id="chart"></canvas>
      <div style="cursor: pointer" id="pressable"></div><div data-effect-quiet id="quiet"></div>
      <section class="card" id="card"><p id="words">Words</p></section>
    </main></div><div role="dialog" id="dialog"></div>`;
  root = document.querySelector<HTMLElement>(".main")!;
  Range.prototype.getClientRects = function (this: Range) {
    return (this.toString().trim() ? [{ left: 100, top: 100, width: 60, height: 20 }] : []) as unknown as DOMRectList;
  };
});
afterEach(() => void (document.body.innerHTML = ""));
const at = (id: string, x = 5, y = 5) => touchable(document.getElementById(id), root, x, y);

describe("what is under the pointer", () => {
  it.each([
    ...["button", "icon", "link", "in-link", "input", "select", "label", "textarea", "switch", "menuitem", "log"],
    ...["focusable", "draggable", "editable", "chart", "pressable", "quiet", "bar"],
  ])("keeps its press: %s", (id) => expect(at(id)).toBe(false));

  it.each(["beside", "dialog"])("is outside the page's part: %s", (id) => expect(at(id)).toBe(false));

  it("gives way where it is only the page or a card, though the page itself can have the focus", () => {
    expect(at("card")).toBe(true);
    expect(touchable(root.querySelector("main"), root, 5, 5)).toBe(true);
    expect(touchable(null, root, 5, 5)).toBe(false);
  });

  it("keeps words that can be selected", () => {
    expect(at("words", 120, 110)).toBe(false);
    expect(at("words", 300, 110)).toBe(true); // beside the words
  });
});
