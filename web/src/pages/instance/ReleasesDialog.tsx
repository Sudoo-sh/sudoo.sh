// Choose another release for the apps of an instance built from apps (pages/Instance.tsx): the newer releases of each.

import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { api, errorText } from "@/api/client";
import type { AppReleases, Instance } from "@/api/types";
import { Button, Callout, Field, Skeleton } from "@/components/app/basics";
import { Modal } from "@/components/app/overlay";
import { SelectBox } from "@/components/app/select";
import { useT } from "@/i18n";
import common from "@/i18n/common";
import words from "@/i18n/instance";
import { pathPart } from "@/lib/path-part";

export function ReleasesDialog({
  instance,
  onClose,
  onRun,
}: {
  instance: Instance;
  onClose: () => void;
  onRun: (releases: Record<string, string>) => void;
}) {
  const t = useT(words).releases;
  const c = useT(common).common;
  const { data, error } = useQuery({
    queryKey: ["instance", instance.name, "releases"],
    queryFn: () => api.get<AppReleases[]>(`/instances/${pathPart(instance.name)}/releases`),
  });
  const [chosen, setChosen] = useState<Record<string, string>>({}); // by app; "": it stays where it is
  const wanted = Object.fromEntries(Object.entries(chosen).filter(([, release]) => release));
  return (
    <Modal
      title={t.title}
      description={t.text}
      onClose={onClose}
      footer={
        <>
          <Button onClick={onClose}>{c.cancel}</Button>
          <Button
            variant="primary"
            disabled={!Object.keys(wanted).length}
            onClick={() => {
              onRun(wanted);
              onClose();
            }}
          >
            {t.run}
          </Button>
        </>
      }
    >
      <div className="stack">
        {error ? (
          <Callout tone="danger">{errorText(error)}</Callout>
        ) : !data ? (
          <Skeleton height={96} />
        ) : !data.length ? (
          <p className="small muted">{t.none}</p>
        ) : (
          data.map((app) => (
            <Field
              key={app.name}
              label={<bdi dir="ltr">{app.name}</bdi>}
              hint={app.problem ? undefined : app.releases.length ? t.current(app.ref) : t.newest}
              error={app.problem ? t.unread : undefined}
            >
              <SelectBox
                value={chosen[app.name] ?? ""}
                disabled={!app.releases.length}
                onValueChange={(release) => setChosen((all) => ({ ...all, [app.name]: release }))}
              >
                <option value="">{t.stay(app.ref)}</option>
                {app.releases.map((release) => (
                  <option key={release} value={release}>
                    {release}
                  </option>
                ))}
              </SelectBox>
            </Field>
          ))
        )}
        {instance.stage === "production" && <Callout tone="warning">{t.production}</Callout>}
        <p className="small muted">{t.noWayBack}</p>
      </div>
    </Modal>
  );
}
