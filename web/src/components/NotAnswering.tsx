import type { Instance } from "@/api/types";
import { Button, Callout } from "@/components/app/basics";
import { useT } from "@/i18n";
import words from "@/i18n/instance";
import { ago } from "@/lib/format";

/** On the page of an instance that runs and answers nobody: whether it works or hangs, on what, and why; and for who may,
 *  what gets it out of there (`onWay`, which asks first). */
export function NotAnswering({
  found,
  onWay,
}: {
  found: NonNullable<Instance["not_answering"]>;
  onWay?: (way: string, ask: { text: string; action: string }) => void;
}) {
  const t = useT(words).notAnswering;
  const { state, progress, cause } = found;
  if (state === "looking" && !progress) return null; // it just started, or is asked for the first time
  const stuck = state === "stuck";
  const place = cause?.module && cause.file && cause.line ? `${cause.module}/${cause.file}:${cause.line}` : null;
  const ways = onWay ? (found.ways ?? []) : [];
  // an installation is what the last way stops, when there is one
  const label = (way: string) => (way === "start_clean" && progress ? "stop_install" : way) as keyof typeof t.ways;
  return (
    <Callout tone={stuck ? "danger" : state === "long" ? "warning" : "info"}>
      <b>{stuck ? t.stuck : state === "long" ? t.long : progress ? t.installing : t.working}</b>{" "}
      {progress && t.module(progress.module, progress.number, progress.of)}{" "}
      {stuck ? t.quietSince(ago(found.moved_at)) : t.since(ago(found.since))}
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
      <div style={{ marginTop: 6 }}>
        {ways.length > 0 ? (stuck ? t.waysAdvice : t.longAdvice) : stuck ? t.stuckAdvice : t.workingAdvice}
      </div>
      {ways.length > 0 && (
        <div style={{ display: "flex", flexWrap: "wrap", gap: 8, marginTop: 10 }}>
          {ways
            .filter((way) => t.ways[label(way)])
            .map((way) => (
              <Button key={way} onClick={() => onWay!(way, { text: t.ask[label(way)], action: t.ways[label(way)] })}>
                {t.ways[label(way)]}
              </Button>
            ))}
        </div>
      )}
    </Callout>
  );
}
