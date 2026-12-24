// The choices of the setup page's Server step (pages/Setup.tsx): one button each, and what the server will run.

import { Boxes, Layers, Package } from "lucide-react";
import type { ReactNode } from "react";
import type { ServerCheck, SetupDraft } from "@/api/types";
import { Callout, Tag } from "@/components/app/basics";
import { useT } from "@/i18n";
import setupWords from "@/i18n/setup";

export function SetupChoice({
  name,
  text,
  icon,
  chosen,
  recommended,
  beta,
  onChoose,
}: {
  name: string;
  text: string;
  icon: ReactNode;
  chosen: boolean;
  recommended?: boolean;
  beta?: boolean;
  onChoose: () => void;
}) {
  const t = useT(setupWords).server;
  return (
    <button
      type="button"
      className="choice setup-choice"
      role="radio"
      aria-checked={chosen}
      aria-pressed={chosen}
      onClick={onChoose}
    >
      {icon}
      <span>
        <span className="t">{name}</span> {beta && <Tag>{t.beta}</Tag>}{" "}
        {recommended && <Tag tone="accent">{t.recommended}</Tag>}
        <br />
        <span className="d">{text}</span>
      </span>
      <span className="setup-radio" aria-hidden="true" />
    </button>
  );
}

/** Below this the page warns: a server of 8 GB reports a little less, and of the 50 GB of free disk a server needs before
 * the panel is installed, a build takes 30. */
const ERPNEXT = { memory_mb: 7200, disk_gb: 30 };

/** What new instances can be made with: Odoo, ERPNext or both. The installer asked it first. */
export function RunsStep({
  runs,
  check,
  onChange,
}: {
  runs: SetupDraft["runs"];
  check: Pick<ServerCheck, "memory_mb" | "disk_free_gb"> | null;
  onChange: (runs: SetupDraft["runs"]) => void;
}) {
  const t = useT(setupWords).runs;
  const small = !!check && (check.memory_mb < ERPNEXT.memory_mb || check.disk_free_gb < ERPNEXT.disk_gb);
  return (
    <div className="setup-section">
      <h2>{t.title}</h2>
      <p className="muted">{t.text}</p>
      <div className="setup-choices" role="radiogroup" aria-label={t.title}>
        <SetupChoice
          name={t.names.odoo}
          text={t.odoo}
          icon={<Package />}
          chosen={runs === "odoo"}
          onChoose={() => onChange("odoo")}
        />
        <SetupChoice
          name={t.names.erpnext}
          text={t.erpnext}
          icon={<Boxes />}
          chosen={runs === "erpnext"}
          onChoose={() => onChange("erpnext")}
        />
        <SetupChoice
          name={t.names.both}
          text={t.both}
          icon={<Layers />}
          chosen={runs === "both"}
          onChoose={() => onChange("both")}
        />
      </div>
      {runs !== "odoo" && (
        <>
          <Callout tone={small ? "warning" : undefined}>{small ? t.tooSmall : t.needs}</Callout>
          <p className="faint small">{t.trademark}</p>
        </>
      )}
    </div>
  );
}
