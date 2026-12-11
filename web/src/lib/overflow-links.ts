export function linksThatFit(width: number, gap: number, widths: number[], moreWidth: number) {
  if (widths.reduce((a, b) => a + b, 0) + gap * Math.max(0, widths.length - 1) <= width) return widths.length;
  let used = moreWidth;
  let count = 0;
  for (const item of widths) {
    if (used + gap + item > width) break;
    used += gap + item;
    count++;
  }
  return count;
}
