// The Logs tab of an instance's page (pages/Instance.tsx).

import type { Instance } from "@/api/types";
import { LogsPanel } from "@/components/LogsPanel";
import { kindOf } from "@/lib/runs";

/** `asleep`: the instance is paused, switched off or stopped (Odoo is not running: its last lines, nothing to follow). */
export function LogsTab({ instance, asleep }: { instance: Instance; asleep?: boolean }) {
  return <LogsPanel name={instance.name} asleep={asleep} runs={instance.odoo ? undefined : kindOf(instance)} />;
}
