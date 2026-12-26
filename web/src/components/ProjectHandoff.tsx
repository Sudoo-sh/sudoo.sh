// A project's Handoff card (src/sudoo/web/v1/ownership.py): download its signed handoff pack, and hand the project to
// another account after typing its name.

import { useQuery } from "@tanstack/react-query";
import { Download, UserRoundCheck } from "lucide-react";
import { useState } from "react";
import { api, errorText } from "@/api/client";
import { useCall } from "@/api/queries";
import type { ProjectDetail, ProjectOwner } from "@/api/types";
import { useT } from "@/i18n";
import common from "@/i18n/common";
import words from "@/i18n/readiness";
import { pathPart } from "@/lib/path-part";
import { Button, Field } from "./app/basics";
import { Modal, useToast } from "./app/overlay";
import { useCan } from "./Session";
import { Input } from "./ui/input";

const ownerKey = (id: string) => ["project-owner", id] as const;

export function ProjectHandoff({ project }: { project: ProjectDetail }) {
  const t = useT(words).handoff;
  const c = useT(common).common;
  const can = useCan();
  const toast = useToast();
  const [open, setOpen] = useState(false);
  const [account, setAccount] = useState("");
  const [confirm, setConfirm] = useState("");
  const { data } = useQuery({
    queryKey: ownerKey(project.id),
    queryFn: () => api.get<ProjectOwner>(`/projects/${pathPart(project.id)}/owner`),
  });
  const transfer = useCall(
    () => api.put<ProjectOwner>(`/projects/${pathPart(project.id)}/owner`, { owner: account.trim(), confirm }),
    [ownerKey(project.id)],
  );
  if (!data) return null;
  const mayDownload = data.handoff_export && can("projects.manage");
  if (!mayDownload && !data.may_transfer) return null;
  return (
    <section className="card">
      <div className="card-head">
        <h2>{t.title}</h2>
        <span className="sub">
          {t.owner}: {data.owner ?? "—"}
        </span>
      </div>
      <div className="card-body stack">
        <p className="small muted">{project.repository ? t.text : t.textAlone}</p>
        <div className="row-wrap">
          {mayDownload && (
            <Button asChild size="sm">
              <a href={`/api/v1/projects/${pathPart(project.id)}/handoff`} download>
                <Download /> {t.download}
              </a>
            </Button>
          )}
          {data.may_transfer && (
            <Button size="sm" icon={<UserRoundCheck />} onClick={() => setOpen(true)}>
              {t.transfer}
            </Button>
          )}
        </div>
      </div>
      {open && (
        <Modal
          title={t.transferTitle}
          description={t.transferText}
          onClose={() => setOpen(false)}
          footer={
            <>
              <Button onClick={() => setOpen(false)}>{c.cancel}</Button>
              <Button
                variant="danger"
                disabled={!account.trim() || confirm !== project.name}
                loading={transfer.isPending}
                onClick={() =>
                  transfer.mutate(undefined, {
                    onSuccess: () => {
                      toast("success", t.transferred);
                      setOpen(false);
                    },
                    onError: (e) => toast("error", t.notTransferred, errorText(e)),
                  })
                }
              >
                {t.transfer}
              </Button>
            </>
          }
        >
          <div className="stack">
            <Field label={t.account}>
              <Input dir="ltr" value={account} onChange={(e) => setAccount(e.target.value)} />
            </Field>
            <Field label={t.confirm} hint={project.name}>
              <Input value={confirm} onChange={(e) => setConfirm(e.target.value)} />
            </Field>
          </div>
        </Modal>
      )}
    </section>
  );
}
