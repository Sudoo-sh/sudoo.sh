import type { Instance } from "@/api/types";
import { Callout } from "@/components/app/basics";
import { useT } from "@/i18n";
import words from "@/i18n/instance";
import { ago } from "@/lib/format";

/** On the page of an instance that runs and answers nobody: whether it works or hangs, on what, and why. */
export function NotAnswering({ found }: { found: NonNullable<Instance["not_answering"]> }) {
  const t = useT(words).notAnswering;
  const { state, progress, cause } = found;
  if (state === "looking" && !progress) return null; // it just started, or is asked for the first time
  const stuck = state === "stuck";
  const place = cause?.module && cause.file && cause.line ? `${cause.module}/${cause.file}:${cause.line}` : null;
  return (
    <Callout tone={stuck ? "danger" : state === "long" ? "warning" : "info"}>
      <b>{stuck ? t.stuck : state === "long" ? t.long : progress ? t.installing : t.working}</b>{" "}
      {progress && t.module(progress.module, progress.number, progress.of)}{" "}
      {stuck ? t.quietSince(ago(found.moved_at)) : t.since(ago(progress?.since ?? found.since))}
      {(stuck || state === "long") && cause && (
        <div style={{ marginTop: 6 }}>
          {t.causes[cause.kind] ?? t.causes.unknown}
          {place && (
            <>
              {" "}
              {t.place} <code dir="ltr">{place}</code>
            </>
          )}
        </div>
      )}
      <div style={{ marginTop: 6 }}>{stuck ? t.stuckAdvice : t.workingAdvice}</div>
    </Callout>
  );
}
