// The first tab of a project without a repository: its instances. Such a project has no branches and no builds, so what
// belongs to it is listed directly, whatever its instances run. A project of plain Odoo can be given a repository here
// (ProjectConnect); an application whose code is a set of apps has none.

import { ArrowUpRight, Boxes, Plus } from "lucide-react";
import { Link } from "react-router";
import { isTrashed, useFrameworks, useInstances } from "@/api/queries";
import type { Instance, ProjectDetail } from "@/api/types";
import { useT } from "@/i18n";
import words from "@/i18n/project-connect";
import { kindOf, versionOf } from "@/lib/runs";
import { AppProjectConnect, takesRepositoryApp } from "@/components/AppProject";
import { ProjectConnect } from "./ProjectConnect";
import { STAGE_ORDER, StageTag } from "./StageTag";
import { Button, Empty, Skeleton, Status, Tag } from "./app/basics";

export function ProjectInstances({
  project,
  mayCreate,
  mayConnect,
}: {
  project: ProjectDetail;
  mayCreate: boolean;
  mayConnect: boolean;
}) {
  const t = useT(words);
  const { data, isPending } = useInstances();
  const { data: frameworks } = useFrameworks();
  const names = new Set(project.instances.names);
  const members = (data ?? [])
    .filter((one) => names.has(one.name))
    .sort((a, b) => STAGE_ORDER[a.stage] - STAGE_ORDER[b.stage] || a.name.localeCompare(b.name));
  // a project of Odoo that exists gets its instances also while Odoo is switched off for new ones
  const offered = !!project.odoo || !!frameworks?.some((one) => one.id === project.framework && one.offered);
  const create = mayCreate && offered && (
    <Button asChild variant="primary" size="sm">
      <Link to={`/new?project=${encodeURIComponent(project.id)}`} viewTransition>
        <Plus /> {t.newInstance}
      </Link>
    </Button>
  );
  return (
    <div className="stack tab-panel">
      <section className="card" aria-label={t.instances} data-testid="project-instances">
        {isPending && names.size ? (
          <div className="card-body">
            <Skeleton height={104} />
          </div>
        ) : !members.length ? (
          <Empty icon={<Boxes />} title={t.none} action={create || undefined}>
            {t.noneText}
          </Empty>
        ) : (
          <>
            <div className="card-head">
              <Boxes />
              <h2 className="spacer">{t.instances}</h2>
              {create}
            </div>
            <ul className="project-instances">
              {members.map((one) => (
                <InstanceRow key={one.name} instance={one} />
              ))}
            </ul>
          </>
        )}
      </section>
      {mayConnect && !project.odoo && takesRepositoryApp(project) && (
        <div className="row-wrap small muted">
          <span>{t.noRepository}</span>
          <AppProjectConnect project={project} />
        </div>
      )}
      {mayConnect && project.odoo && (
        <div className="row-wrap small muted">
          <span>{t.noRepository}</span>
          <ProjectConnect project={project} />
        </div>
      )}
    </div>
  );
}

function InstanceRow({ instance }: { instance: Instance }) {
  const t = useT(words);
  const ended = isTrashed(instance); // in the trash: extending it brings it back
  const open = instance.url && !ended && instance.status !== "switched_off";
  return (
    <li>
      <div className="pi-name">
        <Link to={`/i/${encodeURIComponent(instance.name)}`} viewTransition>
          <bdi dir="ltr">{instance.name}</bdi>
        </Link>
        {instance.url && !ended && (
          <bdi dir="ltr" className="xsmall faint truncate">
            {instance.url.replace(/^https?:\/\//, "")}
          </bdi>
        )}
      </div>
      <div className="pi-facts row-wrap">
        <StageTag stage={instance.stage} />
        <Tag mono>{versionOf(instance)}</Tag>
        <Tag>{kindOf(instance)}</Tag>
        {ended ? <Tag tone="caution">{t.ended}</Tag> : <Status status={instance.status} />}
      </div>
      {open && (
        <Button asChild size="sm" className="pi-open">
          <a href={instance.url!} target="_blank" rel="noreferrer" aria-label={t.openLabel(instance.name)}>
            {t.open} <ArrowUpRight className="flip-rtl" />
          </a>
        </Button>
      )}
    </li>
  );
}
