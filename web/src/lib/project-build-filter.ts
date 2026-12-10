import type { Build, Stage } from "@/api/types";

export type BuildResultFilter = "all" | "succeeded" | "failed" | "running";

export function matchingBuilds(branch: string, builds: Build[], filter: string, result: BuildResultFilter): Build[] {
  const query = filter.trim().toLowerCase();
  const named = branch.toLowerCase().includes(query);
  return builds.filter((build) => {
    const { commit, status } = build;
    const matchesResult =
      result === "all" ||
      (result === "succeeded" && (status === "success" || status === "warning")) ||
      (result === "failed" && status === "failed") ||
      (result === "running" && status === "building" && !!build.started_at);
    return (
      matchesResult &&
      (named || [commit?.sha, commit?.full_sha, commit?.subject].some((s) => s?.toLowerCase().includes(query)))
    );
  });
}

export type BuildStageFilter = "all" | Stage;
