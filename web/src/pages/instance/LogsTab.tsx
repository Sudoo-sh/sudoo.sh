// The Logs tab of an instance's page (pages/Instance.tsx).

import { LogsPanel } from "@/components/LogsPanel";

export function LogsTab({ name }: { name: string }) {
  return <LogsPanel name={name} />;
}

// ---------------------------------------------------------------- settings
