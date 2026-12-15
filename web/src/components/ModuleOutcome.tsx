// A build's module result next to its code (src/sudoo/projects/module_outcome.py): how many modules were upgraded,
// those that failed or were skipped, and the view and schema lines from Odoo's log.

import type { ModuleOutcome } from "@/api/types";
import { useT } from "@/i18n";
import words from "@/i18n/readiness";

export function ModuleOutcomeLine({ modules }: { modules: ModuleOutcome | null | undefined }) {
  const t = useT(words).modules;
  if (!modules || modules.state === "not_run") return null;
  const missed = [...new Set([...modules.failed, ...modules.skipped])].sort();
  return (
    <div className={`bh-modules ${modules.state}`}>
      <span className="small">
        <b>{t.title}:</b>{" "}
        {modules.state === "unknown"
          ? t.unknown
          : modules.state === "upgraded"
            ? t.upgraded(modules.upgraded.length)
            : t.failed(missed.join(", "))}
      </span>
      {modules.view_errors.length > 0 && (
        <details className="small">
          <summary>{t.viewErrors}</summary>
          <ul className="bh-lines" dir="ltr">
            {modules.view_errors.map((line, i) => (
              <li key={i}>{line}</li>
            ))}
          </ul>
        </details>
      )}
      {modules.schema_errors.length > 0 && (
        <details className="small">
          <summary>{t.schemaErrors}</summary>
          <ul className="bh-lines" dir="ltr">
            {modules.schema_errors.map((line, i) => (
              <li key={i}>{line}</li>
            ))}
          </ul>
        </details>
      )}
    </div>
  );
}
