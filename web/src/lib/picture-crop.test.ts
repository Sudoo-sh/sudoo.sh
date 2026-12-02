import { describe, expect, it } from "vitest";
import { CENTRED, cropRect, drawn, encodeWithin, HINTS, isSoft, OUTPUT, RATIO } from "@/lib/picture-crop";
import { artOf, hueOf } from "@/lib/project-art";

describe("which part of a picture is kept", () => {
  it("keeps the biggest part of the shape's ratio, in the middle, at zoom 1", () => {
    expect(cropRect({ width: 2000, height: 1000 }, "icon", CENTRED)).toEqual({ sx: 500, sy: 0, sw: 1000, sh: 1000 });
    expect(cropRect({ width: 2000, height: 1000 }, "banner", CENTRED)).toEqual({ sx: 0, sy: 250, sw: 2000, sh: 500 });
    expect(cropRect({ width: 800, height: 800 }, "banner", CENTRED)).toEqual({ sx: 0, sy: 300, sw: 800, sh: 200 });
  });
  it("zooms in and moves inside the picture, never outside it", () => {
    const rect = cropRect({ width: 1000, height: 1000 }, "icon", { zoom: 2, x: 1, y: 0 });
    expect(rect).toEqual({ sx: 500, sy: 0, sw: 500, sh: 500 });
    const wild = cropRect({ width: 1000, height: 1000 }, "icon", { zoom: 99, x: -5, y: 7 });
    expect(wild.sw).toBe(250);
    expect(wild.sx).toBe(0);
    expect(wild.sy).toBe(750);
    expect(cropRect({ width: 1000, height: 1000 }, "icon", { zoom: Number.NaN, x: Number.NaN, y: 0.5 }).sw).toBe(1000);
  });
  it("keeps the ratio of the shape at every zoom", () => {
    for (const kind of ["icon", "banner"] as const)
      for (const zoom of [1, 1.7, 3]) {
        const { sw, sh } = cropRect({ width: 1234, height: 777 }, kind, { zoom, x: 0.3, y: 0.6 });
        expect(sw / sh).toBeCloseTo(RATIO[kind], 6);
      }
  });
});

describe("a picture that is too small", () => {
  it("is a warning for the part that is kept, at the size the saved picture needs", () => {
    expect(isSoft({ width: 1600, height: 400 }, "banner", CENTRED)).toBe(false);
    expect(isSoft({ width: 1199, height: 300 }, "banner", CENTRED)).toBe(true);
    expect(isSoft({ width: 2000, height: 500 }, "banner", { zoom: 2, x: 0.5, y: 0.5 })).toBe(true);
    expect(isSoft({ width: 300, height: 300 }, "icon", CENTRED)).toBe(false);
    expect(isSoft({ width: 100, height: 100 }, "icon", CENTRED)).toBe(true);
  });
  it("is always saved at a size the server accepts", () => {
    expect(OUTPUT.banner.width).toBeGreaterThanOrEqual(HINTS.banner.min.width);
    expect(OUTPUT.banner.height).toBeGreaterThanOrEqual(HINTS.banner.min.height);
    expect(OUTPUT.banner.width).toBeGreaterThanOrEqual(2 * OUTPUT.banner.height);
    expect(OUTPUT.icon.width).toBe(OUTPUT.icon.height);
  });
});

describe("finding a file within the limit", () => {
  const sized = (bytes: number) => new Blob([new Uint8Array(bytes)]);
  it("takes the first quality that fits, and tells which", async () => {
    const found = await encodeWithin(1000, "icon", async (quality) => sized(quality > 0.8 ? 5000 : 900));
    expect(found?.quality).toBe(0.72);
    expect(found?.scale).toBe(1);
  });
  it("makes the picture smaller when no quality is enough, and gives up with null", async () => {
    const bySize = await encodeWithin(1000, "icon", async (_q, scale) => sized(scale < 0.8 ? 900 : 5000));
    expect(bySize?.scale).toBe(0.7);
    expect(await encodeWithin(10, "icon", async () => sized(5000))).toBeNull();
    expect(await encodeWithin(10, "icon", async () => null)).toBeNull();
  });
  it("never takes a banner below the server's minimum width", async () => {
    const seen: number[] = [];
    await encodeWithin(10, "banner", async (_q, scale) => {
      seen.push(scale);
      return sized(5000);
    });
    expect(Math.min(...seen) * OUTPUT.banner.width).toBeGreaterThanOrEqual(HINTS.banner.min.width);
  });
});

describe("the colours of a drawn picture", () => {
  it("uses the colour of the name unless one is chosen", () => {
    const hue = hueOf("Acme Retail");
    expect(drawn("Acme Retail", null).icon).toBe(artOf("Acme Retail").icon);
    expect(drawn("Acme Retail", null).icon).toContain(`hsl(${hue} `);
    expect(drawn("Acme Retail", 214).icon).toBe("hsl(214 52% 36%)");
    expect(drawn("Acme Retail", 214).initials).toBe("AR");
  });
});

describe("moving and zooming the kept part", () => {
  it("follows the pointer: dragging right shows more of the left, and never leaves the picture", async () => {
    const { dragCrop, zoomCrop, tooSmall } = await import("@/lib/picture-crop");
    const wide = { width: 2000, height: 1000 };
    const moved = dragCrop(wide, "icon", CENTRED, 100, 0, 200);
    expect(moved.x).toBeLessThan(0.5);
    expect(dragCrop(wide, "icon", CENTRED, 100_000, 0, 200).x).toBe(0);
    expect(dragCrop(wide, "icon", CENTRED, 0, 50, 200).y).toBe(0.5); // no room up and down at zoom 1
    expect(zoomCrop(CENTRED, 10).zoom).toBe(4);
    expect(zoomCrop(CENTRED, 0.1).zoom).toBe(1);
    expect(tooSmall({ width: 1100, height: 400 }, "banner")).toBe(true);
    expect(tooSmall({ width: 64, height: 64 }, "icon")).toBe(false);
  });
});
