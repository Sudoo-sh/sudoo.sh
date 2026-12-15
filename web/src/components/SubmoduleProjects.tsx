// Projects allowed as submodules (PUT /projects/<id>/submodule-projects; projects/submodule_projects.py): the other
// projects whose repository this project's code may use as a git submodule. The server checks that whoever adds a
// project may manage this one and has access to the whole of the other one; a listed project the reader does not see
// stays listed, by id only, and is kept when the list is saved. A link to #submodule-projects (the button of a
// failed download, components/WhyItFailed.tsx) brings the card into view.

import { useQueryClient } from "@tanstack/react-query";
import { FolderGit2, Plus, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { useLocation } from "react-router";
import { api, errorText } from "@/api/client";
import { keys, useProjects } from "@/api/queries";
import type { ProjectDetail } from "@/api/types";
import { Button } from "@/components/app/basics";
import { Modal, useToast } from "@/components/app/overlay";
import { Checkbox } from "@/components/ui/checkbox";
import { useT } from "@/i18n";
import common from "@/i18n/common";
import words from "@/i18n/submodule-projects";

export const SUBMODULE_PROJECTS_ANCHOR = "submodule-projects";

/** The ids sent when one is removed or the picked ones are saved: hidden ones always stay. */
export function nextList(current: { id: string; hidden: boolean }[], picked: string[]): string[] {
  const hidden = current.filter((p) => p.hidden).map((p) => p.id);
  return [...new Set([...picked, ...hidden])];
}

export function SubmoduleProjects({ project, editable }: { project: ProjectDetail; editable: boolean }) {
  const t = useT(words);
  const c = useT(common).common;
  const toast = useToast();
  const client = useQueryClient();
  const location = useLocation();
  const card = useRef<HTMLElement>(null);
  const listed = project.submodule_projects ?? [];
  const all = useProjects().data?.projects ?? [];
  const others = all.filter((p) => p.id !== project.id);
  const [open, setOpen] = useState(false);
  const [picked, setPicked] = useState<string[]>([]);
  const [saving, setSaving] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);

  useEffect(() => {
    if (location.hash === `#${SUBMODULE_PROJECTS_ANCHOR}`)
      card.current?.scrollIntoView({ block: "start", behavior: "smooth" });
  }, [location.hash]);

  const send = async (ids: string[]) => {
    setSaving(true);
    setProblem(null);
    try {
      await api.put(`/projects/${encodeURIComponent(project.id)}/submodule-projects`, { projects: ids });
      await Promise.all([
        client.invalidateQueries({ queryKey: keys.project(project.id) }),
        client.invalidateQueries({ queryKey: keys.projects }),
      ]);
      toast("success", t.saved);
      return true;
    } catch (error) {
      setProblem(errorText(error));
      return false;
    } finally {
      setSaving(false);
    }
  };
  const toggle = (id: string, on: boolean) => setPicked(on ? [...picked, id] : picked.filter((x) => x !== id));

  return (
    <section className="card" id={SUBMODULE_PROJECTS_ANCHOR} ref={card} data-tour="submodule-projects">
      <div className="card-head">
        <h2 className="spacer">{t.title}</h2>
        {editable && (
          <Button
            size="sm"
            icon={<Plus />}
            onClick={() => {
              setPicked(listed.filter((p) => !p.hidden).map((p) => p.id));
              setProblem(null);
              setOpen(true);
            }}
          >
            {listed.length ? t.edit : t.add}
          </Button>
        )}
      </div>
      <div className="card-body stack-sm">
        <p className="small muted">{t.text}</p>
        {listed.length ? (
          <ul className="submodule-projects stack-sm">
            {listed.map((p) => (
              <li key={p.id} className="row small">
                <FolderGit2 size={16} aria-hidden />
                <span className="spacer truncate">
                  {p.hidden ? (
                    <span className="muted">{t.hidden}</span>
                  ) : (
                    <>
                      <bdi>{p.name}</bdi>
                      {p.repository && (
                        <span className="muted">
                          {" "}
                          · <bdi dir="ltr">{p.repository}</bdi>
                        </span>
                      )}
                    </>
                  )}
                </span>
                {editable && (
                  <Button
                    size="sm"
                    variant="ghost"
                    icon={<X />}
                    disabled={saving}
                    aria-label={t.removeLabel(p.name ?? p.id)}
                    title={t.remove}
                    onClick={() => void send(listed.map((x) => x.id).filter((id) => id !== p.id))}
                  />
                )}
              </li>
            ))}
          </ul>
        ) : (
          <p className="small">{t.none}</p>
        )}
        <p className="xsmall faint">{t.warning}</p>
        {problem && !open && (
          <p className="small field-error" role="alert">
            {problem}
          </p>
        )}
      </div>
      {open && (
        <Modal
          title={t.modalTitle}
          description={t.modalText}
          onClose={() => setOpen(false)}
          footer={
            <>
              <Button variant="ghost" onClick={() => setOpen(false)} disabled={saving}>
                {c.cancel}
              </Button>
              <Button
                variant="primary"
                loading={saving}
                onClick={() => void send(nextList(listed, picked)).then((done) => done && setOpen(false))}
              >
                {t.save}
              </Button>
            </>
          }
        >
          <div className="stack-sm">
            {others.length ? (
              others.map((p) => (
                <label key={p.id} className="pin-row">
                  <Checkbox checked={picked.includes(p.id)} onCheckedChange={(on) => toggle(p.id, on === true)} />
                  <span>
                    <bdi>{p.name}</bdi>
                    {p.repository && (
                      <span className="muted">
                        {" "}
                        · <bdi dir="ltr">{p.repository.full_name}</bdi>
                      </span>
                    )}
                  </span>
                </label>
              ))
            ) : (
              <p className="small muted">{t.noOthers}</p>
            )}
            <p className="xsmall faint">{t.warning}</p>
            {problem && (
              <p className="small field-error" role="alert">
                {problem}
              </p>
            )}
          </div>
        </Modal>
      )}
    </section>
  );
}
