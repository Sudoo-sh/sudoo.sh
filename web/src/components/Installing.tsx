import type { Instance } from "@/api/types";
import { Button, Callout } from "@/components/app/basics";
import { useT } from "@/i18n";
import words from "@/i18n/instance";

const SHOWN = 6;

/** On the page of an instance while modules are installed into it; `onStop`, for who may, asks first. */
export function Installing({ found, onStop }: { found: NonNullable<Instance["installing"]>; onStop?: () => void }) {
  const t = useT(words).install;
  const shown = found.modules.slice(0, SHOWN).join(", ") + (found.modules.length > SHOWN ? ", ..." : "");
  return (
    <Callout tone="info">
      <b>{t.running(shown)}</b> {found.stopping ? t.stopping : found.backup ? t.runningText : t.runningNoBackup}
      {onStop && !found.stopping && (
        <div style={{ marginTop: 10 }}>
          <Button onClick={onStop}>{t.stop}</Button>
        </div>
      )}
    </Callout>
  );
}
