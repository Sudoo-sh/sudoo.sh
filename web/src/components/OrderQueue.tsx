// The staff order queue's pieces (pages/Orders.tsx): the four tiles that filter the list and the lifecycle bar of a row.
// The placing of orders is in lib/orderQueue.ts.

import type { Order, Placement, PlacementServer } from "@/api/sales";
import { Callout, Tag } from "@/components/app/basics";
import { Checkbox } from "@/components/ui/checkbox";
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

/** Where the instance goes (sales/placement.py): each server with its use now and after this instance, the suggested one
 *  marked, a warning above its percent, and the "place it anyway" tick. The page holds the choice. */
export function PlacementChoice({
  placement,
  server,
  override,
  onServer,
  onOverride,
  editable,
}: {
  placement: Placement;
  server: string;
  override: boolean;
  onServer: (id: string) => void;
  onOverride: (on: boolean) => void;
  editable: boolean;
}) {
  const t = useT(words).orders.placement;
  const rows = placement.servers ?? [];
  const picked = rows.find((row) => row.id === server);
  const blocked = (row: PlacementServer) => row.over && placement.full_action === "block";
  const roomier = rows.find((row) => row.id === placement.roomier);
  return (
    <section className="card rise placement" data-tour="orders-placement">
      <h2>{t.title}</h2>
      <p className="muted">{editable ? t.lead : t.readOnly}</p>
      <ul className="placement-list">
        {rows.map((row) => (
          <li key={row.id} data-warn={row.warn} data-picked={row.id === server}>
            <label>
              <input
                type="radio"
                name="placement-server"
                value={row.id}
                checked={row.id === server}
                disabled={!editable || blocked(row)}
                onChange={() => onServer(row.id)}
              />
              <span className="placement-name">
                <bdi>{row.name}</bdi>
                {row.region && (
                  <span className="muted">
                    {" "}
                    · <bdi>{row.region}</bdi>
                  </span>
                )}
              </span>
              {row.suggested && <Tag tone="accent">{t.suggested}</Tag>}
              {row.warn && (
                <Tag tone={blocked(row) ? "negative" : "caution"}>
                  {blocked(row)
                    ? t.over(placement.hard_percent ?? 100)
                    : t.warning(row.resources.find((r) => r.warn)?.threshold ?? 0)}
                </Tag>
              )}
            </label>
            {row.available ? (
              <dl className="placement-figures">
                {row.resources.map((r) => (
                  <div key={r.resource} data-warn={r.warn}>
                    <dt>{t.resources[r.resource]}</dt>
                    <dd>
                      <bdi>
                        {r.now == null ? "" : `${t.now} ${r.now}% · `}
                        {t.after} {r.after}%
                      </bdi>
                    </dd>
                  </div>
                ))}
              </dl>
            ) : (
              <p className="muted placement-none">{t.noFigures}</p>
            )}
          </li>
        ))}
      </ul>
      {(placement.hidden ?? []).map((row) => (
        <p key={row.id} className="muted">
          {t.hidden(row.name, row.why)}
        </p>
      ))}
      {editable && picked?.warn && !blocked(picked) && (
        <>
          <Callout tone="warning">
            {t.needsTick}
            {roomier && roomier.id !== picked.id && <> {t.roomier(roomier.name)}</>}
          </Callout>
          <label className="placement-anyway">
            <Checkbox checked={override} onCheckedChange={(on) => onOverride(on === true)} />
            <span>{t.anyway}</span>
          </label>
        </>
      )}
    </section>
  );
}
