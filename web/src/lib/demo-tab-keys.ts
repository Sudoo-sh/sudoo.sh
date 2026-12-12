type DemoTab = "instances" | "requests";

export function demoTabForKey(tab: DemoTab, key: string): DemoTab | undefined {
  if (key === "Home") return "instances";
  if (key === "End") return "requests";
  // Either arrow goes to the only other tab, with wraparound in both directions.
  if (key === "ArrowLeft" || key === "ArrowRight") return tab === "instances" ? "requests" : "instances";
}
