// A project's settings card for its icon and banner: what is shown now (the uploaded picture or the drawn one, with
// the size hint on hover and focus: components/PictureHint.tsx), a
// button that opens the window to choose, crop and save another (components/PictureModal.tsx) and one to go back to
// the drawn one. Someone who may not change them (projects.branding) sees the pictures and a "Details" button that
// opens the same window without controls. The server decides again (src/sudoo/projects/branding.py).

import { useQueryClient } from "@tanstack/react-query";
import { ImageUp, RotateCcw } from "lucide-react";
import { useState } from "react";
import { api, errorText } from "@/api/client";
import { keys } from "@/api/queries";
import type { Project } from "@/api/types";
import { Button } from "@/components/app/basics";
import { useToast } from "@/components/app/overlay";
import { PictureHint, sizeHint } from "@/components/PictureHint";
import { PictureModal } from "@/components/PictureModal";
import { ProjectBanner, ProjectIcon } from "@/components/ProjectArt";
import { useCan } from "@/components/Session";
import { useT } from "@/i18n";
import words from "@/i18n/pictures";
import { pathPart } from "@/lib/path-part";
import type { PictureKind as Kind } from "@/lib/project-art";

/** Whether the caller may change this project's pictures: what the server said for them in this project, else the
 *  role's permission (the demo has no per-project answer). */
export function useCanChangePictures(project: Pick<Project, "can_change_pictures">) {
  const can = useCan();
  return project.can_change_pictures ?? can("projects.branding");
}

export function ProjectPictures({ project }: { project: Project }) {
  const t = useT(words);
  const toast = useToast();
  const client = useQueryClient();
  const editable = useCanChangePictures(project);
  const [busy, setBusy] = useState<Kind | null>(null);
  const [open, setOpen] = useState<Kind | null>(null);
  const refresh = () =>
    Promise.all([
      client.invalidateQueries({ queryKey: keys.project(project.id) }),
      client.invalidateQueries({ queryKey: keys.projects }),
    ]);

  const clear = async (kind: Kind) => {
    setBusy(kind);
    try {
      await api.del(`/projects/${pathPart(project.id)}/images/${pathPart(kind)}`);
      await refresh();
      toast("success", t.removed);
    } catch (error) {
      toast("error", t.notSaved, errorText(error));
    } finally {
      setBusy(null);
    }
  };

  const row = (kind: Kind, label: string, help: string) => {
    const has = !!project.images?.[kind];
    return (
      <div className="settings-row pictures-row" data-kind={kind}>
        <div>
          <div className="name">{label}</div>
          <div className="desc">{help}</div>
        </div>
        <div className="row option-control">
          <PictureHint project={project} kind={kind}>
            {kind === "icon" ? (
              <ProjectIcon project={project} size="lg" />
            ) : (
              <span className="pictures-banner">
                <ProjectBanner project={project} />
              </span>
            )}
          </PictureHint>
          <Button
            size="sm"
            icon={<ImageUp />}
            disabled={busy !== null}
            aria-label={`${editable ? t.change : t.details}: ${label}`}
            onClick={() => setOpen(kind)}
          >
            {editable ? (has ? t.replace : t.upload) : t.details}
          </Button>
          {editable && has && (
            <Button
              size="sm"
              variant="ghost"
              icon={<RotateCcw />}
              disabled={busy !== null}
              onClick={() => void clear(kind)}
            >
              {t.remove}
            </Button>
          )}
        </div>
      </div>
    );
  };

  return (
    <section className="card" data-tour="project-pictures">
      <div className="card-head">
        <h2>{t.title}</h2>
      </div>
      <div className="card-body stack">
        <p className="small muted">{t.text}</p>
        <div className="settings-list card-flush">
          {row("icon", t.icon, sizeHint(t, "icon"))}
          {row("banner", t.banner, sizeHint(t, "banner"))}
        </div>
        {!editable && <p className="small muted">{t.readOnlyNote}</p>}
      </div>
      {open && <PictureModal project={project} kind={open} canChange={editable} onClose={() => setOpen(null)} />}
    </section>
  );
}
