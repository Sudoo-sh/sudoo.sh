// The staff order queue's pieces (pages/Orders.tsx): the four tiles that filter the list and the lifecycle bar of a row.
// The placing of orders is in lib/orderQueue.ts.

import type { Order } from "@/api/sales";
import { useT } from "@/i18n";
import words from "@/i18n/sales";
import { STAGES, TILES, stageOf, type Tile } from "@/lib/orderQueue";
import { day } from "@/lib/format";

export function OrderTiles({
  counts,
  active,
  onPick,
}: {
  counts: Record<Tile, number>;
  active: Tile | null;
  onPick: (tile: Tile | null) => void;
}) {
  const t = useT(words).orders.queue;
  return (
    <div className="order-tiles" data-tour="orders-tiles">
      {TILES.map((tile) => (
        <button
          key={tile}
          type="button"
          className="order-tile"
          aria-pressed={active === tile}
          onClick={() => onPick(active === tile ? null : tile)}
        >
          <span className="figure">{counts[tile]}</span>
          <span className="label">{t.tiles[tile]}</span>
        </button>
      ))}
    </div>
  );
}

export function LifecycleBar({ order }: { order: Order }) {
  const t = useT(words).orders.queue;
  const reached = stageOf(order);
  if (!reached) return null;
  const upto = STAGES.indexOf(reached);
  return (
    <ol className="order-bar" aria-label={t.stages[reached]}>
      {STAGES.map((stage, index) => (
        <li key={stage} data-reached={index <= upto}>
          {t.stages[stage]}
        </li>
      ))}
      {order.trial_ends_at && <li data-reached="false">{t.ends(day(order.trial_ends_at))}</li>}
    </ol>
  );
}
