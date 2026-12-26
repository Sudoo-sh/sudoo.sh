// New instance of a framework whose code is a set of apps (pages/NewInstance.tsx shows it once one is chosen): the
// version, the apps with the release or branch of each, the stage, the project and the options.

import { Blocks, Copy, Database, Layers, Package, Plus, SlidersHorizontal, Tag as TagIcon, Trash2 } from "lucide-react";
import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { useNavigate } from "react-router";
import { api, errorText } from "@/api/client";
import {
  keys,
  useCall,
  useCapacity,
  useInstances,
  useOfferedApps,
  usePlan,
  useProjects,
  useQuota,
} from "@/api/queries";
import { isWaiting, type FrameworkInfo, type Job, type Stage, type WaitingRequest } from "@/api/types";
import { CannotNow, CapacityNote, LifetimeField, ProjectChoice, StageChoice } from "@/components/NewInstanceParts";
import { useCan } from "@/components/Shell";
import { Button, Callout, Field, Segmented, Skeleton, Switch } from "@/components/app/basics";
import { useToast } from "@/components/app/overlay";
import { SelectBox } from "@/components/app/select";
import { Input } from "@/components/ui/input";
import { useT } from "@/i18n";
import queueWords from "@/i18n/capacity-queue";
import words from "@/i18n/new-instance";
import { COPY_STAGES, copySources } from "@/lib/copies";
import { useDebounced } from "@/lib/debounced";
import { appNameOf, type ExtraApp, wantedApps } from "@/lib/new-apps";
import { pathPart } from "@/lib/path-part";
import { radioGroupKeys } from "@/lib/radio-group";

const ADDRESS = /^https:\/\/[\w.-]+\/[\w.-]+\/[\w.-]+/;

export function NewInstanceWithApps({
  framework,
  copyOf = "",
  into = "",
}: {
  framework: FrameworkInfo;
  copyOf?: string;
  /** the project whose page it was opened from */
  into?: string;
}) {
  const can = useCan();
  const client = useQueryClient();
  const navigate = useNavigate();
  const toast = useToast();
  const t = useT(words);
  const q = useT(queueWords);
  const { data: quota } = useQuota();
  const capacity = useCapacity();
  const { data: projectList } = useProjects();
  const own = (projectList?.projects ?? []).filter((p) => p.kind === "plain" && p.framework === framework.id);

  // a safe copy: the data, the version, the apps and the project of a production instance
  const { data: instances } = useInstances();
  const sources = can("instances.restore") ? copySources(instances ?? [], framework.id) : [];
  const [copying, setCopying] = useState(!!copyOf);
  const [chosenSource, setChosenSource] = useState(copyOf);
  const source = copying ? (sources.find((one) => one.name === chosenSource) ?? sources[0]) : undefined;

  const [version, setVersion] = useState(framework.versions[0] ?? "");
  const { data: offered, error, refetch } = useOfferedApps(framework.id, version);
  const [without, setWithout] = useState<string[]>([]); // offered apps switched off
  const [releases, setReleases] = useState<Record<string, string>>({}); // by app; its newest release without one
  const [extra, setExtra] = useState<ExtraApp[]>([]);
  const [stage, setStage] = useState<Stage>(copyOf ? "staging" : "development");
  const [chosenProject, setProject] = useState<string | null>(null);
  const project = chosenProject ?? into; // "": a new one
  const [newProject, setNewProject] = useState("");
  const [name, setName] = useState<string | null>(null); // null: the suggested one, until someone types
  const [autoPause, setAutoPause] = useState<boolean | null>(null); // null: the stage's default
  const [lifetime, setLifetime] = useState<number | null>(null);

  // only once one is switched off: what is left decides what the instance is called
  const chosenNames = without.length
    ? (offered ?? [])
        .filter((app) => !without.includes(app.name))
        .map((app) => app.name)
        .join(",")
    : "";
  const { data: plan } = usePlan(
    "",
    "",
    "",
    source?.runtime?.version ?? version,
    "",
    framework.id,
    source ? (source.apps ?? []).map((app) => app.name).join(",") : chosenNames,
  );
  const production = stage === "production";
  const refused = production ? (plan?.production.refusal ?? null) : null;
  const defaults = plan?.stage_defaults[stage];
  const pauses = autoPause ?? defaults?.auto_pause ?? true;
  const days = lifetime ?? defaults?.delete_after_days ?? 30;
  const shownName = name ?? plan?.name ?? "";
  const apps = wantedApps(offered ?? [], without, releases, extra);

  const chooseVersion = (next: string) => {
    setVersion(next);
    setReleases({}); // another version has other releases
  };
  const chooseStage = (next: Stage) => {
    setStage(next);
    setAutoPause(null);
    setLifetime(null);
  };

  const chooseStart = (copy: boolean) => {
    setCopying(copy);
    chooseStage(copy ? "staging" : "development");
  };

  const create = useCall(
    () =>
      api.post<Job | WaitingRequest>("/instances", {
        framework: framework.id,
        ...(source
          ? { copy_of: source.name }
          : { version, apps, ...(project ? { project } : { new_project: newProject.trim() }) }),
        name: shownName.trim(),
        stage,
        auto_pause: pauses && !production,
        delete_after_days: production ? 0 : days,
      }),
    [keys.instances, ["quota"], ["capacity-queue"]],
  );
  const full =
    (quota?.max_instances != null && quota.instances >= quota.max_instances) ||
    (quota?.max_instances_per_user != null && quota.own_instances >= quota.max_instances_per_user);
  const cooling = !!quota?.next_creation_at && quota.next_creation_at * 1000 > Date.now();
  // a copy runs the code of the other instance: nothing is built for it
  const cannot = !copying && !!framework.problem;
  const canCreate =
    !cannot &&
    (copying ? !!source : apps !== null && (!!project || !!newProject.trim())) &&
    !!shownName.trim() &&
    !refused &&
    !full &&
    !cooling;

  const submit = () =>
    create.mutate(undefined, {
      onSuccess: (job) => {
        if (isWaiting(job)) {
          toast("success", q.queued(job.instance, job.position), q.queuedText);
          navigate("/", { viewTransition: true });
          return;
        }
        toast("success", t.creating(job.instance), source ? t.creatingText : t.creatingAppsText);
        navigate(`/i/${pathPart(job.instance)}/activity`, { viewTransition: true });
      },
      onError: (failure) => toast("error", t.notCreated, errorText(failure)),
    });

  return (
    <>
      {full && <Callout tone="warning">{t.limitReached}</Callout>}
      {cannot && (
        <CannotNow framework={framework} onRetry={() => void client.invalidateQueries({ queryKey: ["frameworks"] })} />
      )}
      <div className="new-instance-grid">
        <div className="stack">
          {(sources.length > 0 || copying) && (
            <section className="card">
              <div className="card-head">
                <Database />
                <h2>{t.startWith}</h2>
              </div>
              <div className="card-body stack">
                <div className="grid-2" role="radiogroup" aria-label={t.startWith} onKeyDown={radioGroupKeys}>
                  {[
                    { copy: false, icon: <Package />, title: t.startEmpty, text: t.startEmptyText },
                    { copy: true, icon: <Copy />, title: t.startCopy, text: t.startCopyText },
                  ].map((choice) => (
                    <button
                      key={String(choice.copy)}
                      type="button"
                      className="choice"
                      role="radio"
                      aria-checked={copying === choice.copy}
                      tabIndex={copying === choice.copy ? 0 : -1}
                      onClick={() => chooseStart(choice.copy)}
                    >
                      {choice.icon}
                      <span>
                        <span className="t">{choice.title}</span>
                        <br />
                        <span className="d">{choice.text}</span>
                      </span>
                    </button>
                  ))}
                </div>
                {copying && instances && !source && <Callout tone="warning">{t.copyNone}</Callout>}
                {source && (
                  <>
                    <Field label={t.copySource} hint={t.copySourceHint(source.project?.name ?? "")}>
                      <SelectBox dir="ltr" value={source.name} onValueChange={setChosenSource}>
                        {sources.map((one) => (
                          <option key={one.name} value={one.name}>
                            {one.name}
                          </option>
                        ))}
                      </SelectBox>
                    </Field>
                    <Callout>
                      <b>{t.copySafe}</b>
                      <br />
                      {t.copySafeText}
                    </Callout>
                  </>
                )}
              </div>
            </section>
          )}
          {!copying && (
            <>
              <section className="card">
                <div className="card-head">
                  <Package />
                  <h2>{framework.name}</h2>
                </div>
                <div className="card-body stack">
                  <Field label={t.version} hint={t.appsVersionHint(framework.name)}>
                    <div style={{ alignSelf: "flex-start" }}>
                      <Segmented
                        value={version}
                        options={framework.versions.map((v) => ({ value: v, label: v }))}
                        onChange={chooseVersion}
                      />
                    </div>
                  </Field>
                </div>
              </section>

              <section className="card">
                <div className="card-head">
                  <Blocks />
                  <div className="spacer">
                    <h2>{t.apps}</h2>
                    <div className="sub">{t.appsHint}</div>
                  </div>
                </div>
                <div className="card-body stack">
                  {error ? (
                    <Callout tone="danger">
                      {errorText(error)}{" "}
                      <Button size="sm" onClick={() => void refetch()}>
                        {t.tryAgain}
                      </Button>
                    </Callout>
                  ) : !offered ? (
                    <Skeleton height={96} />
                  ) : (
                    offered.map((app) => {
                      const on = app.required || !without.includes(app.name);
                      return (
                        <div key={app.name} className="new-app">
                          <div className="new-app-name">
                            <Switch
                              checked={on}
                              disabled={app.required}
                              onChange={(want) =>
                                setWithout((names) =>
                                  want ? names.filter((n) => n !== app.name) : [...names, app.name],
                                )
                              }
                              label={<bdi dir="ltr">{app.name}</bdi>}
                              hint={app.required ? t.appRequired : undefined}
                            />
                          </div>
                          {app.problem ? (
                            on && <span className="small new-app-problem">{t.noReleases}</span>
                          ) : (
                            <SelectBox
                              dir="ltr"
                              aria-label={t.releaseOf(app.name)}
                              value={releases[app.name] ?? app.releases[0] ?? ""}
                              disabled={!on}
                              onValueChange={(ref) => setReleases((all) => ({ ...all, [app.name]: ref }))}
                            >
                              {app.releases.map((release) => (
                                <option key={release} value={release}>
                                  {release}
                                </option>
                              ))}
                            </SelectBox>
                          )}
                        </div>
                      );
                    })
                  )}
                  {extra.map((app, index) => (
                    <ExtraAppFields
                      key={app.key}
                      app={app}
                      taken={[
                        ...(offered ?? []).map((o) => o.name),
                        ...extra.filter((o) => o !== app).map((o) => o.name),
                      ]}
                      onChange={(change) =>
                        setExtra((all) => all.map((one, i) => (i === index ? { ...one, ...change } : one)))
                      }
                      onRemove={() => setExtra((all) => all.filter((_, i) => i !== index))}
                    />
                  ))}
                  <div>
                    <Button
                      size="sm"
                      icon={<Plus />}
                      onClick={() =>
                        setExtra((all) => [
                          ...all,
                          { key: Math.max(0, ...all.map((one) => one.key)) + 1, url: "", name: "", ref: "" },
                        ])
                      }
                    >
                      {t.addApp}
                    </Button>
                  </div>
                </div>
              </section>
            </>
          )}

          <section className="card">
            <div className="card-head">
              <Layers />
              <h2>{t.stage}</h2>
            </div>
            <div className="card-body stack">
              <StageChoice stage={stage} onChange={chooseStage} only={copying ? COPY_STAGES : undefined} />
              {refused && <Callout tone="warning">{refused}</Callout>}
            </div>
          </section>

          <section className="card">
            <div className="card-head">
              <TagIcon />
              <h2>{copying ? t.name : t.nameAndProject}</h2>
            </div>
            <div className="card-body form-grid">
              {!copying && (
                <ProjectChoice
                  projects={own}
                  chosen={project}
                  onChoose={setProject}
                  newName={newProject}
                  onNewName={setNewProject}
                />
              )}
              <Field className="full" label={t.name} hint={t.nameHint}>
                <Input
                  dir="ltr"
                  clearable
                  placeholder="sales-demo"
                  value={shownName}
                  onChange={(e) => setName(e.target.value)}
                  maxLength={40}
                />
              </Field>
            </div>
          </section>
        </div>

        <aside className="stack">
          <section className="card">
            <div className="card-head">
              <SlidersHorizontal />
              <h2>{t.options}</h2>
            </div>
            <div className="card-body stack">
              {production ? (
                <p className="small muted">{t.productionNote}</p>
              ) : (
                <>
                  <Switch checked={pauses} onChange={setAutoPause} label={t.autoPause} hint={t.autoPauseHint} />
                  <LifetimeField days={days} onChange={setLifetime} />
                </>
              )}
              <p className="small muted">{copying ? t.copyTime : t.appsTime}</p>
            </div>
            <div className="card-foot">
              <Button
                variant="primary"
                size="lg"
                block
                loading={create.isPending}
                disabled={!canCreate || !!capacity?.blocked}
                onClick={submit}
              >
                {t.create}
              </Button>
            </div>
          </section>
          <CapacityNote />
        </aside>
      </div>
    </>
  );
}

/** One more app, by the address of its repository: its branches are read, and its name is suggested from it. */
export function ExtraAppFields({
  app,
  taken,
  onChange,
  onRemove,
}: {
  app: ExtraApp;
  taken: string[];
  onChange: (change: Partial<ExtraApp>) => void;
  onRemove: () => void;
}) {
  const t = useT(words);
  const url = useDebounced(app.url.trim());
  const [branches, setBranches] = useState<string[] | null>(null);
  const [problem, setProblem] = useState("");
  useEffect(() => {
    setBranches(null);
    setProblem("");
    if (!ADDRESS.test(url)) return;
    let current = true;
    api
      .get<{ branches: string[]; default: string }>(`/repositories/branches?url=${encodeURIComponent(url)}`)
      .then((found) => {
        if (!current) return;
        setBranches(found.branches);
        onChange({ name: appNameOf(url), ref: found.default });
      })
      .catch((failure) => current && setProblem(errorText(failure)));
    return () => {
      current = false;
    };
    // the fields are filled once for each address, not when they change
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [url]);
  return (
    <div className="new-app-extra">
      <Field className="full" label={t.appAddress} error={problem} hint={t.appAddressHint}>
        <Input
          dir="ltr"
          placeholder="https://github.com/owner/repository"
          value={app.url}
          onChange={(e) => onChange({ url: e.target.value, ref: "", name: "" })}
        />
      </Field>
      <Field label={t.branch}>
        <SelectBox dir="ltr" value={app.ref} disabled={!branches} onValueChange={(ref) => onChange({ ref })}>
          {(branches ?? []).map((branch) => (
            <option key={branch} value={branch}>
              {branch}
            </option>
          ))}
        </SelectBox>
      </Field>
      <Field label={t.appName} hint={t.appNameHint} error={taken.includes(app.name) && app.name ? t.appTwice : ""}>
        <Input dir="ltr" value={app.name} onChange={(e) => onChange({ name: e.target.value })} maxLength={60} />
      </Field>
      <div className="full">
        <Button size="sm" variant="ghost" icon={<Trash2 />} onClick={onRemove}>
          {t.removeApp}
        </Button>
      </div>
    </div>
  );
}
