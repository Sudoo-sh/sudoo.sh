// A project's settings card for its icon and banner: what is shown now (the uploaded picture or the drawn one), a
// button to upload another and one to go back to the drawn one. The browser checks the size and the kind of file
// first so a wrong choice is answered at once; the server checks again by the file's own bytes (projects/images.py).

import { useQueryClient } from "@tanstack/react-query";
import { ImageUp, RotateCcw } from "lucide-react";
import { useRef, useState } from "react";
import { ApiError, csrfHeaders, errorText } from "@/api/client";
import { api } from "@/api/client";
import { keys } from "@/api/queries";
import type { Project } from "@/api/types";
import { Button } from "@/components/app/basics";
import { useToast } from "@/components/app/overlay";
import { ProjectBanner, ProjectIcon } from "@/components/ProjectArt";
import { useT } from "@/i18n";
import { PICTURE_LIMIT, pictureProblem, type PictureKind as Kind } from "@/lib/project-art";
import words from "@/i18n/pictures";

export function ProjectPictures({ project, editable }: { project: Project; editable: boolean }) {
  const t = useT(words);
  const toast = useToast();
  const client = useQueryClient();
  const [busy, setBusy] = useState<Kind | null>(null);
  const inputs = { icon: useRef<HTMLInputElement>(null), banner: useRef<HTMLInputElement>(null) };
  const refresh = () =>
    Promise.all([
      client.invalidateQueries({ queryKey: keys.project(project.id) }),
      client.invalidateQueries({ queryKey: keys.projects }),
    ]);
  const kindWord = { icon: t.icon.toLowerCase(), banner: t.banner.toLowerCase() };

  const send = async (kind: Kind, file: File) => {
    const problem = pictureProblem(kind, file);
    if (problem) {
      toast(
        "error",
        t.notSaved,
        problem === "tooBig" ? t.tooBig(kindWord[kind], PICTURE_LIMIT[kind] / 1024) : t.wrongType,
      );
      return;
    }
    setBusy(kind);
    try {
      const response = await fetch(`/api/v1/projects/${project.id}/images/${kind}`, {
        method: "PUT",
        headers: { "Content-Type": "application/octet-stream", Accept: "application/json", ...csrfHeaders() },
        credentials: "same-origin",
        body: file,
      });
      const json = await response.json().catch(() => ({}));
      if (!response.ok) throw new ApiError(response.status, json.detail ?? response.statusText);
      await refresh();
      toast("success", t.uploaded);
    } catch (error) {
      toast("error", t.notSaved, errorText(error));
    } finally {
      setBusy(null);
    }
  };

  const clear = async (kind: Kind) => {
    setBusy(kind);
    try {
      await api.del(`/projects/${project.id}/images/${kind}`);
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
          {kind === "icon" ? (
            <ProjectIcon project={project} size="lg" />
          ) : (
            <div className="pictures-banner">
              <ProjectBanner project={project} />
            </div>
          )}
          {editable && (
            <>
              <input
                ref={inputs[kind]}
                type="file"
                hidden
                accept={kind === "icon" ? "image/png,image/jpeg,image/svg+xml" : "image/png,image/jpeg,image/webp"}
                onChange={(event) => {
                  const file = event.target.files?.[0];
                  event.target.value = "";
                  if (file) void send(kind, file);
                }}
              />
              <Button
                size="sm"
                icon={<ImageUp />}
                disabled={busy !== null}
                onClick={() => inputs[kind].current?.click()}
              >
                {has ? t.replace : t.upload}
              </Button>
              {has && (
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
            </>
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
          {row("icon", t.icon, t.iconHelp)}
          {row("banner", t.banner, t.bannerHelp)}
        </div>
      </div>
    </section>
  );
}
