// The cutover checklist of a production instance's upgrade or move (src/sudoo/web/v1/cutover.py): the steps, a
// downtime estimate, ticked by the person and saved in the activity log.

import { useQuery } from "@tanstack/react-query";
import { ListChecks } from "lucide-react";
import { useEffect, useState } from "react";
import { api, errorText } from "@/api/client";
import { useCall } from "@/api/queries";
import type { Cutover, CutoverStep, Instance } from "@/api/types";
import { useT } from "@/i18n";
import words from "@/i18n/readiness";
import { ago } from "@/lib/format";
import { pathPart } from "@/lib/path-part";
import { Button, Callout, Field, Segmented } from "./app/basics";
import { useToast } from "./app/overlay";
import { Checkbox } from "./ui/checkbox";
import { Input } from "./ui/input";
import { Textarea } from "./ui/textarea";

const cutoverKey = (name: string) => ["cutover", name] as const;

export function CutoverChecklist({ instance }: { instance: Instance }) {
  const t = useT(words).cutover;
  const toast = useToast();
  const { data } = useQuery({
    queryKey: cutoverKey(instance.name),
    queryFn: () => api.get<Cutover>(`/instances/${pathPart(instance.name)}/cutover`),
    enabled: instance.stage === "production",
  });
  const [operation, setOperation] = useState<"upgrade" | "move">("upgrade");
  const [ticked, setTicked] = useState<Partial<Record<CutoverStep, boolean>>>({});
  const [downtime, setDowntime] = useState("");
  const [notes, setNotes] = useState("");
  useEffect(() => {
    if (!data?.saved) return;
    setOperation(data.saved.operation);
    setTicked(data.saved.ticked);
    setDowntime(data.saved.downtime_minutes == null ? "" : String(data.saved.downtime_minutes));
    setNotes(data.saved.notes);
  }, [data?.saved]);
  const save = useCall(
    () =>
      api.put<Cutover>(`/instances/${pathPart(instance.name)}/cutover`, {
        operation,
        ticked,
        downtime_minutes: downtime === "" ? null : Number(downtime),
        notes,
      }),
    [cutoverKey(instance.name)],
  );
  if (!data || data.mode === "off" || instance.stage !== "production") return null;
  const minutes = Number(downtime);
  const validDowntime = downtime === "" || (Number.isInteger(minutes) && minutes >= 0 && minutes <= 10080);
  return (
    <section className="card">
      <div className="card-head">
        <h2>{t.title}</h2>
        {data.saved && (
          <span className="sub">
            {data.saved.complete ? t.complete : t.incomplete(data.missing.length)} ·{" "}
            {t.lastSaved(data.saved.saved_by, ago(data.saved.saved_at))}
          </span>
        )}
      </div>
      <div className="card-body stack">
        <p className="small muted">{t.text}</p>
        {data.mode === "require" && <Callout tone="info">{t.required(data.valid_hours)}</Callout>}
        <Field label={t.operation}>
          <Segmented<"upgrade" | "move">
            value={operation}
            onChange={setOperation}
            options={[
              { value: "upgrade", label: t.operations.upgrade },
              { value: "move", label: t.operations.move },
            ]}
          />
        </Field>
        {data.steps.includes("downtime") && (
          <Field label={t.downtime}>
            <Input
              className="number"
              type="number"
              min={0}
              max={10080}
              value={downtime}
              onChange={(e) => setDowntime(e.target.value)}
            />
          </Field>
        )}
        <ul className="checklist">
          {data.steps.map((step) => (
            <li key={step}>
              <label className="check-row">
                <Checkbox
                  checked={!!ticked[step]}
                  onCheckedChange={(on) => setTicked((before) => ({ ...before, [step]: on === true }))}
                />
                <span>{t.steps[step]}</span>
              </label>
            </li>
          ))}
        </ul>
        <Field label={t.notes}>
          <Textarea value={notes} maxLength={1000} onChange={(e) => setNotes(e.target.value)} />
        </Field>
        <div>
          <Button
            icon={<ListChecks />}
            disabled={!validDowntime}
            loading={save.isPending}
            onClick={() =>
              save.mutate(undefined, {
                onSuccess: () => toast("success", t.saved),
                onError: (e) => toast("error", t.notSaved, errorText(e)),
              })
            }
          >
            {t.save}
          </Button>
        </div>
      </div>
    </section>
  );
}
