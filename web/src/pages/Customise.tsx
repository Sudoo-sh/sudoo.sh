// The Customise page (/customise, ui.customise): the interface layout as a whole. Every customisable part, by area,
// with the same controls as Customise mode (also the parts of pages not open now, and the client portal); rules about
// parts this version does not have; the history with going back; export and import (previewed, then confirmed).

import { useQueryClient } from "@tanstack/react-query";
import { Download, SlidersHorizontal, Upload } from "lucide-react";
import { useRef, useState } from "react";
import { errorText } from "@/api/client";
import {
  layoutCalls,
  layoutKeys,
  useLayoutDocument,
  useLayoutVersions,
  type ImportPreview,
  type LayoutDocument,
} from "@/api/ui-layout";
import { ActionsHead, Button, Callout, Skeleton, Tag } from "@/components/app/basics";
import { Modal, useToast } from "@/components/app/overlay";
import { PartControls, useAreaOrder, useDropTarget, useLayout } from "@/components/Customise";
import { Page, PageHead } from "@/components/Shell";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { useLocale, useT } from "@/i18n";
import words from "@/i18n/ui-layout";
import { dateTime } from "@/lib/format";
import { isHidden, renamed, unknownRules, type Rule } from "@/lib/ui-layout";
import { AREAS, KNOWN, type Area } from "@/lib/ui-layout-registry";

export function CustomisePage() {
  const t = useT(words).page;
  const layout = useLayout();
  const { data, isPending } = useLayoutDocument(layout.enabled);
  const doc = data?.data;
  return (
    <Page>
      <PageHead
        title={t.title}
        actions={
          layout.canEdit &&
          !layout.editing && (
            <Button variant="primary" icon={<SlidersHorizontal />} onClick={() => void layout.start()}>
              {t.edit}
            </Button>
          )
        }
      >
        {t.text}
      </PageHead>
      {!layout.enabled ? (
        <Callout tone="info">{t.off}</Callout>
      ) : (
        <>
          <p className="small muted">
            {isPending ? (
              <Skeleton height={14} width="40%" />
            ) : doc?.version ? (
              <>
                {t.version(doc.version)} · {t.changedBy(doc.updated_by ?? "", dateTime(doc.updated_at))}
              </>
            ) : (
              t.never
            )}
          </p>
          {!layout.editing && <p className="small muted">{t.editText}</p>}
          <AllParts />
          <UnknownRules rules={layout.draft ?? doc?.rules ?? []} />
          <ExportImport />
          <History current={doc} />
        </>
      )}
    </Page>
  );
}

// ---------------------------------------------------------------- every part

function AllParts() {
  const t = useT(words);
  return (
    <section className="card">
      <div className="card-head">
        <h2>{t.page.partsTitle}</h2>
      </div>
      <div className="card-body stack">
        <p className="small muted">{t.page.partsText}</p>
        <div className="customise-areas">
          {Object.values(AREAS).map((area: Area) => (
            <AreaList key={area.id} area={area} />
          ))}
        </div>
      </div>
    </section>
  );
}

function AreaList({ area }: { area: Area }) {
  const t = useT(words);
  const order = useAreaOrder(area);
  return (
    <div className="customise-area">
      <h3 className="small">{t.areas[area.id] ?? area.id}</h3>
      <ul className="customise-parts">
        {order.map((id) => (
          <PartRow key={id} area={area} id={id} />
        ))}
      </ul>
    </div>
  );
}

function PartRow({ area, id }: { area: Area; id: string }) {
  const t = useT(words);
  const layout = useLayout();
  const locale = useLocale();
  const drop = useDropTarget(area, id);
  const name = t.parts[id] ?? id;
  const hidden = isHidden(layout.rules, id);
  const newName = renamed(layout.rules, id, locale);
  return (
    <li className="customise-part" data-hidden={hidden || undefined} {...drop}>
      <span className="spacer truncate">
        {newName ? (
          <>
            <b>{newName}</b> <span className="xsmall faint">({name})</span>
          </>
        ) : (
          name
        )}
      </span>
      {layout.editing ? <PartControls area={area} id={id} name={name} /> : hidden && <Tag>{t.part.hidden}</Tag>}
    </li>
  );
}

// ---------------------------------------------------------------- rules about parts this version does not have

function UnknownRules({ rules }: { rules: Rule[] }) {
  const t = useT(words).page;
  const layout = useLayout();
  const unknown = unknownRules(rules, KNOWN);
  if (!unknown.length) return null;
  return (
    <section className="card">
      <div className="card-head">
        <h2>{t.unknownTitle}</h2>
      </div>
      <div className="card-body stack-sm">
        <p className="small muted">{t.unknownText}</p>
        {unknown.map((rule) => (
          <div key={`${rule.action} ${rule.target} ${JSON.stringify(rule.roles)}`} className="row-wrap small">
            <code dir="ltr">{rule.target}</code>
            <Tag>{rule.action}</Tag>
            <span className="faint">{rule.roles === "everyone" ? rule.roles : rule.roles.join(", ")}</span>
            <span className="spacer" />
            {layout.editing && (
              <Button size="sm" variant="ghost" onClick={() => layout.replace(layout.draft!.filter((r) => r !== rule))}>
                {t.remove}
              </Button>
            )}
          </div>
        ))}
      </div>
    </section>
  );
}

// ---------------------------------------------------------------- history

function History({ current }: { current: LayoutDocument | undefined }) {
  const t = useT(words).page;
  const layout = useLayout();
  const toast = useToast();
  const client = useQueryClient();
  const { data: versions } = useLayoutVersions();
  const [busy, setBusy] = useState<number | null>(null);
  const changeName = (change: string) =>
    change.startsWith("revert:")
      ? t.changes.revert(change.slice(7))
      : (t.changes[change as "save" | "reset" | "import"] ?? change);
  return (
    <section className="card">
      <div className="card-head">
        <h2>{t.historyTitle}</h2>
      </div>
      <div className="card-body stack-sm">
        <p className="small muted">{t.historyText}</p>
        {!versions?.length ? (
          <p className="small faint">{t.noHistory}</p>
        ) : (
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>{t.columns.version}</TableHead>
                <TableHead>{t.columns.change}</TableHead>
                <TableHead>{t.columns.by}</TableHead>
                <TableHead>{t.columns.when}</TableHead>
                <TableHead>{t.columns.rules}</TableHead>
                <ActionsHead />
              </TableRow>
            </TableHeader>
            <TableBody>
              {versions.map((v) => (
                <TableRow key={v.version}>
                  <TableCell className="mono">{v.version}</TableCell>
                  <TableCell>{changeName(v.change)}</TableCell>
                  <TableCell>
                    <bdi>{v.updated_by}</bdi>
                  </TableCell>
                  <TableCell className="small">{dateTime(v.updated_at)}</TableCell>
                  <TableCell className="small">{t.rules(v.rules)}</TableCell>
                  <TableCell>
                    {v.version === current?.version ? (
                      <Tag tone="positive">{t.current}</Tag>
                    ) : (
                      <Button
                        size="sm"
                        loading={busy === v.version}
                        disabled={layout.editing || !layout.canEdit}
                        title={layout.editing ? t.discardFirst : undefined}
                        onClick={async () => {
                          setBusy(v.version);
                          try {
                            await layoutCalls.revert(v.version);
                            toast("success", t.reverted(v.version));
                            await client.invalidateQueries({ queryKey: layoutKeys.mine });
                            await client.invalidateQueries({ queryKey: layoutKeys.document });
                            await client.invalidateQueries({ queryKey: layoutKeys.versions });
                          } catch (error) {
                            toast("error", errorText(error));
                          } finally {
                            setBusy(null);
                          }
                        }}
                      >
                        {t.revert}
                      </Button>
                    )}
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        )}
      </div>
    </section>
  );
}

// ---------------------------------------------------------------- export and import

function ExportImport() {
  const t = useT(words).page;
  const layout = useLayout();
  const toast = useToast();
  const client = useQueryClient();
  const cancel = useT(words).part.cancel;
  const input = useRef<HTMLInputElement>(null);
  const [file, setFile] = useState<{ document: unknown; preview: ImportPreview } | null>(null);
  const [busy, setBusy] = useState(false);

  const download = async () => {
    try {
      const response = await fetch("/api/v1/ui-layout/export", { credentials: "same-origin" });
      if (!response.ok) throw new Error(response.statusText);
      const text = await response.text();
      const link = document.createElement("a");
      link.href = URL.createObjectURL(new Blob([text], { type: "application/json" }));
      link.download = `sudoo-interface-layout-${new Date().toISOString().slice(0, 10)}.json`;
      link.click();
      setTimeout(() => URL.revokeObjectURL(link.href), 1000);
    } catch (error) {
      toast("error", errorText(error));
    }
  };

  const read = async (chosen: File | undefined) => {
    if (!chosen) return;
    let parsed: unknown;
    try {
      parsed = JSON.parse(await chosen.text());
    } catch {
      toast("error", t.badFile);
      return;
    }
    try {
      setFile({ document: parsed, preview: await layoutCalls.preview(parsed) });
    } catch (error) {
      toast("error", errorText(error));
    }
  };

  const apply = async () => {
    if (!file) return;
    setBusy(true);
    try {
      await layoutCalls.apply(file.document);
      toast("success", t.imported);
      setFile(null);
      await client.invalidateQueries({ queryKey: layoutKeys.mine });
      await client.invalidateQueries({ queryKey: layoutKeys.document });
      await client.invalidateQueries({ queryKey: layoutKeys.versions });
    } catch (error) {
      toast("error", errorText(error));
    } finally {
      setBusy(false);
    }
  };

  return (
    <section className="card">
      <div className="card-head">
        <h2>{t.exportTitle}</h2>
      </div>
      <div className="card-body stack-sm">
        <p className="small muted">{t.exportText}</p>
        <div className="row-wrap">
          <Button icon={<Download />} onClick={download}>
            {t.export}
          </Button>
          <Button
            icon={<Upload />}
            disabled={layout.editing || !layout.canEdit}
            title={layout.editing ? t.discardFirst : undefined}
            onClick={() => input.current?.click()}
          >
            {t.import}
          </Button>
          <input
            ref={input}
            type="file"
            accept="application/json,.json"
            hidden
            onChange={(e) => {
              void read(e.target.files?.[0]);
              e.target.value = "";
            }}
          />
        </div>
      </div>
      {file && (
        <Modal
          title={t.previewTitle}
          description={t.previewText(file.preview.rules.length)}
          onClose={() => setFile(null)}
          footer={
            <>
              <Button onClick={() => setFile(null)}>{cancel}</Button>
              <Button variant="primary" loading={busy} onClick={apply}>
                {t.apply}
              </Button>
            </>
          }
        >
          <div className="stack-sm small">
            {unknownRules(file.preview.rules, KNOWN).length > 0 && (
              <p className="muted">{t.previewUnknown(unknownRules(file.preview.rules, KNOWN).length)}</p>
            )}
            {file.preview.dropped.length > 0 && (
              <>
                <p>{t.previewDropped}</p>
                <ul>
                  {file.preview.dropped.map((d) => (
                    <li key={`${d.rule.action} ${d.rule.target}`}>
                      <code dir="ltr">{d.rule.target}</code> <span className="faint">{d.rule.action}</span>
                    </li>
                  ))}
                </ul>
              </>
            )}
          </div>
        </Modal>
      )}
    </section>
  );
}
