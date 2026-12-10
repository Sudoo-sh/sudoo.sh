// The project list's count tabs (All / Ready / Building / Needs attention). Each is worked out from what the list
// already holds for the viewer: the production state, the project's own attention list and its newest build.
import type { Project } from "@/api/types";

export const PROJECT_BUCKETS = ["all", "ready", "building", "attention"] as const;
export type ProjectBucket = (typeof PROJECT_BUCKETS)[number];

interface Row {
  project: Pick<Project, "attention" | "last_deploy">;
  state: "live" | "updating" | "failed" | "paused" | "off" | "none";
}

/** Whether something needs a person: a failed update, a stopped production, hand-made changes or a failed build. */
export function needsAttention(row: Row): boolean {
  return (
    row.state === "failed" ||
    row.state === "paused" ||
    row.state === "off" ||
    (row.project.attention?.length ?? 0) > 0 ||
    row.project.last_deploy?.status === "failed"
  );
}

export function inBucket(row: Row, bucket: ProjectBucket): boolean {
  switch (bucket) {
    case "all":
      return true;
    case "ready":
      return row.state === "live" && !needsAttention(row);
    case "building":
      return row.state === "updating" || row.project.last_deploy?.status === "building";
    case "attention":
      return needsAttention(row);
  }
}

export function bucketCounts(rows: Row[]): Record<ProjectBucket, number> {
  const counts = { all: 0, ready: 0, building: 0, attention: 0 };
  for (const row of rows) for (const bucket of PROJECT_BUCKETS) if (inBucket(row, bucket)) counts[bucket]++;
  return counts;
}
