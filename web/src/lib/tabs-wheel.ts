// A row of tabs (.tabs) longer than its width scrolls sideways, but a mouse wheel scrolls up and down and the row's
// scroll bar is hidden: with a mouse the tabs past the edge could not be reached. Over such a row the wheel now
// scrolls it sideways, towards the end of the row in either reading direction. A trackpad's sideways gesture and a
// row that fits are left alone. Installed once for the whole app (main.tsx).

/** Listen for the wheel on the document; returns the function that stops listening. */
export function installTabsWheel(root: Document = document): () => void {
  const onWheel = (event: WheelEvent) => {
    if (Math.abs(event.deltaX) >= Math.abs(event.deltaY)) return; // already sideways (a trackpad)
    const tabs = (event.target as Element | null)?.closest?.(".tabs");
    if (!(tabs instanceof HTMLElement) || tabs.scrollWidth <= tabs.clientWidth) return;
    const rtl = getComputedStyle(tabs).direction === "rtl" || tabs.dir === "rtl";
    tabs.scrollLeft += rtl ? -event.deltaY : event.deltaY;
    event.preventDefault();
  };
  root.addEventListener("wheel", onWheel, { passive: false });
  return () => root.removeEventListener("wheel", onWheel);
}
