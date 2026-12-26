// Projects whose repository is one app (ERPNext; src/sudoo/projects/repository_app.py): connecting a repository to a
// project, making a new project of one, and the version and other apps its new instances get. A framework has them when
// it lists the capability "repository_app".

import { Blocks, FolderGit2, FolderPlus, Package, Plus, RefreshCw, Trash2 } from "lucide-react";
import { useState, type ReactNode } from "react";
import { Link, useNavigate } from "react-router";
import { api, errorText } from "@/api/client";
import { keys, useCall, useFrameworks, useOfferedApps, usePlan, useRepositoryApp } from "@/api/queries";
import {
  isWaiting,
  type AppChoice,
  type FrameworkInfo,
  type Instance,
  type Job,
  type Project,
  type ProjectBranch,
  type ProjectDetail,
  type RepositoryAppInfo,
  type WaitingRequest,
} from "@/api/types";
import { RepositoryStatus } from "@/components/ConnectRepository";
import { ExtraAppFields } from "@/components/NewInstanceWithApps";
import { ProjectNameField, useProjectNameCheck } from "@/components/ProjectNameField";
import { RepositoryInput } from "@/components/RepositoryInput";
import { STAGE_LABEL } from "@/components/StageTag";
import { Button, Callout, Field, Segmented, Skeleton, Switch, Tag } from "@/components/app/basics";
import { Modal, useToast } from "@/components/app/overlay";
import { SelectBox } from "@/components/app/select";
import { Input } from "@/components/ui/input";
import { useT } from "@/i18n";
import words from "@/i18n/app-projects";
import projectWords from "@/i18n/projects";
import { useDebounced } from "@/lib/debounced";
import { cleanName, friendlyName } from "@/lib/naming";
import type { ExtraApp } from "@/lib/new-apps";
import { pathPart, pathParts } from "@/lib/path-part";

/** The capability of a framework whose projects can have one app as their repository. */
export const REPOSITORY_APP = "repository_app";
export const takesRepositoryApp = (of: { capabilities?: string[] }): boolean =>
  !!of.capabilities?.includes(REPOSITORY_APP);
/** The frameworks on offer that a new project can be made for from a repository with an app. */
export const useAppFrameworks = (): FrameworkInfo[] =>
  (useFrameworks().data ?? []).filter((one) => one.offered && takesRepositoryApp(one));

const REFERENCE = /^(https:\/\/github\.com\/)?[\w.-]+\/[\w.-]+\/?$/;

export interface CodeChoice {
  version: string;
  apps: AppChoice[];
}

const same = (a: CodeChoice, b: CodeChoice) => JSON.stringify(a) === JSON.stringify(b);

/** The version and the apps beside the project's own, each with its release. `requires`: apps the own one needs. */
export function CodeFields({
  framework,
  versions,
  app,
  requires = [],
  value,
  disabled = false,
  onChange,
}: {
  framework: string;
  versions: string[];
  app: string;
  requires?: string[];
  value: CodeChoice;
  disabled?: boolean;
  onChange: (value: CodeChoice) => void;
}) {
  const t = useT(words).code;
  const { data: offered, isPending } = useOfferedApps(framework, value.version);
  const [extra, setExtra] = useState<ExtraApp | null>(null);
  const chosen = new Map(value.apps.map((one) => [one.name, one]));
  const setApps = (apps: AppChoice[]) => onChange({ ...value, apps });
  // another version has other releases: the newest of each app that is chosen, once they are known
  const chooseVersion = async (version: string) => {
    const found = await api
      .get<{ name: string; url: string; releases: string[] }[]>(
        `/frameworks/${encodeURIComponent(framework)}/apps?version=${encodeURIComponent(version)}`,
      )
      .catch(() => []);
    const releases = new Map(found.map((one) => [one.name, one.releases[0]]));
    onChange({ version, apps: value.apps.map((one) => ({ ...one, ref: releases.get(one.name) ?? one.ref })) });
  };
  const others = value.apps.filter((one) => !(offered ?? []).some((o) => o.name === one.name));
  const ready = extra && /^[a-z][a-z0-9_]*$/.test(extra.name) && extra.ref && !chosen.has(extra.name);
  return (
    <div className="stack" data-testid="code-fields">
      <Field label={t.version}>
        <div style={{ alignSelf: "flex-start" }}>
          <Segmented
            value={value.version}
            options={versions.map((v) => ({ value: v, label: v, disabled }))}
            onChange={(v) => !disabled && v !== value.version && void chooseVersion(v)}
          />
        </div>
      </Field>
      <div className="stack-sm">
        <span className="small muted">{t.apps}</span>
        <div className="new-app">
          <div className="new-app-name">
            <bdi dir="ltr" className="mono">
              {app}
            </bdi>
          </div>
          <Tag>{t.own}</Tag>
        </div>
        {isPending ? (
          <Skeleton height={72} />
        ) : (
          (offered ?? []).map((one) => {
            const at = chosen.get(one.name);
            const always = one.required || requires.includes(one.name);
            const releases = at && !one.releases.includes(at.ref) ? [at.ref, ...one.releases] : one.releases;
            return (
              <div key={one.name} className="new-app">
                <div className="new-app-name">
                  <Switch
                    checked={!!at}
                    disabled={disabled || (always && !!at) || (!at && !one.releases.length)}
                    onChange={(on) =>
                      setApps(
                        on
                          ? [...value.apps, { name: one.name, url: one.url, ref: one.releases[0]! }]
                          : value.apps.filter((a) => a.name !== one.name),
                      )
                    }
                    label={<bdi dir="ltr">{one.name}</bdi>}
                    hint={one.required ? t.required : always ? t.needed : undefined}
                  />
                </div>
                {releases.length ? (
                  <SelectBox
                    dir="ltr"
                    aria-label={t.release(one.name)}
                    value={at?.ref ?? releases[0]!}
                    disabled={disabled || !at}
                    onValueChange={(ref) => setApps(value.apps.map((a) => (a.name === one.name ? { ...a, ref } : a)))}
                  >
                    {releases.map((release) => (
                      <option key={release} value={release}>
                        {release}
                      </option>
                    ))}
                  </SelectBox>
                ) : (
                  <span className="small new-app-problem">{t.noReleases}</span>
                )}
              </div>
            );
          })
        )}
        {!isPending &&
          others.map((one) => (
            <div key={one.name} className="new-app">
              <div className="new-app-name">
                <bdi dir="ltr" className="mono">
                  {one.name}
                </bdi>
              </div>
              <span className="row">
                <bdi dir="ltr" className="mono small">
                  {one.ref}
                </bdi>
                {!disabled && (
                  <Button
                    size="sm"
                    variant="ghost"
                    icon={<Trash2 />}
                    aria-label={t.remove(one.name)}
                    title={t.remove(one.name)}
                    onClick={() => setApps(value.apps.filter((a) => a !== one))}
                  />
                )}
              </span>
            </div>
          ))}
      </div>
      {!disabled &&
        (extra ? (
          <div className="stack-sm">
            <ExtraAppFields
              app={extra}
              taken={[app, ...chosen.keys()]}
              onChange={(change) => setExtra((now) => now && { ...now, ...change })}
              onRemove={() => setExtra(null)}
            />
            <Button
              size="sm"
              icon={<Plus />}
              disabled={!ready}
              onClick={() => {
                setApps([...value.apps, { name: extra.name, url: extra.url.trim(), ref: extra.ref }]);
                setExtra(null);
              }}
            >
              {t.add}
            </Button>
          </div>
        ) : (
          <div>
            <Button size="sm" icon={<Plus />} onClick={() => setExtra({ key: 1, url: "", name: "", ref: "" })}>
              {t.add}
            </Button>
          </div>
        ))}
    </div>
  );
}

/** What the panel found in a repository, or why it cannot be used. */
function Found({
  query,
  children,
}: {
  query: ReturnType<typeof useRepositoryApp>;
  children: (found: RepositoryAppInfo) => ReactNode;
}) {
  const t = useT(words).found;
  if (query.fetchStatus === "idle" && !query.data && !query.error) return null;
  if (query.isFetching && !query.data)
    return (
      <p className="small muted" role="status">
        {t.reading}
      </p>
    );
  if (query.error || !query.data)
    return (
      <Callout tone="warning">
        <b>{t.cannot}</b>
        <br />
        {errorText(query.error)}{" "}
        <Button size="sm" icon={<RefreshCw />} onClick={() => void query.refetch()}>
          {t.again}
        </Button>
      </Callout>
    );
  const found = query.data;
  return (
    <>
      <div className="row-wrap small" data-testid="repository-app">
        <Package size={16} aria-hidden />
        <span className="muted">{t.app}</span>
        <bdi dir="ltr" className="mono">
          {found.app}
        </bdi>
        <Tag>{found.supports.length ? t.supports(found.supports.join(", ")) : t.supportsUnknown}</Tag>
      </div>
      {children(found)}
    </>
  );
}

/** Connect a repository to a project of such a framework that has none: the button and its dialog. */
export function AppProjectConnect({
  project,
}: {
  project: Pick<Project, "id" | "name" | "framework" | "framework_name">;
}) {
  const t = useT(words).connect;
  const toast = useToast();
  const [open, setOpen] = useState(false);
  const [repository, setRepository] = useState("");
  const [edited, setEdited] = useState<CodeChoice | null>(null);
  const typed = useDebounced(repository.trim());
  const query = useRepositoryApp(open && REFERENCE.test(typed) ? { repository: typed, project: project.id } : null);
  const found = typed === repository.trim() ? query.data : undefined;
  const code = edited ?? found?.suggested;
  const connect = useCall(
    () => api.post(`/projects/${encodeURIComponent(project.id)}/connect-repository`, { repository: typed, ...code }),
    [keys.project(project.id), keys.projects, keys.instances],
  );
  const choose = (value: string) => {
    setRepository(value);
    setEdited(null);
  };
  return (
    <>
      <Button size="sm" variant="ghost" icon={<FolderGit2 />} onClick={() => setOpen(true)}>
        {t.button}
      </Button>
      {open && (
        <Modal
          wide
          title={t.title}
          description={project.name}
          onClose={() => setOpen(false)}
          footer={
            <>
              <Button onClick={() => setOpen(false)}>{t.cancel}</Button>
              <Button
                variant="primary"
                icon={<FolderGit2 />}
                disabled={!found || !code}
                loading={connect.isPending}
                onClick={() =>
                  connect.mutate(undefined, {
                    onSuccess: () => {
                      toast("success", t.done);
                      setOpen(false);
                    },
                    onError: (error) => toast("error", t.title, errorText(error)),
                  })
                }
              >
                {t.connect}
              </Button>
            </>
          }
        >
          <div className="stack">
            <p className="small muted">{t.text(project.framework_name ?? "")}</p>
            <Field label={t.title} hint={t.hint}>
              <RepositoryInput value={repository} onChange={choose} onPick={(picked) => choose(picked.url)} />
            </Field>
            <RepositoryStatus address={repository} />
            <Found query={query}>
              {(one) => (
                <>
                  <CodeFields
                    framework={project.framework ?? ""}
                    versions={one.versions}
                    app={one.app}
                    requires={one.requires}
                    value={code ?? one.suggested}
                    onChange={setEdited}
                  />
                  <Callout tone="info">
                    {one.adopts.length ? (
                      <span className="stack-xs">
                        <span>{t.adopts}</span>
                        {one.adopts.map((each) => (
                          <span key={each.instance} className="mono small">
                            <bdi dir="ltr">
                              {each.instance} · {each.branch}
                            </bdi>
                          </span>
                        ))}
                        <span>{t.adoptsKeep}</span>
                      </span>
                    ) : (
                      t.keepsNone
                    )}
                  </Callout>
                </>
              )}
            </Found>
          </div>
        </Modal>
      )}
    </>
  );
}

/** In the settings of a branch: what its instance runs, and how it gets newer code. */
export function BranchCode({
  project,
  branch,
  instance,
}: {
  project: ProjectDetail;
  branch: ProjectBranch;
  instance: Instance | undefined;
}) {
  const t = useT(words).branch;
  const code = project.code;
  if (!code) return null;
  return (
    <section className="card" data-testid="branch-code">
      <div className="card-head">
        <Blocks />
        <h2>{t.title}</h2>
      </div>
      <div className="card-body stack">
        <p className="small muted">{t.text}</p>
        <div className="stack-sm">
          {(instance?.apps ?? []).map((app) => (
            <div key={app.name} className="new-app">
              <bdi dir="ltr" className="mono">
                {app.name}
              </bdi>
              <bdi dir="ltr" className="mono small muted">
                {app.ref}
              </bdi>
            </div>
          ))}
        </div>
        {branch.stage === "production" ? (
          <Callout tone="info">{t.production}</Callout>
        ) : (
          !instance?.settings.auto_update && <p className="small muted">{t.manual}</p>
        )}
        <Link to={`/projects/${pathPart(project.id)}/settings`} viewTransition className="small">
          {t.projectCode}
        </Link>
      </div>
    </section>
  );
}

/** Create the instance of a branch of such a project. */
export function CreateAppInstance({
  project,
  branch,
  production,
  onClose,
  onJob,
}: {
  project: ProjectDetail;
  branch: ProjectBranch;
  production: string | null;
  onClose: () => void;
  onJob: (id: string) => void;
}) {
  const t = useT(words).create;
  const page = useT(projectWords);
  const toast = useToast();
  const [typed, setTyped] = useState<string | null>(null); // null: the suggested name, until someone types
  const { data: plan } = usePlan(project.repository?.url ?? "", branch.name, "");
  // the branch as the project reads it now: an instance made meanwhile stops this one
  const started = project.branches_list.find((b) => b.name === branch.name)?.instances ?? branch.instances;
  const staging = branch.stage === "staging";
  const create = useCall(
    () =>
      api.post<Job | WaitingRequest>(`/projects/${pathPart(project.id)}/branches/${pathParts(branch.name)}/instances`, {
        ...(typed?.trim() ? { name: typed.trim() } : {}),
      }),
    [keys.project(project.id), keys.instances],
  );
  const runs = `${project.framework_name ?? ""} ${project.code?.version ?? ""}`.trim();
  return (
    <Modal
      title={t.title(branch.name)}
      description={staging ? undefined : t.text(STAGE_LABEL[branch.stage], runs)}
      onClose={onClose}
      footer={
        <>
          <Button onClick={onClose}>{t.cancel}</Button>
          <Button
            variant="primary"
            icon={<Plus />}
            loading={create.isPending}
            disabled={started.length > 0 || (staging && !production)}
            onClick={() =>
              create.mutate(undefined, {
                onSuccess: (job) => {
                  toast("success", page.page.created(job.instance), page.page.createdText);
                  onClose();
                  if (!isWaiting(job)) onJob(job.id);
                },
                onError: (error) => toast("error", page.page.notCreated, errorText(error)),
              })
            }
          >
            {t.create}
          </Button>
        </>
      }
    >
      <div className="stack">
        {started.length > 0 && <Callout tone="warning">{page.createDialog.started(started[0]!)}</Callout>}
        {staging ? (
          <Callout tone={production ? "info" : "warning"}>{production ? t.staging(production) : t.without}</Callout>
        ) : branch.stage === "production" ? (
          <Callout tone="info">{t.production}</Callout>
        ) : (
          <p className="small muted">{t.fresh}</p>
        )}
        <Field label={t.name} hint={t.nameHint}>
          <Input
            dir="ltr"
            clearable
            value={typed ?? plan?.name ?? ""}
            maxLength={40}
            onChange={(e) => setTyped(e.target.value)}
          />
        </Field>
        <p className="small muted">{t.time}</p>
      </div>
    </Modal>
  );
}

/** The project's settings: the version and the apps its new instances get. */
export function ProjectCode({ project, editable }: { project: ProjectDetail; editable: boolean }) {
  const t = useT(words).code;
  const toast = useToast();
  const { data: frameworks } = useFrameworks();
  const [edited, setEdited] = useState<CodeChoice | null>(null);
  const save = useCall(
    (code: CodeChoice) => api.patch<Project>(`/projects/${pathPart(project.id)}`, { code }),
    [keys.project(project.id), keys.projects],
  );
  const code = project.code;
  if (!code) return null;
  const kept: CodeChoice = { version: code.version, apps: code.apps };
  const value = edited ?? kept;
  const all = frameworks?.find((one) => one.id === project.framework)?.versions ?? [code.version];
  const versions = all.filter((one) => !code.supports.length || code.supports.includes(one));
  const changed = !same(value, kept);
  return (
    <section className="card" data-testid="project-code">
      <div className="card-head">
        <Blocks />
        <h2>{t.title}</h2>
      </div>
      <div className="card-body stack">
        <p className="small muted">{t.text}</p>
        <CodeFields
          framework={project.framework ?? ""}
          versions={versions}
          app={code.app}
          value={value}
          disabled={!editable}
          onChange={setEdited}
        />
        {editable && (
          <div>
            <Button
              variant="primary"
              disabled={!changed}
              loading={save.isPending}
              onClick={() =>
                save.mutate(value, {
                  onSuccess: () => {
                    setEdited(null);
                    toast("success", t.saved);
                  },
                  onError: (error) => toast("error", t.notSaved, errorText(error)),
                })
              }
            >
              {t.save}
            </Button>
          </div>
        )}
      </div>
    </section>
  );
}

/** A new project of a repository with an app (the New project page, once such a framework is chosen). */
export function NewAppProject({ framework }: { framework: FrameworkInfo }) {
  const all = useT(words);
  const t = all.wizard;
  const toast = useToast();
  const navigate = useNavigate();
  const [repository, setRepository] = useState("");
  const [edited, setEdited] = useState<CodeChoice | null>(null);
  const [typedName, setTypedName] = useState<string | null>(null);
  const typed = useDebounced(repository.trim());
  const query = useRepositoryApp(REFERENCE.test(typed) ? { repository: typed, framework: framework.id } : null);
  const found = typed === repository.trim() ? query.data : undefined;
  const code = edited ?? found?.suggested;
  const name = typedName ?? friendlyName(repository.trim().replace(/\/+$/, ""));
  const create = useCall(
    () =>
      api.post<Project>("/projects", {
        framework: framework.id,
        repository: typed,
        ...(cleanName(name) ? { name: cleanName(name) } : {}),
        ...code,
      }),
    [keys.projects],
  );
  const nameState = useProjectNameCheck(name, undefined, undefined, create.isPending || create.isSuccess);
  const ready = !!found && !!code && !["taken", "hidden", "checking", "empty"].includes(nameState);
  const choose = (value: string) => {
    setRepository(value);
    setEdited(null);
  };
  return (
    <>
      <section className="card">
        <div className="card-head">
          <FolderGit2 />
          <h2>{t.repository}</h2>
        </div>
        <div className="card-body stack">
          <p className="small muted">{all.connect.text(framework.name)}</p>
          <Field label={t.repository} hint={all.connect.hint}>
            <RepositoryInput value={repository} onChange={choose} onPick={(picked) => choose(picked.url)} />
          </Field>
          <RepositoryStatus address={repository} />
          <Found query={query}>
            {(one) => (
              <CodeFields
                framework={framework.id}
                versions={one.versions}
                app={one.app}
                requires={one.requires}
                value={code ?? one.suggested}
                onChange={setEdited}
              />
            )}
          </Found>
        </div>
      </section>
      <section className="card form-end">
        <div className="card-body stack">
          <ProjectNameField
            label={t.project}
            clearable
            value={name}
            state={name || typedName !== null ? nameState : "unchanged"}
            onChange={setTypedName}
          />
          <div className="row-wrap">
            <p className="small muted spacer">{t.summary}</p>
            <Button
              variant="primary"
              icon={<FolderPlus />}
              disabled={!ready}
              loading={create.isPending}
              onClick={() =>
                create.mutate(undefined, {
                  onSuccess: (project) => navigate(`/projects/${pathPart(project.id)}`, { viewTransition: true }),
                  onError: (error) => toast("error", all.found.cannot, errorText(error)),
                })
              }
            >
              {t.create}
            </Button>
          </div>
        </div>
      </section>
    </>
  );
}
