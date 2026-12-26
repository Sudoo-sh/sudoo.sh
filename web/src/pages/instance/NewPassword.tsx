// Give the administrator of an instance a new password (the Access tab). The server makes it; it is read with "Show"
// afterwards, never here.

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { RefreshCw } from "lucide-react";
import { useEffect, useState } from "react";
import { api, errorText } from "@/api/client";
import { keys } from "@/api/queries";
import type { Instance, Job } from "@/api/types";
import { Button } from "@/components/app/basics";
import { Modal, useToast } from "@/components/app/overlay";
import { useT } from "@/i18n";
import common from "@/i18n/common";
import credential from "@/i18n/credential";
import { pathPart } from "@/lib/path-part";
import { ended } from "@/lib/quiet-actions";

export function NewPassword({
  instance,
  onStart,
  openJob,
}: {
  instance: Pick<Instance, "name">;
  /** the shown password is about to be an old one */
  onStart: () => void;
  openJob: (id: string) => void;
}) {
  const t = useT(credential).change;
  const c = useT(common).common;
  const toast = useToast();
  const client = useQueryClient();
  const [asking, setAsking] = useState(false);
  const [job, setJob] = useState<string | null>(null);
  const { data } = useQuery({
    queryKey: keys.job(job ?? ""),
    queryFn: () => api.get<Job>(`/jobs/${pathPart(job ?? "")}`),
    enabled: !!job,
    refetchInterval: (query) => (ended(query.state.data?.status) ? false : 3000),
  });
  useEffect(() => {
    if (!job || data?.id !== job || !ended(data.status)) return;
    setJob(null);
    void client.invalidateQueries({ queryKey: ["credentials", instance.name] });
    if (data.status === "success") toast("success", t.done, t.doneText);
    else openJob(data.id);
  }, [job, data, client, instance.name, toast, t, openJob]);
  const change = async () => {
    setAsking(false);
    try {
      setJob((await api.post<Job>(`/instances/${pathPart(instance.name)}/admin-password/rotate`, {})).id);
      onStart();
    } catch (error) {
      toast("error", t.notStarted, errorText(error));
    }
  };
  return (
    <>
      <Button
        className="h-auto max-w-full whitespace-normal py-1.5"
        icon={<RefreshCw />}
        disabled={!!job}
        onClick={() => setAsking(true)}
      >
        {job ? t.running : t.button}
      </Button>
      {asking && (
        <Modal
          title={t.title}
          onClose={() => setAsking(false)}
          footer={
            <>
              <Button onClick={() => setAsking(false)}>{c.cancel}</Button>
              <Button variant="primary" onClick={() => void change()}>
                {t.button}
              </Button>
            </>
          }
        >
          <p className="small">{t.text}</p>
        </Modal>
      )}
    </>
  );
}
