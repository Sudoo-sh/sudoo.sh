// Whether a dialog is open, for the effect that waits behind it: beside the page or inside it (the page tour), added
// and removed, or only shown and hidden by an attribute or a class.
//
// A page may change a great deal (a long list, a log), so a change only asks for a look, and there is one look in
// LOOK_MS at most. Attributes are followed on the dialogs that exist and what is around them, not on the whole page.

const DIALOG = '[role="dialog"], [role="alertdialog"]';
const LOOK_MS = 100;
/** While one is open it is looked at again this often: one that fades out by a transition says nothing at its end. */
const AGAIN_MS = 400;
const HIDING = ["hidden", "class", "style", "open", "data-state"];

/** Tells whether a dialog is open now, and calls `changed` whenever that changes, until `stop`. */
export function followDialogs(changed: () => void) {
  let open = false;
  let begun = false; // the first look tells nobody: whoever follows reads `open` when it starts
  let timer = 0;
  let due = 0;
  let last = -Infinity;
  let followed: Element[] = [];

  function look() {
    window.clearTimeout(timer);
    timer = 0;
    const found = [...document.querySelectorAll(DIALOG)];
    if (found.length !== followed.length || found.some((dialog, i) => dialog !== followed[i])) follow(found);
    const now = found.some(isShown);
    if (now && !document.hidden) lookIn(AGAIN_MS, look);
    if (now === open) return;
    open = now;
    if (begun) changed();
  }

  function lookIn(ms: number, how: () => void) {
    const at = performance.now() + ms;
    if (timer && due <= at) return;
    window.clearTimeout(timer);
    due = at;
    timer = window.setTimeout(how, ms);
  }

  function ask() {
    const wait = last + LOOK_MS - performance.now();
    if (wait > 0) lookIn(wait, lookNow);
    else lookNow();
  }

  function lookNow() {
    last = performance.now();
    look();
  }

  function follow(dialogs: Element[]) {
    followed = dialogs;
    attributes.disconnect();
    const around = new Set<Element>();
    for (const dialog of dialogs) for (let el: Element | null = dialog; el; el = el.parentElement) around.add(el);
    for (const el of around) attributes.observe(el, { attributeFilter: HIDING });
  }

  const attributes = new MutationObserver(ask);
  const page = new MutationObserver(ask);
  const onVisible = () => {
    if (!document.hidden) ask();
  };
  page.observe(document.body, { childList: true, subtree: true });
  document.addEventListener("visibilitychange", onVisible);
  look();
  begun = true;

  return {
    get open() {
      return open;
    },
    stop() {
      window.clearTimeout(timer);
      timer = 0;
      page.disconnect();
      attributes.disconnect();
      document.removeEventListener("visibilitychange", onVisible);
    },
  };
}

function isShown(el: Element): boolean {
  if (typeof el.checkVisibility === "function") return el.checkVisibility({ visibilityProperty: true });
  for (let one: Element | null = el; one; one = one.parentElement)
    if (getComputedStyle(one).display === "none") return false;
  return getComputedStyle(el).visibility !== "hidden";
}
