import { CircleCheck, CircleDashed, TriangleAlert } from "lucide-react";
import type { PushRepository } from "@/api/types";
import { Tag } from "@/components/app/basics";
import { useT } from "@/i18n";
import words from "@/i18n/connect-repository";

const TONE = { connected: "positive", unfinished: "caution", attention: "negative" } as const;
const MARK = { connected: CircleCheck, unfinished: CircleDashed, attention: TriangleAlert } as const;

/** The one status of a connection: its own icon and its word, never the colour alone. */
export function ConnectionStatus({ status }: { status: PushRepository["status"] }) {
  const Icon = MARK[status];
  return (
    <Tag tone={TONE[status]} icon={<Icon aria-hidden="true" data-status={status} />}>
      {useT(words).list.status[status]}
    </Tag>
  );
}
