// Giving a plain project a repository (POST /projects/<id>/connect-repository, web/v1/projects.py, projects/connect.py):
// the button of the project's page and its dialog. The project's instances are not touched: they keep running plain
// Odoo; new instances and branches of the project come from the repository. Workspace projects never show it.

import { CircleHelp, FolderGit2 } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router";
import { api, errorText } from "@/api/client";
import { keys, useCall } from "@/api/queries";
import type { Project } from "@/api/types";
import { RepositoryStatus } from "@/components/ConnectRepository";
import { RepositoryInput } from "@/components/RepositoryInput";
import { Tour } from "@/components/Tour";
import { Button, Callout, Field } from "@/components/app/basics";
import { Modal, useToast } from "@/components/app/overlay";
import { useT } from "@/i18n";
import words from "@/i18n/project-connect";
import { PROJECT_CONNECT_TOUR, askTour } from "@/lib/tour";

export function ProjectConnect({ project }: { project: Pick<Project, "id" | "name"> }) {
  const t = useT(words);
  const toast = useToast();
  const [open, setOpen] = useState(false);
  const [repository, setRepository] = useState("");
  const [problem, setProblem] = useState<string | null>(null);
  const connect = useCall(
    () => api.post(`/projects/${encodeURIComponent(project.id)}/connect-repository`, { repository: repository.trim() }),
    [keys.project(project.id), keys.projects, keys.instances],
  );
  const close = () => {
    setOpen(false);
    setProblem(null);
  };
  return (
    <>
      <Tour def={PROJECT_CONNECT_TOUR} />
      <span className="row" data-tour="project-connect">
        <Button size="sm" variant="ghost" icon={<FolderGit2 />} onClick={() => setOpen(true)}>
          {t.button}
        </Button>
        <Button
          size="sm"
          variant="ghost"
          icon={<CircleHelp />}
          aria-label={t.help}
          onClick={() => askTour(PROJECT_CONNECT_TOUR.id)}
        />
      </span>
      {open && (
        <Modal
          title={t.title}
          description={project.name}
          onClose={close}
          footer={
            <>
              <Button onClick={close}>{t.cancel}</Button>
              <Button
                variant="primary"
                icon={<FolderGit2 />}
                disabled={repository.trim().length < 3}
                loading={connect.isPending}
                onClick={() =>
                  connect.mutate(undefined, {
                    onSuccess: () => {
                      toast("success", t.connected);
                      close();
                    },
                    onError: (e) => setProblem(errorText(e)),
                  })
                }
              >
                {t.connect}
              </Button>
            </>
          }
        >
          <div className="stack">
            <p className="small muted">{t.text}</p>
            <Field label={t.repository} hint={t.hint} error={problem ?? undefined}>
              <RepositoryInput
                value={repository}
                invalid={Boolean(problem) || undefined}
                onChange={(value) => {
                  setRepository(value);
                  setProblem(null);
                }}
                onPick={(found) => {
                  setRepository(found.url);
                  setProblem(null);
                }}
              />
            </Field>
            <RepositoryStatus address={repository} />
            <Callout tone="info">{t.keeps}</Callout>
          </div>
        </Modal>
      )}
    </>
  );
}

/** The instances of plain Odoo of a project that has a repository now: they have no branch, so they are listed here,
 *  apart from the branches. */
export function PlainInstances({ names, odoo }: { names: string[] | undefined; odoo: boolean }) {
  const t = useT(words);
  if (!names?.length) return null;
  return (
    <span className="row-wrap small" data-testid="plain-instances">
      <span className="muted">{odoo ? t.plainInstances : t.instances}</span>
      {names.map((name) => (
        <Link key={name} to={`/i/${encodeURIComponent(name)}`} viewTransition dir="ltr" className="mono">
          {name}
        </Link>
      ))}
    </span>
  );
}
