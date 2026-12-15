import type { ReactNode } from "react";
import { Sparkline } from "./charts/Sparkline";
import { Skeleton } from "./app/basics";
import { RollingNumber, SkeletonReveal } from "./app/effects";

/** A figure with its label, a line of how it moved over the last hour, and what it compares to. */
export function StatCard({
  label,
  value,
  unit,
  detail,
  decimals = 0,
  trend,
}: {
  label: string;
  /** undefined while loading, null when there is nothing to show */
  value: number | null | undefined;
  unit?: string;
  detail: ReactNode;
  decimals?: number;
  trend?: { t: number[]; values: (number | null)[]; max?: number; color?: string };
}) {
  return (
    <div className="card stat">
      <span className="label">{label}</span>
      <span className="figure">
        <SkeletonReveal loading={value === undefined} skeleton={<Skeleton height={32} width={72} />}>
          {value === null || value === undefined ? (
            "—"
          ) : (
            // pops in when the figure first arrives, then each digit that changes rolls to its new value (effects
            // off: counts up from 0, then glides)
            <RollingNumber value={value} from={0} format={(n) => n.toFixed(decimals)} />
          )}
        </SkeletonReveal>
        {value != null && unit && <small>{unit}</small>}
      </span>
      {trend && <Sparkline t={trend.t} values={trend.values} max={trend.max} color={trend.color} />}
      <span className="detail">{detail}</span>
    </div>
  );
}
