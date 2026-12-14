// The Activity tab of an instance's page (pages/Instance.tsx): its jobs, newest first; a job opens in the drawer.

import { Layers } from "lucide-react";
import { useJobs } from "@/api/queries";
import { type Job } from "@/api/types";
import { Empty, Progress, Skeleton, Status } from "@/components/app/basics";
import { useT } from "@/i18n";
import words from "@/i18n/instance";
import { jobTitle } from "@/i18n/jobs";
import failureWords from "@/i18n/failure";
import { submoduleText } from "@/components/WhyItFailed";
import { ago, elapsed } from "@/lib/format";

function JobRow({ job, onOpen }: { job: Job; onOpen: (id: string) => void }) {
  const t = useT(words).activity;
  const fw = useT(failureWords);
  return (
    <button className="job-row" onClick={() => onOpen(job.id)}>
      <Status status={job.status} />
      <div style={{ minWidth: 0 }}>
        <div className="truncate">{jobTitle(job.action)}</div>
        <div className="xsmall faint">
          <bdi>{job.instance}</bdi> · <bdi>{job.requested_by}</bdi> · {ago(job.started_at)}
          {job.finished_at && t.took(elapsed(job.started_at, job.finished_at))}
        </div>
        {job.error && (
          <div className="xsmall" style={{ color: "var(--negative)" }}>
            {job.failure?.submodule ? submoduleText(fw, job.failure.submodule).reason : job.error}
          </div>
        )}
      </div>
      <Progress value={job.progress_percent} status={job.status} />
    </button>
  );
}

export function JobList({ jobs, onOpen }: { jobs: Job[] | undefined; onOpen: (id: string) => void }) {
  const t = useT(words).activity;
  if (!jobs)
    return (
      <div className="card-body">
        <Skeleton height={120} />
      </div>
    );
  if (!jobs.length)
    return (
      <Empty icon={<Layers />} title={t.emptyTitle}>
        {t.emptyText}
      </Empty>
    );
  return (
    <>
      {jobs.map((job) => (
        <JobRow key={job.id} job={job} onOpen={onOpen} />
      ))}
    </>
  );
}

export function ActivityTab({ name, onOpen }: { name: string; onOpen: (id: string) => void }) {
  const { data: jobs } = useJobs(name);
  return (
    <div className="card">
      <JobList jobs={jobs} onOpen={onOpen} />
    </div>
  );
}

// ---------------------------------------------------------------- code
