// A project's icon and banner: the uploaded picture when it has one, else the drawn one (lib/project-art.ts).
// The box has its size from the start, so nothing moves when a picture arrives; a picture that fails to load falls
// back to the drawn one.

import { useState } from "react";
import type { Project } from "@/api/types";
import { artOf, initialsOf } from "@/lib/project-art";

type Size = "sm" | "md" | "lg";

export function ProjectIcon({ project, size = "md" }: { project: Pick<Project, "name" | "images">; size?: Size }) {
  const [failed, setFailed] = useState(false);
  const url = project.images?.icon;
  return url && !failed ? (
    <img
      className="pa-icon"
      data-size={size}
      src={url}
      alt=""
      width={48}
      height={48}
      loading="lazy"
      onError={() => setFailed(true)}
    />
  ) : (
    <span className="pa-icon pa-drawn" data-size={size} aria-hidden style={{ background: artOf(project.name).icon }}>
      <bdi>{initialsOf(project.name)}</bdi>
    </span>
  );
}

export function ProjectBanner({ project }: { project: Pick<Project, "name" | "images"> }) {
  const [failed, setFailed] = useState(false);
  const url = project.images?.banner;
  return url && !failed ? (
    <img className="pa-banner" src={url} alt="" loading="lazy" onError={() => setFailed(true)} />
  ) : (
    <span className="pa-banner pa-drawn" aria-hidden style={{ background: artOf(project.name).banner }} />
  );
}
