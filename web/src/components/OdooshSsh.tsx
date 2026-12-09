// The SSH route to the person's own Odoo.sh (GET/POST/PUT/DELETE /projects/<id>/odoosh-ssh, web/v1/odoosh_ssh.py):
// the first-use notice, the project's public key, the panel's address, one SSH address per branch with a test, and
// the fixed list of commands. Shown only when the person who runs the panel has turned the route on. The pull itself
// is a step of the guided move (OdooshMove.tsx).

import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { api, errorText } from "@/api/client";
import { useCall } from "@/api/queries";
import type { OdooshSsh as View, ProjectDetail } from "@/api/types";
import { useCan } from "@/components/Shell";
import { Button, Callout, Field, Tag } from "@/components/app/basics";
import { useToast } from "@/components/app/overlay";
import { Input } from "@/components/ui/input";
import { useT } from "@/i18n";
import words from "@/i18n/odoosh-ssh";

export const sshBase = (id: string) => `/projects/${encodeURIComponent(id)}/odoosh-ssh`;
export const sshKey = (id: string) => ["project", id, "odoosh-ssh"] as const;

/** The route's view, or undefined while loading, when it is off or when the person may not use it. */
export function useSshView(project: string): View | undefined {
  const query = useQuery({
    queryKey: sshKey(project),
    queryFn: () => api.get<View>(sshBase(project)),
    retry: false,
  });
  const found = query.data as Partial<View> | undefined;
  return found && found.enabled === true ? (found as View) : undefined;
}

/** True when a branch can be pulled: notice accepted, key made and an address saved for it. */
export const canPull = (view: View | undefined, branch: string) =>
  !!view && view.notice_accepted && !!view.public_key && !!view.branches?.[branch]?.address;

export function OdooshSsh({ project }: { project: ProjectDetail }) {
  const t = useT(words);
  const can = useCan();
  const toast = useToast();
  const view = useSshView(project.id);
  const post = useCall(
    (args: { method: "post" | "put" | "delete"; path: string; body?: unknown }) =>
      args.method === "delete"
        ? api.del<View>(`${sshBase(project.id)}${args.path}`)
        : args.method === "put"
          ? api.put<View>(`${sshBase(project.id)}${args.path}`, args.body)
          : api.post<View>(`${sshBase(project.id)}${args.path}`, args.body),
    [sshKey(project.id)],
  );
  const [addresses, setAddresses] = useState<Record<string, string>>({});
  const [tests, setTests] = useState<Record<string, boolean>>({});
  if (!view || !can("instances.restore")) return null;
  const manage = can("projects.manage");
  const send = (args: { method: "post" | "put" | "delete"; path: string; body?: unknown }, ok?: string) =>
    post.mutate(args, {
      onSuccess: () => ok && toast("success", ok),
      onError: (e) => toast("error", t.notDone, errorText(e)),
    });
  const test = async (branch: string) => {
    try {
      const res = await api.post<{ ok: boolean }>(`${sshBase(project.id)}/branches/${encodeURIComponent(branch)}/test`);
      setTests((now) => ({ ...now, [branch]: res.ok }));
    } catch (e) {
      toast("error", t.notDone, errorText(e));
    }
  };
  const names = Object.keys(view.branches);
  return (
    <section className="card odoosh-ssh" data-testid="odoosh-ssh">
      <div className="card-head">
        <h2>{t.title}</h2>
      </div>
      <div className="card-body stack">
        <p className="small muted">{t.text}</p>
        {!view.notice_accepted ? (
          <div className="stack-xs" data-testid="odoosh-ssh-notice">
            <h3 className="small">{t.noticeTitle}</h3>
            <Callout tone="warning">{t.notice}</Callout>
            {manage && (
              <div className="row-wrap">
                <Button
                  variant="primary"
                  loading={post.isPending}
                  onClick={() => send({ method: "post", path: "/notice" })}
                >
                  {t.accept}
                </Button>
              </div>
            )}
          </div>
        ) : (
          <>
            {!view.public_key && manage && (
              <div className="row-wrap">
                <Button
                  variant="primary"
                  loading={post.isPending}
                  onClick={() => send({ method: "post", path: "/key" })}
                >
                  {t.makeKey}
                </Button>
              </div>
            )}
            {view.public_key && (
              <div className="stack-xs" data-testid="odoosh-ssh-key">
                <h3 className="small">{t.keyTitle}</h3>
                <p className="xsmall muted">{t.keyText}</p>
                <pre className="small mono" dir="ltr">
                  {view.public_key}
                </pre>
                <p className="xsmall muted">{view.panel_ip ? t.ipText : t.noIp}</p>
                {view.panel_ip && (
                  <p className="small mono" dir="ltr">
                    {t.ip}: {view.panel_ip}
                  </p>
                )}
              </div>
            )}
            {view.public_key && (
              <div className="stack-xs" data-testid="odoosh-ssh-branches">
                <h3 className="small">{t.branches}</h3>
                <p className="xsmall muted">{t.branchesText}</p>
                {[...new Set([...project.branches_list.map((b) => b.name), ...names])].map((branch) => {
                  const known = view.branches[branch];
                  return (
                    <div key={branch} className="row-wrap">
                      <bdi dir="ltr" className="mono">
                        {branch}
                      </bdi>
                      <Field label={t.address}>
                        <Input
                          dir="ltr"
                          value={addresses[branch] ?? known?.address ?? ""}
                          onChange={(e) => setAddresses((now) => ({ ...now, [branch]: e.target.value }))}
                        />
                      </Field>
                      {manage && (
                        <Button
                          size="sm"
                          disabled={!(addresses[branch] ?? "").trim()}
                          onClick={() =>
                            send(
                              {
                                method: "put",
                                path: `/branches/${encodeURIComponent(branch)}`,
                                body: { address: addresses[branch] },
                              },
                              t.saved,
                            )
                          }
                        >
                          {t.save}
                        </Button>
                      )}
                      {known?.address && (
                        <>
                          <Button size="sm" variant="ghost" onClick={() => void test(branch)}>
                            {t.test}
                          </Button>
                          <Tag
                            tone={
                              tests[branch] === false
                                ? "negative"
                                : tests[branch] === true || known.tested
                                  ? "positive"
                                  : undefined
                            }
                          >
                            {tests[branch] === false
                              ? t.testBad
                              : tests[branch] === true || known.tested
                                ? t.tested
                                : t.notTested}
                          </Tag>
                          {manage && (
                            <Button
                              size="sm"
                              variant="ghost"
                              onClick={() =>
                                send({ method: "delete", path: `/branches/${encodeURIComponent(branch)}` })
                              }
                            >
                              {t.forget}
                            </Button>
                          )}
                        </>
                      )}
                    </div>
                  );
                })}
              </div>
            )}
          </>
        )}
        <div className="stack-xs" data-testid="odoosh-ssh-commands">
          <h3 className="small">{t.commands}</h3>
          <ul className="stack-xs xsmall mono" dir="ltr">
            {view.commands.map((line) => (
              <li key={line}>{line}</li>
            ))}
          </ul>
        </div>
      </div>
    </section>
  );
}
