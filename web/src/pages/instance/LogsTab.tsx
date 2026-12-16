// The Logs tab of an instance's page (pages/Instance.tsx).

import { LogsPanel } from "@/components/LogsPanel";

/** `asleep`: the instance is paused, switched off or stopped (Odoo is not running: its last lines, nothing to follow). */
export function LogsTab({ name, asleep }: { name: string; asleep?: boolean }) {
  return <LogsPanel name={name} asleep={asleep} />;
}
