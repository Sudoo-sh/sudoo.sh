// The size hint of a project's icon and banner: what size to make it, the formats and the limits (lib/picture-crop.ts
// HINTS, the server's own limits), and the size of the picture it has now. Shown on hover and on keyboard focus.

import { useId, type ReactNode } from "react";
import type { PictureDetails, Project } from "@/api/types";
import { useT } from "@/i18n";
import words from "@/i18n/pictures";
import { HINTS } from "@/lib/picture-crop";
import type { PictureKind } from "@/lib/project-art";

type Words = (typeof words)["en"];

export function sizeHint(t: Words, kind: PictureKind): string {
  const hint = HINTS[kind];
  const formats = t.sizes.list(hint.formats);
  const size = t.sizes.size(hint.kb);
  return kind === "icon"
    ? t.sizes.icon(hint.best.width, hint.best.height, formats, size)
    : t.sizes.banner(hint.best.width, hint.best.height, hint.min.width, hint.min.height, formats, size);
}

export function currentSize(t: Words, details: PictureDetails | null | undefined): string {
  if (!details) return t.sizes.nowDrawn;
  const size = t.sizes.size(Math.max(1, Math.round(details.bytes / 1024)));
  return details.width ? t.sizes.now(details.width, details.height, size) : t.sizes.nowSvg(size);
}

/** `children` (the icon or the banner) focusable, with the size hint on hover and focus. */
export function PictureHint({
  project,
  kind,
  children,
}: {
  project: Pick<Project, "image_details">;
  kind: PictureKind;
  children: ReactNode;
}) {
  const t = useT(words);
  const id = useId();
  return (
    <span
      className="picture-hint"
      tabIndex={0}
      role="img"
      aria-label={t.sizes.label(kind === "icon" ? t.icon : t.banner)}
      aria-describedby={id}
      data-kind={kind}
    >
      {children}
      <span role="tooltip" id={id} className="pl-tip">
        {sizeHint(t, kind)} {currentSize(t, project.image_details?.[kind])}
      </span>
    </span>
  );
}
