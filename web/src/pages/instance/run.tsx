// Running an instance's actions (pages/Instance.tsx and the branch commands): the request, its job opening in the
// drawer, the toast when a quiet action ends, and how the last action it started ended (its button says so for a
// moment: "Restarted").

import { useEffect, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api, errorText } from "@/api/client";
import { keys, useCall } from "@/api/queries";
import { isWaiting, type Job, type WaitingRequest } from "@/api/types";
import { pathPart } from "@/lib/path-part";
import { ended, opensDrawer } from "@/lib/quiet-actions";
import { useToast } from "@/components/app/overlay";
import { useT } from "@/i18n";
import words from "@/i18n/instance";
import queueWords from "@/i18n/capacity-queue";
import deployQueueWords from "@/i18n/deploy-queue";

type Action = { action: string; body?: Record<string, unknown>; title: string };

export function useRun(name: string, openJob: (id: string) => void) {
  const toast = useToast();
  const t = useT(words).run;
  const q = useT(queueWords);
  const d = useT(deployQueueWords);
  // the job of the action started here, followed until it ends; for a quiet action (lib/quiet-actions.ts) the drawer
  // opens only if it fails
  const [watched, setWatched] = useState<{ id: string; action: string } | null>(null);
  const [finished, setFinished] = useState<{ id: string; action: string; ok: boolean } | null>(null);
  const { data: outcome } = useQuery({
    queryKey: keys.job(watched?.id ?? ""),
    queryFn: () => api.get<Job>(`/jobs/${pathPart(watched!.id)}`),
    enabled: !!watched,
    // the live stream updates it; asking again now and then covers a stream that is not connected
    refetchInterval: (query) => (ended(query.state.data?.status) ? false : 3000),
  });
  useEffect(() => {
    if (!watched || !outcome || outcome.id !== watched.id || !ended(outcome.status)) return;
    setWatched(null);
    setFinished({ id: outcome.id, action: watched.action, ok: outcome.status === "success" });
    // why it failed (a paused instance shows in its status); an action that opened the drawer shows it there already
    if (outcome.status === "failed" && !opensDrawer(watched.action)) openJob(outcome.id);
  }, [watched, outcome, openJob]);
  const call = useCall(
    async ({ action, body, title }: Action) => {
      try {
        const job = await api.post<Job | WaitingRequest>(
          `/instances/${pathPart(name)}/actions/${pathPart(action)}`,
          body ?? {},
        );
        if (isWaiting(job) && job.kind === "deploy") {
          // a seamless update with no room on the server for its second copy: it waits in the deploy queue
          toast("success", d.queued(name, job.position), d.queuedText);
          return job;
        }
        if (isWaiting(job)) {
          // over a running limit with CAPACITY_QUEUE on: the request waits in line instead of being refused
          toast("success", q.queued(name, job.position), q.queuedText);
          return job;
        }
        toast("success", t.started(title), t.startedText);
        if (opensDrawer(action)) openJob(job.id);
        setWatched({ id: job.id, action });
        return job;
      } catch (error) {
        toast("error", t.notStarted(title), errorText(error));
        throw error;
      }
    },
    [keys.instance(name), keys.jobs(name), ["capacity-queue"], ["deploy-queue"]],
  );
  return { ...call, finished };
}

/** Stops the installation of modules that runs in the instance; its job then puts the instance back. */
export function useStopInstalling(name: string) {
  const toast = useToast();
  const call = useCall(
    () => api.post<unknown>(`/instances/${pathPart(name)}/stop-installing`, {}),
    [keys.instance(name)],
  );
  return () => call.mutate(undefined, { onError: (error) => toast("error", errorText(error)) });
}
