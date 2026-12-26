// The Demos page's first tab: the demo instances, the ones made for booked demos (a request's `instance`) and any
// other instance named demo-<product> (sales/products_hook.py, products/demo.py name them so). Each shows its Product
// and project, its status (a paused one sleeps and wakes on the next visit), when it ends, and its link. Only the
// instances the person may see are listed (the instance list is already narrowed by the server).

import { ExternalLink, MonitorPlay } from "lucide-react";
import { Link } from "react-router";
import { useInstances } from "@/api/queries";
import type { DemoRequest } from "@/api/sales";
import { Button, Empty, Skeleton, Tag } from "@/components/app/basics";
import { RowMenu } from "@/components/app/row-menu";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { useT } from "@/i18n";
import common from "@/i18n/common";
import words from "@/i18n/demo-instances";
import { demoInstanceRows } from "@/lib/demo-instances";
import { dateTime } from "@/lib/format";
import { pathPart } from "@/lib/path-part";

const TONE: Record<string, "positive" | "caution" | "negative" | "accent" | undefined> = {
  online: "positive",
  starting: "accent",
  busy: "accent",
  creating: "accent",
  paused: "caution",
  unreachable: "negative",
};

export function DemoInstances({ requests }: { requests: DemoRequest[] }) {
  const t = useT(words);
  const c = useT(common).common;
  const { data: instances, isPending } = useInstances();
  if (isPending)
    return (
      <section className="card rise">
        <div className="card-body">
          <Skeleton height={120} />
        </div>
      </section>
    );
  const rows = demoInstanceRows(requests, instances ?? []);
  if (!rows.length)
    return (
      <section className="card rise">
        <Empty icon={<MonitorPlay />} title={t.none}>
          {t.noneText}
        </Empty>
      </section>
    );
  return (
    <section className="card rise demo-instances">
      <Table>
        <TableHeader>
          <TableRow>
            <TableHead>{t.columns.name}</TableHead>
            <TableHead>{t.columns.product}</TableHead>
            <TableHead>{t.columns.status}</TableHead>
            <TableHead className="hide-sm">{t.columns.expires}</TableHead>
            <TableHead>
              <span className="sr-only">{t.columns.open}</span>
            </TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {rows.map(({ name, instance, request, product }) => (
            <RowMenu
              key={name}
              label={c.actionsFor(name)}
              to={instance ? `/i/${encodeURIComponent(name)}` : undefined}
              address={instance?.expired_at ? null : instance?.url}
            >
              <TableRow>
                <TableCell>
                  {instance ? (
                    <Link className="mono" data-row-link to={`/i/${encodeURIComponent(name)}`}>
                      {name}
                    </Link>
                  ) : (
                    <span className="mono muted">{name}</span>
                  )}
                  {request && (
                    <div className="xsmall faint">
                      {t.forRequest(request.company ? `${request.name} · ${request.company}` : request.name)}
                    </div>
                  )}
                </TableCell>
                <TableCell className="small">
                  {product && <bdi>{request?.solution || product}</bdi>}
                  {instance?.project && (
                    <div className="xsmall faint">
                      <Link to={`/projects/${pathPart(instance.project.id)}`}>
                        <bdi>{instance.project.name}</bdi>
                      </Link>
                    </div>
                  )}
                </TableCell>
                <TableCell className="small">
                  {instance ? (
                    <>
                      <Tag tone={instance.expired_at ? undefined : TONE[instance.status]}>
                        {instance.expired_at ? t.ended : (t.status[instance.status] ?? instance.status)}
                      </Tag>
                      {instance.status === "paused" && !instance.expired_at && (
                        <div className="xsmall faint">{t.wakes}</div>
                      )}
                    </>
                  ) : (
                    <Tag>{t.gone}</Tag>
                  )}
                </TableCell>
                <TableCell className="small hide-sm nowrap">
                  {instance ? (instance.expires_at ? dateTime(instance.expires_at) : t.never) : "—"}
                </TableCell>
                <TableCell className="actions">
                  {instance?.url && !instance.expired_at && (
                    <Button asChild size="sm" variant="soft">
                      <a href={instance.url} target="_blank" rel="noreferrer" aria-label={t.openLabel(name)}>
                        <ExternalLink aria-hidden /> {t.open}
                      </a>
                    </Button>
                  )}
                </TableCell>
              </TableRow>
            </RowMenu>
          ))}
        </TableBody>
      </Table>
    </section>
  );
}
