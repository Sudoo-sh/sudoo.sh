// The maths and the choices behind the picture window (components/PictureModal.tsx): the fixed shapes of a project's
// icon and banner, which part of a chosen picture is kept, the sizes it is saved at, the colours of a drawn picture
// and the search for a file small enough for the server's limits (src/sudoo/projects/images.py). No browser calls
// are made here, so all of it is checked in plain tests.

import { hueOf, initialsOf, type PictureKind } from "@/lib/project-art";

export type Size = { width: number; height: number };

/** Width over height of each picture: a square icon and a banner four times as wide as it is tall. */
export const RATIO: Record<PictureKind, number> = { icon: 1, banner: 4 };

/** What is saved: always this size, so a banner is never below the server's minimum (1200 x 300). */
export const OUTPUT: Record<PictureKind, Size> = {
  icon: { width: 512, height: 512 },
  banner: { width: 1600, height: 400 },
};

/** Below this many pixels of the chosen picture, the saved one is stretched and looks soft: a warning, not an error. */
export const SOFT_BELOW: Record<PictureKind, Size> = {
  icon: { width: 256, height: 256 },
  banner: { width: 1200, height: 300 },
};

export const ZOOM_MAX = 4;

/** Zoom from 1 (the whole picture, as much as fits the shape) to ZOOM_MAX; x and y from 0 to 1 are where the kept
 *  part sits in the room that is left (0.5: in the middle). */
export type Crop = { zoom: number; x: number; y: number };
export const CENTRED: Crop = { zoom: 1, x: 0.5, y: 0.5 };

const clamp = (value: number, low: number, high: number) =>
  Number.isFinite(value) ? Math.min(high, Math.max(low, value)) : low;

/** The part of a picture of size `source` that is kept, in its own pixels. */
export function cropRect(
  source: Size,
  kind: PictureKind,
  crop: Crop,
): { sx: number; sy: number; sw: number; sh: number } {
  const ratio = RATIO[kind];
  const wide = source.width / source.height > ratio;
  const baseH = wide ? source.height : source.width / ratio;
  const baseW = baseH * ratio;
  const zoom = clamp(crop.zoom, 1, ZOOM_MAX);
  const sw = baseW / zoom;
  const sh = baseH / zoom;
  return {
    sx: (source.width - sw) * clamp(crop.x, 0, 1),
    sy: (source.height - sh) * clamp(crop.y, 0, 1),
    sw,
    sh,
  };
}

/** Whether the kept part has fewer pixels than the saved picture needs to look sharp (a warning, never an error). */
export function isSoft(source: Size, kind: PictureKind, crop: Crop): boolean {
  const { sw, sh } = cropRect(source, kind, crop);
  return sw < SOFT_BELOW[kind].width || sh < SOFT_BELOW[kind].height;
}

/** The server's limits (projects/images.py; tests/test_project_list_extras.py checks they match), as the window and
 *  the size hint on the icon and banner show them: the size to make it, the formats, the bytes and the minimum. */
export const HINTS: Record<PictureKind, { kb: number; formats: string[]; min: Size; best: Size }> = {
  icon: { kb: 256, formats: ["PNG", "WebP", "JPG", "SVG"], min: { width: 64, height: 64 }, best: OUTPUT.icon },
  banner: { kb: 1024, formats: ["PNG", "WebP", "JPG"], min: { width: 1200, height: 300 }, best: OUTPUT.banner },
};

/** The biggest file the window reads (it is resized before sending, so only reading it is limited). */
export const MAX_SOURCE_BYTES = 30 * 1024 * 1024;

/** Whether a chosen picture is below the minimum the hint names (the whole picture, before cropping). */
export const tooSmall = (source: Size, kind: PictureKind) =>
  source.width < HINTS[kind].min.width || source.height < HINTS[kind].min.height;

/** The crop after dragging the picture by (dx, dy) pixels of a preview `shown` pixels wide: the picture follows the
 *  pointer, so the kept part moves the other way; it never leaves the picture. */
export function dragCrop(source: Size, kind: PictureKind, crop: Crop, dx: number, dy: number, shown: number): Crop {
  const { sw, sh } = cropRect(source, kind, crop);
  const perPixel = shown > 0 ? sw / shown : 0;
  const roomX = source.width - sw;
  const roomY = source.height - sh;
  const x = roomX > 0 ? clamp(crop.x - (dx * perPixel) / roomX, 0, 1) : crop.x;
  const y = roomY > 0 ? clamp(crop.y - (dy * perPixel) / roomY, 0, 1) : crop.y;
  return { ...crop, x, y };
}

/** The crop after a zoom step (a wheel turn or a key): `factor` above 1 zooms in, kept between 1 and ZOOM_MAX. */
export const zoomCrop = (crop: Crop, factor: number): Crop => ({
  ...crop,
  zoom: clamp(crop.zoom * factor, 1, ZOOM_MAX),
});

const QUALITIES = [0.92, 0.82, 0.72, 0.62, 0.5, 0.4];
const SCALES = [1, 0.85, 0.7, 0.55];

/** The first attempt that fits `limit` bytes: the quality goes down first, then the size (never below the banner's
 *  minimum, which the server checks again). `encode` returns null when the browser cannot make that file. */
export async function encodeWithin(
  limit: number,
  kind: PictureKind,
  encode: (quality: number, scale: number) => Promise<Blob | null>,
): Promise<{ blob: Blob; quality: number; scale: number } | null> {
  const floor = kind === "banner" ? HINTS.banner.min.width / OUTPUT.banner.width : 0;
  for (const scale of SCALES) {
    if (scale < floor) break;
    for (const quality of QUALITIES) {
      const blob = await encode(quality, scale);
      if (blob && blob.size > 0 && blob.size <= limit) return { blob, quality, scale };
    }
  }
  return null;
}

/** Colours to draw with: the hue of the name (null) or a chosen one. */
export const HUES: { id: string; hue: number }[] = [
  { id: "red", hue: 2 },
  { id: "orange", hue: 28 },
  { id: "yellow", hue: 46 },
  { id: "green", hue: 140 },
  { id: "teal", hue: 176 },
  { id: "blue", hue: 214 },
  { id: "purple", hue: 268 },
  { id: "pink", hue: 328 },
];

/** The colours and letters drawn for a project without a picture of its own: the same as lib/project-art.ts draws,
 *  with the hue chosen or the one of its name (null). */
export function drawn(name: string, hue: number | null) {
  const h = hue ?? hueOf(name);
  return {
    icon: `hsl(${h} 52% 36%)`,
    from: `hsl(${h} 70% 62% / 0.34)`,
    to: `hsl(${(h + 38) % 360} 70% 58% / 0.22)`,
    initials: initialsOf(name),
  };
}
