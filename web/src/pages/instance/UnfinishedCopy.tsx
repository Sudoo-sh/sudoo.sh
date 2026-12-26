import { Archive, RotateCcw } from "lucide-react";
import { useMemo, useState } from "react";
import { useInstances, useProject } from "@/api/queries";
import type { Instance } from "@/api/types";
import { RebuildDialog } from "@/components/BranchDialogs";
import { productionOf } from "@/components/ProjectWorkspace";
import { Button, Callout } from "@/components/app/basics";
import { useT } from "@/i18n";
import words from "@/i18n/instance";

/** On the page of an Odoo instance that stays off because another instance's data was not made ready in it: why it is
 *  off, and what finishes it. `onBackups`: opens its Backups tab (null when the reader has none). */
export function UnfinishedCopy({
  instance,
  mayRestore,
  onBackups,
  onJob,
}: {
  instance: Instance;
  mayRestore: boolean;
  onBackups: (() => void) | null;
  onJob: (id: string) => void;
}) {
  const t = useT(words).unfinishedCopy;
  const [asking, setAsking] = useState(false);
  const rebuild = !!instance.unfinished_copy?.can_rebuild;
  return (
    <Callout tone="danger">
      <b>{t.title}</b> {t.text} {rebuild ? t.finishStaging : t.finish}
      {mayRestore && (rebuild || onBackups) && (
        <div className="row" style={{ marginTop: 8, gap: 8, flexWrap: "wrap" }}>
          {rebuild && (
            <Button size="sm" icon={<RotateCcw />} onClick={() => setAsking(true)}>
              {t.rebuild}
            </Button>
          )}
          {onBackups && (
            <Button size="sm" icon={<Archive />} onClick={onBackups}>
              {t.backups}
            </Button>
          )}
        </div>
      )}
      {asking && instance.project && (
        <Rebuild instance={instance} project={instance.project.id} onClose={() => setAsking(false)} onJob={onJob} />
      )}
    </Callout>
  );
}

function Rebuild({
  instance,
  project,
  onClose,
  onJob,
}: {
  instance: Instance;
  project: string;
  onClose: () => void;
  onJob: (id: string) => void;
}) {
  const { data } = useProject(project);
  const { data: all } = useInstances();
  const byName = useMemo(() => new Map((all ?? []).map((each) => [each.name, each])), [all]);
  const branch = data?.project.branches_list.find((each) => each.instances.includes(instance.name));
  if (!data || !all || !branch) return null;
  return (
    <RebuildDialog
      project={data.project}
      branch={branch}
      instance={instance.name}
      production={productionOf(data.project.branches_list, byName)}
      onClose={onClose}
      onJob={onJob}
    />
  );
}
