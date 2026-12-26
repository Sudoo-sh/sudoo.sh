// An instance's owner and lifetime (staging and development) and Who is responsible, with the support bundle
// (src/sudoo/web/v1/ownership.py).

import { useQuery } from "@tanstack/react-query";
import { LifeBuoy, UserRoundPen } from "lucide-react";
import { useState } from "react";
import { api, errorText } from "@/api/client";
import { keys, useCall } from "@/api/queries";
import type { Instance, Ownership, Responsibility, SupportPart } from "@/api/types";
import { useT } from "@/i18n";
import common from "@/i18n/common";
import words from "@/i18n/readiness";
import { pathPart } from "@/lib/path-part";
import { Button, Field } from "./app/basics";
import { Modal, useToast } from "./app/overlay";
import { Checkbox } from "./ui/checkbox";
import { Input } from "./ui/input";

const ownershipKey = (name: string) => ["ownership", name] as const;
const responsibleKey = (name: string) => ["responsibility", name] as const;

/** Owner and lifetime of a staging or development instance: the exact end date with its time zone, and the owner. */
export function OwnershipCard({ instance }: { instance: Instance }) {
  const t = useT(words).ownership;
  const c = useT(common).common;
  const toast = useToast();
  const [changing, setChanging] = useState(false);
  const [account, setAccount] = useState("");
  const { data } = useQuery({
    queryKey: ownershipKey(instance.name),
    queryFn: () => api.get<Ownership>(`/instances/${pathPart(instance.name)}/ownership`),
    enabled: instance.stage !== "production",
  });
  const change = useCall(
    (owner: string) => api.put<Ownership>(`/instances/${pathPart(instance.name)}/owner`, { owner }),
    [ownershipKey(instance.name), responsibleKey(instance.name), keys.instance(instance.name)],
  );
  if (!data || instance.stage === "production") return null;
  return (
    <section className="card">
      <div className="card-head">
        <h2>{t.title}</h2>
        <span className="spacer" />
        {data.may_change_owner && (
          <Button size="sm" icon={<UserRoundPen />} onClick={() => setChanging(true)}>
            {t.change}
          </Button>
        )}
      </div>
      <div className="card-body stack">
        <dl className="dl small">
          <dt>{t.owner}</dt>
          <dd>{data.owner ?? t.nobody}</dd>
          <dt>{t.ends}</dt>
          <dd>
            {data.expires_text ? (
              <>
                <bdi dir="ltr">{data.expires_text}</bdi> <span className="faint">{t.timezone(data.timezone)}</span>
              </>
            ) : (
              t.kept
            )}
          </dd>
        </dl>
        {data.expires_text && (
          <p className="small muted">
            {t.warned(data.warning_days)} {t.extendLimits(data.extend_max_days, data.extend_max_count)}
          </p>
        )}
      </div>
      {changing && (
        <Modal
          title={t.changeTitle}
          description={t.changeText}
          onClose={() => setChanging(false)}
          footer={
            <>
              <Button onClick={() => setChanging(false)}>{c.cancel}</Button>
              <Button
                variant="primary"
                disabled={!account.trim()}
                loading={change.isPending}
                onClick={() =>
                  change.mutate(account.trim(), {
                    onSuccess: () => {
                      toast("success", t.changed);
                      setChanging(false);
                    },
                    onError: (e) => toast("error", t.notChanged, errorText(e)),
                  })
                }
              >
                {t.change}
              </Button>
            </>
          }
        >
          <Field label={t.account}>
            <Input dir="ltr" value={account} onChange={(e) => setAccount(e.target.value)} />
          </Field>
        </Modal>
      )}
    </section>
  );
}

/** Who is responsible: the owner, the project's administrators and the support contact; Send to support. */
export function ResponsibilityCard({ instance }: { instance: Instance }) {
  const t = useT(words).responsible;
  const { data } = useQuery({
    queryKey: responsibleKey(instance.name),
    queryFn: () => api.get<Responsibility>(`/instances/${pathPart(instance.name)}/responsibility`),
  });
  const [sending, setSending] = useState(false);
  if (!data) return null;
  return (
    <section className="card">
      <div className="card-head">
        <h2>{t.title}</h2>
        <span className="spacer" />
        {data.bundle.available && (
          <Button size="sm" icon={<LifeBuoy />} onClick={() => setSending(true)}>
            {t.send}
          </Button>
        )}
      </div>
      <div className="card-body">
        <dl className="dl small">
          <dt>{t.owner}</dt>
          <dd>{data.owner_name ?? t.none}</dd>
          <dt>{t.admins}</dt>
          <dd>{data.project_admins.length ? data.project_admins.join(", ") : t.none}</dd>
          <dt>{t.support}</dt>
          <dd className="truncate">
            {data.support_contact ? (
              /^(https?:|mailto:)/.test(data.support_contact) ? (
                <a href={data.support_contact} target="_blank" rel="noreferrer" dir="ltr">
                  {data.support_contact.replace(/^mailto:/, "")}
                </a>
              ) : (
                data.support_contact
              )
            ) : (
              <span className="faint">{t.noSupport}</span>
            )}
          </dd>
        </dl>
      </div>
      {sending && data.bundle.recipient && (
        <SupportBundleDialog
          instance={instance.name}
          recipient={data.bundle.recipient}
          parts={data.bundle.parts}
          onClose={() => setSending(false)}
        />
      )}
    </section>
  );
}

function SupportBundleDialog({
  instance,
  recipient,
  parts,
  onClose,
}: {
  instance: string;
  recipient: string;
  parts: SupportPart[];
  onClose: () => void;
}) {
  const t = useT(words).responsible;
  const c = useT(common).common;
  const toast = useToast();
  const [chosen, setChosen] = useState<SupportPart[]>(["versions", "changes"]);
  const [shown, setShown] = useState<Partial<Record<SupportPart, string>> | null>(null);
  const [checked, setChecked] = useState(false);
  const preview = useCall(() =>
    api.post<{ parts: Partial<Record<SupportPart, string>> }>(
      `/instances/${pathPart(instance)}/support-bundle/preview`,
      {
        parts: chosen,
      },
    ),
  );
  const send = useCall(() =>
    api.post(`/instances/${pathPart(instance)}/support-bundle`, { parts: chosen, confirm: true }),
  );
  const toggle = (part: SupportPart, on: boolean) => {
    setChosen((before) => (on ? [...before, part] : before.filter((p) => p !== part)));
    setShown(null);
    setChecked(false);
  };
  return (
    <Modal
      wide
      title={t.sendTitle}
      description={t.sendText(recipient)}
      onClose={onClose}
      footer={
        <>
          <Button onClick={onClose}>{c.cancel}</Button>
          <Button
            variant="primary"
            disabled={!shown || !checked || !chosen.length}
            loading={send.isPending}
            onClick={() =>
              send.mutate(undefined, {
                onSuccess: () => {
                  toast("success", t.sent);
                  onClose();
                },
                onError: (e) => toast("error", t.notSent, errorText(e)),
              })
            }
          >
            {t.sendNow}
          </Button>
        </>
      }
    >
      <div className="stack">
        <ul className="checklist">
          {parts.map((part) => (
            <li key={part}>
              <label className="check-row">
                <Checkbox checked={chosen.includes(part)} onCheckedChange={(on) => toggle(part, on === true)} />
                <span>{t.parts[part]}</span>
              </label>
            </li>
          ))}
        </ul>
        <div>
          <Button
            size="sm"
            disabled={!chosen.length}
            loading={preview.isPending}
            onClick={() =>
              preview.mutate(undefined, {
                onSuccess: (answer) => setShown(answer.parts),
                onError: (e) => toast("error", t.notSent, errorText(e)),
              })
            }
          >
            {t.show}
          </Button>
        </div>
        {shown &&
          Object.entries(shown).map(([part, text]) => (
            <div key={part} className="stack">
              <h3 className="small">{t.parts[part as SupportPart]}</h3>
              <pre className="log-box small" dir="ltr">
                {text}
              </pre>
            </div>
          ))}
        {shown && (
          <label className="check-row">
            <Checkbox checked={checked} onCheckedChange={(on) => setChecked(on === true)} />
            <span>{t.confirm}</span>
          </label>
        )}
      </div>
    </Modal>
  );
}
