import { ArrowUpRight, Building2, CircleCheck, Plug, Plus, RefreshCw, Trash2, Unplug, User } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router";
import { api, errorText } from "@/api/client";
import { useCall, useGitHubApp } from "@/api/queries";
import type { GitHubApp, GitHubInstallation } from "@/api/types";
import { Repositories, type Opened } from "@/components/Repositories";
import { Page, PageHead, useCan } from "@/components/Shell";
import { ActionsHead, Button, Callout, Field, Skeleton, Spinner, Switch, Tag } from "@/components/app/basics";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { Input } from "@/components/ui/input";
import { useConfirm } from "@/components/app/confirm";
import { Modal, useToast } from "@/components/app/overlay";
import { away, forgetAway, postToGitHub } from "@/lib/connect-repository";
import { ago } from "@/lib/format";
import { pathPart } from "@/lib/path-part";
import { GITHUB_TOUR } from "@/lib/tour";
import { useT } from "@/i18n";
import common from "@/i18n/common";
import connectWords from "@/i18n/connect-repository";
import words from "@/i18n/github";
import { webAddress } from "@/lib/safe-path";

const APP_KEY = [["github-app"]] as const;

function ConnectModal({ onClose }: { onClose: () => void }) {
  const toast = useToast();
  const [kind, setKind] = useState<"personal" | "organization" | null>(null);
  const [organization, setOrganization] = useState("");
  const [createRepositories, setCreateRepositories] = useState(false);
  const [repositoryGuard, setRepositoryGuard] = useState(false);
  const [leaving, setLeaving] = useState(false);
  const t = useT(words).connect;
  const c = useT(common).common;
  const start = async () => {
    setLeaving(true);
    try {
      const made = await api.post<{ action: string; manifest: unknown }>("/github/app/manifest", {
        organization: kind === "organization" ? organization.trim() : "",
        create_repositories: kind === "organization" && createRepositories,
        repository_guard: repositoryGuard,
      });
      postToGitHub(made.action, made.manifest);
    } catch (error) {
      setLeaving(false);
      toast("error", t.cannot, errorText(error));
    }
  };
  return (
    <Modal
      title={t.title}
      description={t.text}
      onClose={onClose}
      footer={
        <>
          <Button onClick={onClose}>{c.cancel}</Button>
          <Button
            variant="primary"
            icon={<ArrowUpRight className="flip-rtl" />}
            loading={leaving}
            disabled={!kind || (kind === "organization" && !organization.trim())}
            onClick={start}
          >
            {t.continue}
          </Button>
        </>
      }
    >
      <div className="stack">
        <div className="stack-sm">
          <h3>{t.whose}</h3>
          <p className="small muted">{t.whoseText}</p>
        </div>
        <div className="grid-2">
          <button
            type="button"
            className="choice"
            aria-pressed={kind === "organization"}
            onClick={() => setKind("organization")}
          >
            <Building2 />
            <span>
              <span className="t">{t.organisation}</span>
              <br />
              <span className="d">{t.organisationText}</span>
            </span>
          </button>
          <button
            type="button"
            className="choice"
            aria-pressed={kind === "personal"}
            onClick={() => setKind("personal")}
          >
            <User />
            <span>
              <span className="t">{t.personal}</span>
              <br />
              <span className="d">{t.personalText}</span>
            </span>
          </button>
        </div>
        {kind === "organization" && (
          <Field label={t.organisationField} hint={t.organisationHint}>
            <Input
              dir="ltr"
              autoFocus
              value={organization}
              onChange={(e) => setOrganization(e.target.value)}
              placeholder="acme"
            />
          </Field>
        )}
        {kind === "organization" && (
          <div className="stack-xs">
            <Switch checked={createRepositories} onChange={setCreateRepositories} label={t.createRepositories} />
            <span className="xsmall faint">{t.createRepositoriesText}</span>
          </div>
        )}
        {kind && (
          <div className="stack-xs">
            <Switch checked={repositoryGuard} onChange={setRepositoryGuard} label={t.repositoryGuard} />
            <span className="xsmall faint">{t.repositoryGuardText}</span>
          </div>
        )}
        <p className="small muted">
          {t.then(
            <b key="b" dir="ltr">
              {t.createButton}
            </b>,
          )}
        </p>
      </div>
    </Modal>
  );
}

function Installations({ app, canManage }: { app: GitHubApp; canManage: boolean }) {
  const toast = useToast();
  const sync = useCall(() => api.post<GitHubInstallation[]>("/github/app/installations/sync"), APP_KEY);
  const forget = useCall((id: number) => api.del(`/github/app/installations/${pathPart(id)}`), APP_KEY);
  const t = useT(words).installations;
  const refresh = useT(common).common.refresh;
  const [confirm, askDialog] = useConfirm();
  return (
    <div className="stack-sm">
      {askDialog}
      <div className="row" style={{ flexWrap: "wrap" }}>
        <h3 className="spacer">{t.title}</h3>
        {canManage && (
          <Button
            size="sm"
            variant="ghost"
            icon={<RefreshCw />}
            loading={sync.isPending}
            onClick={() =>
              sync.mutate(undefined, {
                onSuccess: () => toast("success", t.read),
                onError: (e) => toast("error", t.notRead, errorText(e)),
              })
            }
          >
            {refresh}
          </Button>
        )}
        {canManage && !app.public && (
          <Button asChild variant="primary" size="sm">
            <a href={app.install_url} target="_blank" rel="noreferrer">
              <Plus /> {t.install}
            </a>
          </Button>
        )}
      </div>
      {!app.installations.length ? (
        app.public ? (
          <Callout>{t.nonePublic}</Callout>
        ) : (
          <Callout tone="warning">{t.notInstalled(<b key="b">{t.install}</b>)}</Callout>
        )
      ) : (
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>{t.columns.account}</TableHead>
              <TableHead>{t.columns.repositories}</TableHead>
              <TableHead>{t.columns.since}</TableHead>
              <ActionsHead />
            </TableRow>
          </TableHeader>
          <TableBody>
            {app.installations.map((i) => (
              <TableRow key={i.id}>
                <TableCell>
                  <span className="row">
                    {i.account_type === "Organization" ? (
                      <Building2 size={14} aria-hidden="true" />
                    ) : (
                      <User size={14} aria-hidden="true" />
                    )}
                    <bdi>{i.account}</bdi>
                    {i.suspended && <Tag tone="caution">{t.suspended}</Tag>}
                  </span>
                </TableCell>
                <TableCell>{i.repository_selection === "all" ? t.all : t.selected}</TableCell>
                <TableCell className="small muted">{ago(i.added)}</TableCell>
                <TableCell className="actions">
                  {i.settings_url && (
                    <Button asChild variant="ghost" size="sm">
                      <a href={i.settings_url} target="_blank" rel="noreferrer">
                        {t.choose} <ArrowUpRight className="flip-rtl" />
                      </a>
                    </Button>
                  )}
                  {canManage && (
                    <Button
                      size="sm"
                      variant="ghost"
                      icon={<Trash2 />}
                      aria-label={t.forget}
                      onClick={() =>
                        void confirm(t.confirmForget(i.account), { action: t.forget, danger: true }).then((yes) => {
                          if (yes) forget.mutate(i.id);
                        })
                      }
                    />
                  )}
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      )}
    </div>
  );
}

/** An app made before it could be added to any repository, or with more rights: what to change on GitHub. */
function OtherAccounts({ app }: { app: GitHubApp }) {
  const t = useT(words).app.others;
  const step = (name: string) =>
    name === "private" || name === "members" || name === "administration" ? t[name] : t.other(name);
  return (
    <details className="small" data-testid="other-accounts">
      <summary>{t.title}</summary>
      <div className="stack-sm">
        <p>{t.works}</p>
        <ol>
          {app.only_owners.map((name) => (
            <li key={name}>{step(name)}</li>
          ))}
        </ol>
        <p>{t.after}</p>
        <a className="row" href={app.settings_url} target="_blank" rel="noreferrer">
          {t.open} <ArrowUpRight size={14} className="flip-rtl" />
        </a>
      </div>
    </details>
  );
}

function AppCard() {
  const { data: state, isPending } = useGitHubApp();
  const toast = useToast();
  const [connecting, setConnecting] = useState(false);
  const [removed, setRemoved] = useState<{
    settings_url: string;
    installations: { account: string; settings_url: string }[];
  } | null>(null);
  const t = useT(words).app;
  const done = useT(common).common.done;
  const [confirm, askDialog] = useConfirm();
  const disconnect = useCall(
    () => api.del<{ settings_url: string; installations: { account: string; settings_url: string }[] }>("/github/app"),
    APP_KEY,
  );
  if (isPending || !state)
    return (
      <div className="card">
        <div className="card-body">
          <Skeleton height={24} />
        </div>
      </div>
    );
  const app = state.app;
  // nothing it can read yet, or an account that stopped it: that is shown at once
  const needsLook = !!app && ((!app.public && !app.installations.length) || app.installations.some((i) => i.suspended));
  return (
    <section className="card rise" data-tour="github-app" data-testid="github-app">
      {askDialog}
      <div className="card-body stack-sm">
        <div className="row-wrap">
          <Plug size={16} aria-hidden="true" />
          <h2 className="small">{t.title}</h2>
          {app && (
            <Tag tone="positive" icon={<CircleCheck aria-hidden="true" />}>
              {t.connected}
            </Tag>
          )}
          <span className="small muted" style={{ flex: "1 1 260px" }}>
            {app ? (
              <>
                <bdi>{app.name}</bdi> · {t.accounts(app.installations.length)}
              </>
            ) : state.can_manage ? (
              t.intro
            ) : (
              `${t.intro} ${t.superAdmin}`
            )}
          </span>
          {!app && state.can_manage && (
            <Button size="sm" onClick={() => setConnecting(true)}>
              {t.connect}
            </Button>
          )}
        </div>
        {app && (
          <details className="small" open={needsLook || undefined}>
            <summary>{t.manage}</summary>
            <div className="stack">
              <div className="row-wrap">
                <span className="muted" style={{ flex: "1 1 260px" }}>
                  {t.owned(app.owner.login, app.owner.type === "Organization", app.public)}
                </span>
                <Button asChild variant="ghost" size="sm">
                  <a href={app.settings_url} target="_blank" rel="noreferrer">
                    {t.settings} <ArrowUpRight className="flip-rtl" />
                  </a>
                </Button>
                {state.can_manage && (
                  <Button
                    size="sm"
                    variant="ghost"
                    icon={<Unplug />}
                    loading={disconnect.isPending}
                    onClick={() =>
                      void confirm(t.confirmDisconnect, { action: t.disconnect, danger: true }).then((yes) => {
                        if (yes)
                          disconnect.mutate(undefined, {
                            onSuccess: setRemoved,
                            onError: (e) => toast("error", t.notDisconnected, errorText(e)),
                          });
                      })
                    }
                  >
                    {t.disconnect}
                  </Button>
                )}
              </div>
              <Installations app={app} canManage={state.can_manage} />
              {state.can_manage && app.only_owners.length > 0 && <OtherAccounts app={app} />}
              {!state.trigger_running && (
                <Callout>
                  {t.polling(
                    <code key="c">github-app</code>,
                    <Link key="l" to="/settings?tab=github" viewTransition>
                      {t.settingsLink}
                    </Link>,
                  )}
                </Callout>
              )}
            </div>
          </details>
        )}
      </div>
      {connecting && <ConnectModal onClose={() => setConnecting(false)} />}
      {removed && (
        <Modal
          title={t.removeTitle}
          description={t.removeText}
          onClose={() => setRemoved(null)}
          footer={
            <>
              <Button onClick={() => setRemoved(null)}>{done}</Button>
              <Button asChild variant="primary">
                <a href={removed.settings_url} target="_blank" rel="noreferrer">
                  {t.deleteApp} <ArrowUpRight className="flip-rtl" />
                </a>
              </Button>
            </>
          }
        >
          <div className="stack-sm">
            {removed.installations.map((i) => (
              <a key={i.account} className="row small" href={i.settings_url} target="_blank" rel="noreferrer">
                {t.uninstallFrom(i.account)} <ArrowUpRight size={14} className="flip-rtl" />
              </a>
            ))}
            <p className="small muted">{t.where}</p>
          </div>
        </Modal>
      )}
    </section>
  );
}

export function GitHubPage() {
  const all = useT(words);
  const [params, setParams] = useSearchParams();
  // ?connect=<owner>/<repository>: a link from a message that the panel cannot read it, and the way back from GitHub
  const wanted = params.get("connect");
  const [opened, setOpened] = useState<Opened | null>(null);
  const open = (next: Opened | null) => {
    if (wanted !== null) setParams({}, { replace: true });
    setOpened(next);
  };
  return (
    <Page>
      <PageHead title={all.title} tour={GITHUB_TOUR}>
        {all.lead}
      </PageHead>
      <AppCard />
      <Repositories
        opened={
          opened ??
          (wanted !== null ? { repository: wanted || undefined, asked: params.has("asked") || undefined } : null)
        }
        onOpen={open}
      />
    </Page>
  );
}

/** Where GitHub sends the browser back: /github/app/created (?code, state) and /github/app/installed
 * (?installation_id, setup_action). The panel finishes the step. While a repository is being connected
 * (lib/connect-repository.ts) it goes straight on: from the new app to choosing the repository, and from there to
 * that repository's "Everything is ready"; else it returns to Code access. */
export function GitHubReturnPage() {
  const { step } = useParams();
  const [params] = useSearchParams();
  const navigate = useNavigate();
  const toast = useToast();
  const can = useCan();
  const [problem, setProblem] = useState("");
  const [back, setBack] = useState(false); // finished in a tab of its own
  const done = useRef(false);
  const all = useT(words);
  const t = all.return;
  const ready = useT(connectWords).ready;
  const finish = useCall(async (): Promise<{ title: string; detail: string } | null> => {
    const connecting = away();
    if (step === "created") {
      const app = await api.post<GitHubApp>("/github/app", {
        code: params.get("code") ?? "",
        state: params.get("state") ?? "",
      });
      if (!connecting) return { title: t.created, detail: t.createdText };
      window.location.assign(webAddress(app.install_url));
      return null;
    }
    const id = params.get("installation_id");
    const asked = !id && params.get("setup_action") === "request";
    // a repository being connected is checked with GitHub itself; else only who manages the app may add an account
    if (id && !connecting && can("settings.manage"))
      await api.post("/github/app/installations", { installation_id: id });
    if (connecting) {
      forgetAway();
      if (connecting.tab) setBack(true);
      else
        navigate(`/github?connect=${encodeURIComponent(connecting.repo)}${asked ? "&asked=1" : ""}`, { replace: true });
      return null;
    }
    if (asked) return { title: t.requested, detail: t.requestedText };
    return id ? { title: t.installed, detail: t.installedText } : { title: t.nothing, detail: "" };
  }, APP_KEY);
  useEffect(() => {
    if (done.current) return;
    done.current = true;
    finish.mutate(undefined, {
      onSuccess: (result) => {
        if (!result) return;
        toast("success", result.title, result.detail);
        navigate("/github", { replace: true });
      },
      onError: (error) => setProblem(errorText(error)),
    });
  }, []);
  return (
    <Page>
      <PageHead title={all.title} />
      <div className="card">
        <div className="card-body stack">
          {problem ? (
            <>
              <Callout tone="danger">{problem}</Callout>
              <div>
                <Button asChild>
                  <Link to="/github" viewTransition>
                    {t.back}
                  </Link>
                </Button>
              </div>
            </>
          ) : back ? (
            <Callout tone="success">{ready.closeTab}</Callout>
          ) : (
            <div className="row">
              <Spinner /> <span className="muted">{step === "created" && away() ? t.oneMore : t.finishing}</span>
            </div>
          )}
        </div>
      </div>
    </Page>
  );
}
