import {
  Archive,
  ArrowUpRight,
  Blocks,
  Box,
  Boxes,
  Building2,
  CircleCheck,
  CircleX,
  Container,
  Cpu,
  FolderGit2,
  GitBranch,
  Layers,
  Package,
  SlidersHorizontal,
} from "lucide-react";
import { useEffect, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router";
import { api, errorText } from "@/api/client";
import {
  keys,
  useCall,
  useCapacity,
  useFrameworks,
  usePlan,
  useInstances,
  useProjects,
  useQuota,
  useSettings,
  useVersions,
} from "@/api/queries";
import { isWaiting, type Engine, type Job, type RepoAccess, type Stage, type WaitingRequest } from "@/api/types";
import queueWords from "@/i18n/capacity-queue";
import { BackupPicker } from "@/components/BackupPicker";
import { BackupText, KeepData } from "@/components/KeepData";
import { ConnectRepositoryButton } from "@/components/ConnectRepository";
import { RepositoryInput } from "@/components/RepositoryInput";
import { CodeAccessNotice, useCodeAccessCheck } from "@/components/CodeAccessCheck";
import { ModulePicker, useModuleChoice } from "@/components/ModulePicker";
import { Page, PageHead, useCan } from "@/components/Shell";
import { Tag, Button, Callout, Field, Segmented, Skeleton, Switch } from "@/components/app/basics";
import { Input } from "@/components/ui/input";
import { SelectBox } from "@/components/app/select";
import { NewInstanceWithApps } from "@/components/NewInstanceWithApps";
import { CapacityNote, LifetimeField, ProjectChoice, RunsChoice, StageChoice } from "@/components/NewInstanceParts";
import { useToast } from "@/components/app/overlay";
import { useT } from "@/i18n";
import { useOdoo } from "@/lib/odoo";
import words from "@/i18n/new-instance";
import moduleWords from "@/i18n/modules";
import engineWords from "@/i18n/kubernetes";
import { PremiumSlot } from "@/premium/components";
import { versionOfBranch } from "@/lib/branch-version";
import { ago, number } from "@/lib/format";
import { useDebounced } from "@/lib/debounced";
import { pathPart } from "@/lib/path-part";
import { NEW_INSTANCE_TOUR } from "@/lib/tour";
import { radioGroupKeys, rovingTabIndex } from "@/lib/radio-group";

export function NewInstancePage() {
  const navigate = useNavigate();
  const toast = useToast();
  const can = useCan();
  const mayUseBackups = can("instances.restore") && can("backups.manage");
  const { data: versions } = useVersions();
  const { data: quota } = useQuota();
  const capacity = useCapacity();
  const { data: settings } = useSettings();
  const setting = (key: string) => settings?.find((s) => s.key === key)?.value;

  const [source, setSource] = useState<"repository" | "plain" | null>(null);
  const [repo, setRepo] = useState("");
  const [branch, setBranch] = useState("");
  const [name, setName] = useState("");
  // plain Odoo lives in a plain project too: one that exists, or a new one made with the instance
  const { data: projectList, isPending: reading } = useProjects();
  const plainProjects = (projectList?.projects ?? []).filter(
    (p) => p.kind === "plain" && (p.framework ?? "odoo") === "odoo",
  );
  // the choice of what the instance runs shows only when this panel offers more than Odoo
  const { offered: forNew } = useOdoo();
  const params = useSearchParams()[0];
  // from the page of a project of plain Odoo: one that exists gets its instances also while Odoo is switched off
  const into = plainProjects.find((p) => p.id === params.get("project"));
  const odoo = forNew || !!into;
  // the same from the page of a project of another application
  const asked = (projectList?.projects ?? []).find((p) => p.kind === "plain" && p.id === params.get("project"));
  const intoOther = asked && !into ? asked : undefined;
  const { data: frameworks, isPending: looking } = useFrameworks();
  const others = (frameworks ?? []).filter((f) => f.offered && f.id !== "odoo");
  const plain = (source ?? (into ? "plain" : "repository")) === "plain";
  const copyOf = params.get("copy") ?? ""; // from "Make a safe copy" on a production instance
  const copied = useInstances().data?.find((one) => one.name === copyOf)?.runtime?.framework;
  const [chosenRuns, setRuns] = useState("");
  const runs = chosenRuns || copied || intoOther?.framework || "odoo";
  const other = others.find((f) => f.id === runs) ?? (odoo ? undefined : others[0]);
  const [pickedProject, setProjectChoice] = useState<string | null>(null);
  const projectChoice = pickedProject ?? into?.id ?? ""; // "": a new project
  const [newProject, setNewProject] = useState("");
  // the name field shows the suggested name (GET /instance-plan without a name) until someone types in it
  const [nameEdited, setNameEdited] = useState(false);
  const [pickedVersion, setPickedVersion] = useState(""); // "": the branch's, else the newest one
  const [edition, setEdition] = useState<"community" | "enterprise">("community");
  const [installModules, setInstallModules] = useState(true);
  const [demo, setDemo] = useState(false);
  const [autoUpdate, setAutoUpdate] = useState(true);
  const [autoPause, setAutoPause] = useState(true);
  const [lifetime, setLifetime] = useState<number | null>(null);
  const [fromBackup, setFromBackup] = useState<string | null>(null);
  const [useBackup, setUseBackup] = useState(false);
  const [keepData, setKeepData] = useState(false); // the backup's data stays as it is (components/KeepData.tsx)
  const [stage, setStage] = useState<Stage>("development");
  const [server, setServer] = useState(""); // "": the project's default server, else the main one (several servers)
  const [engine, setEngine] = useState<Engine>("docker"); // the Kubernetes engine is offered while its beta is on
  const e = useT(engineWords);
  const production = stage === "production";
  const t = useT(words);
  const q = useT(queueWords);

  const [branches, setBranches] = useState<string[] | null>(null);
  const [access, setAccess] = useState<RepoAccess | null>(null);
  const [connected, setConnected] = useState(0); // the repository was connected meanwhile: it is read again
  const [repoError, setRepoError] = useState("");
  const [checking, setChecking] = useState(false);
  const debouncedRepo = useDebounced(repo.trim());

  useEffect(() => {
    if (settings) {
      setAutoUpdate(setting("auto_update") !== false);
      setAutoPause(setting("auto_pause") !== false);
      setLifetime((current) => current ?? Number(setting("delete_after_days") ?? 30));
    }
  }, [settings]);
  const offered = versions?.map((v) => v.version) ?? [];
  const branchVersion = plain ? undefined : versionOfBranch(branch, offered);
  const version = pickedVersion || branchVersion || (offered[offered.length - 1] ?? "");

  useEffect(() => {
    setBranches(null);
    setAccess(null);
    setRepoError("");
    if (!/^(https:\/\/github\.com\/|git@github\.com:)[\w.-]+\/[\w.-]+/.test(debouncedRepo)) return;
    let current = true;
    setChecking(true);
    api
      .get<{ branches: string[]; default: string }>(`/repositories/branches?url=${encodeURIComponent(debouncedRepo)}`)
      .then((found) => {
        if (!current) return;
        setBranches(found.branches);
        setBranch((b) => (b && found.branches.includes(b) ? b : found.default));
      })
      .catch((error) => {
        if (!current) return;
        setRepoError(errorText(error));
        // the report says what applies (the GitHub App not installed there, the repository not selected...) and links to the fix
        api
          .get<RepoAccess>(`/repositories/access?url=${encodeURIComponent(debouncedRepo)}`)
          .then((report) => current && setAccess(report))
          .catch(() => undefined);
      })
      .finally(() => current && setChecking(false));
    return () => {
      current = false;
    };
  }, [debouncedRepo, connected]);

  // the repository, the branch and every submodule's repository can be read: checked before Create, which waits
  // while the first answer is on its way or something is wrong (CREATE_ACCESS_CHECK; components/CodeAccessCheck.tsx)
  const codeAccess = useCodeAccessCheck(!plain && branches ? debouncedRepo : "", branches ? branch : "");

  const typedName = useDebounced(nameEdited ? name.trim() : "");
  const { data: plan } = usePlan(
    plain ? "" : debouncedRepo,
    plain ? "" : branch,
    typedName,
    plain ? version : "",
    plain ? edition : "",
  );
  const { data: suggestion } = usePlan(
    plain ? "" : debouncedRepo,
    plain ? "" : branch,
    "",
    plain ? version : "",
    plain ? edition : "",
  );
  const suggested = plain || (debouncedRepo && branch) ? (suggestion?.name ?? "") : "";
  const shownName = nameEdited ? name : suggested;
  // the suggestion shown: where it comes from; a name typed (or the field emptied): what the instance will be called
  const nameHint = (suggestedText: string) =>
    nameEdited && plan ? (
      <>
        {t.willBe(
          <b key="n" dir="ltr">
            {plan.name}
          </b>,
          <code key="d">{plan.database}</code>,
        )}
      </>
    ) : (
      suggestedText
    );
  const typeName = (value: string) => {
    setNameEdited(true);
    setName(value);
  };
  // a stage brings its own defaults (production: never paused, kept, new code on demand); each can still be changed
  const chooseStage = (next: Stage) => {
    setStage(next);
    const defaults = plan?.stage_defaults?.[next];
    if (!defaults) {
      if (next === "production") {
        setAutoUpdate(false);
        setAutoPause(false);
      }
      return;
    }
    setAutoUpdate(defaults.auto_update);
    setAutoPause(defaults.auto_pause);
    setLifetime(defaults.delete_after_days);
  };
  // Odoo apps and other modules installed with the repository's (the switch under Options)
  const moduleChoice = useModuleChoice({ version, edition });
  const m = useT(moduleWords);
  const productionRefused = production ? (plan?.production?.refusal ?? null) : null;
  const enterpriseAvailable = versions?.find((v) => v.version === version)?.enterprise ?? false;
  useEffect(() => {
    if (!enterpriseAvailable) setEdition("community");
  }, [enterpriseAvailable]);
  useEffect(() => setFromBackup(null), [version, edition]); // the picker only shows backups that fit both
  const kubernetesOffered = plan?.engines?.includes("kubernetes") ?? false;
  useEffect(() => {
    if (!kubernetesOffered || edition === "enterprise") setEngine("docker"); // Community only on Kubernetes (beta)
  }, [kubernetesOffered, edition]);

  const create = useCall(
    () =>
      api.post<Job | WaitingRequest>("/instances", {
        ...(plain ? {} : { repo: repo.trim(), branch: branch || "main" }),
        ...(plain ? (projectChoice ? { project: projectChoice } : { new_project: newProject.trim() }) : {}),
        version,
        edition,
        // plain Odoo without a name: the suggested one shown (odoo-<version>-<edition>-<random>)
        // a repository's instance left with the suggested name: the server names it the same way
        name: (nameEdited ? name.trim() : "") || (plain ? (plan?.name ?? "") : ""),
        install_modules: installModules && !plain,
        ...moduleChoice.request,
        demo: demo && !useBackup,
        stage,
        delete_after_days: production ? 0 : (lifetime ?? 30),
        auto_update: autoUpdate && !plain,
        auto_pause: autoPause && !production,
        ...(useBackup && fromBackup ? { from_backup: fromBackup, ...(keepData ? { keep_data: true } : {}) } : {}),
        ...(server ? { server } : {}),
        ...(engine !== "docker" ? { engine } : {}),
      }),
    [keys.instances, ["quota"], ["capacity-queue"]],
  );

  const waiting = quota?.next_creation_at && quota.next_creation_at * 1000 > Date.now();
  const full =
    (quota?.max_instances != null && quota.instances >= quota.max_instances) ||
    (quota?.max_instances_per_user != null && quota.own_instances >= quota.max_instances_per_user);
  const canCreate =
    !!version &&
    (plain
      ? (!!name.trim() || !!plan) && (!!projectChoice || !!newProject.trim())
      : !!repo.trim() && !!branches && !repoError && !codeAccess.blocking) &&
    !waiting &&
    !full &&
    !capacity?.blocked &&
    !productionRefused &&
    !moduleChoice.tooMany &&
    (!useBackup || !!fromBackup);

  const submit = () =>
    create.mutate(undefined, {
      onSuccess: (job) => {
        if (isWaiting(job)) {
          // over a running limit with CAPACITY_QUEUE on: it waits in line (home page, "Waiting for capacity")
          toast("success", q.queued(job.instance, job.position), q.queuedText);
          navigate("/", { viewTransition: true });
          return;
        }
        toast("success", t.creating(job.instance), t.creatingText);
        navigate(`/i/${pathPart(job.instance)}/activity`, { viewTransition: true });
      },
      onError: (error) => toast("error", t.notCreated, errorText(error)),
    });

  if (other)
    return (
      <Page>
        <PageHead title={t.title}>{t.appsText}</PageHead>
        {(odoo || others.length > 1) && !intoOther && (
          <RunsChoice odoo={odoo} others={others} runs={other.id} onChange={setRuns} />
        )}
        <NewInstanceWithApps
          key={other.id}
          framework={other}
          copyOf={copied === other.id ? copyOf : ""}
          into={intoOther?.framework === other.id ? intoOther.id : ""}
        />
      </Page>
    );
  if (!odoo)
    return (
      <Page>
        <PageHead title={t.title} />
        {looking || reading ? <Skeleton height={400} /> : <Callout tone="warning">{t.nothingOffered}</Callout>}
      </Page>
    );
  return (
    <Page>
      <PageHead title={t.title} tour={NEW_INSTANCE_TOUR}>
        {t.text}
      </PageHead>

      {others.length > 0 && !into && <RunsChoice odoo others={others} runs={runs} onChange={setRuns} />}
      {(waiting || full) && (
        <Callout tone="warning">
          {full ? t.limitReached : t.cooldown(number(quota?.cooldown_minutes), ago(quota!.next_creation_at))}
        </Callout>
      )}

      <div className="new-instance-grid">
        <div className="stack">
          <section className="card" data-tour="new-code">
            <div className="card-head">
              <FolderGit2 />
              <h2>{t.code}</h2>
            </div>
            <div className="card-body form-grid">
              {forNew && (
                <div className="full grid-2" role="radiogroup" aria-label={t.code} onKeyDown={radioGroupKeys}>
                  <button
                    type="button"
                    className="choice"
                    role="radio"
                    aria-checked={!plain}
                    tabIndex={plain ? -1 : 0}
                    onClick={() => setSource("repository")}
                  >
                    <FolderGit2 />
                    <span>
                      <span className="t">{t.fromRepository}</span>
                      <br />
                      <span className="d">{t.fromRepositoryText}</span>
                    </span>
                  </button>
                  <button
                    type="button"
                    className="choice"
                    role="radio"
                    aria-checked={plain}
                    tabIndex={plain ? 0 : -1}
                    onClick={() => setSource("plain")}
                  >
                    <Box />
                    <span>
                      <span className="t">{t.plain}</span>
                      <br />
                      <span className="d">{t.plainText}</span>
                    </span>
                  </button>
                </div>
              )}
              {plain ? (
                <>
                  <ProjectChoice
                    projects={plainProjects}
                    existingOnly={!forNew}
                    chosen={projectChoice}
                    onChoose={setProjectChoice}
                    newName={newProject}
                    onNewName={setNewProject}
                  />
                  <Field className="full" label={t.name} hint={nameHint(t.suggestedPlain)}>
                    <Input
                      dir="ltr"
                      clearable
                      placeholder="sales-demo"
                      value={shownName}
                      onChange={(e) => typeName(e.target.value)}
                      maxLength={40}
                    />
                  </Field>
                </>
              ) : (
                <>
                  <Field
                    className="full"
                    label={t.repository}
                    error={repoError}
                    hint={checking ? t.checking : branches ? t.branchesFound(branches.length) : t.repositoryHint}
                  >
                    <RepositoryInput
                      value={repo}
                      invalid={!!repoError}
                      onChange={setRepo}
                      onPick={(r) => {
                        setRepo(r.url);
                        setBranch(r.default_branch ?? "");
                      }}
                      onConnected={() => setConnected((n) => n + 1)}
                    />
                  </Field>
                  <Field label={t.branch} hint={t.branchHint}>
                    {branches ? (
                      <SelectBox dir="ltr" value={branch} onValueChange={(value) => setBranch(value)}>
                        {branches.map((b) => (
                          <option key={b}>{b}</option>
                        ))}
                      </SelectBox>
                    ) : (
                      <div className="input-group">
                        <GitBranch />
                        <Input
                          dir="ltr"
                          placeholder="main"
                          value={branch}
                          onChange={(e) => setBranch(e.target.value)}
                          disabled={!!repo.trim()}
                        />
                      </div>
                    )}
                  </Field>
                  <Field label={t.name} hint={nameHint(t.suggestedRepository)}>
                    <Input
                      dir="ltr"
                      clearable
                      placeholder="sales-demo"
                      value={shownName}
                      onChange={(e) => typeName(e.target.value)}
                      maxLength={40}
                    />
                  </Field>
                  {access && (
                    <div className="full stack-sm">
                      {access.repositories.map((r) => (
                        <div key={r.url} className="row small" style={{ flexWrap: "wrap" }}>
                          {r.ok ? (
                            <CircleCheck size={16} color="var(--positive)" />
                          ) : (
                            <CircleX size={16} color="var(--negative)" />
                          )}
                          <bdi className="truncate" dir="ltr">
                            {r.url}
                          </bdi>
                          <Tag>{r.role}</Tag>
                          {!r.ok && r.problem !== repoError && (
                            <span style={{ color: "var(--negative)" }}>{r.problem}</span>
                          )}
                          {!r.ok && r.repo && can("github.manage") && (
                            <ConnectRepositoryButton repository={r.repo} onReady={() => setConnected((n) => n + 1)} />
                          )}
                          {!r.ok &&
                            !(r.repo && can("github.manage")) &&
                            r.fix?.url &&
                            (r.fix.url.startsWith("/") ? (
                              <Button asChild size="sm">
                                <Link to={r.fix.url} viewTransition>
                                  {r.fix.label}
                                </Link>
                              </Button>
                            ) : (
                              <Button asChild size="sm">
                                <a href={r.fix.url} target="_blank" rel="noreferrer">
                                  {r.fix.label} <ArrowUpRight className="flip-rtl" />
                                </a>
                              </Button>
                            ))}
                        </div>
                      ))}
                      {!access.all_ok && !can("github.manage") && !access.repositories.some((r) => r.fix) && (
                        <Callout tone="warning">
                          {t.cannotRead(
                            <Link key="l" to="/github" viewTransition>
                              {t.githubAccess}
                            </Link>,
                          )}
                        </Callout>
                      )}
                    </div>
                  )}
                  {branches && branch && (
                    <div className="full">
                      <CodeAccessNotice access={codeAccess} />
                    </div>
                  )}
                </>
              )}
            </div>
          </section>

          <section className="card">
            <div className="card-head">
              <Package />
              <h2>Odoo</h2>
            </div>
            <div className="card-body stack">
              <Field
                label={t.version}
                hint={branchVersion && branchVersion === version ? t.versionFromBranch : t.versionHint}
              >
                {versions ? (
                  <div
                    className="segmented"
                    style={{ alignSelf: "flex-start", flexWrap: "wrap" }}
                    role="radiogroup"
                    aria-label={t.version}
                    onKeyDown={radioGroupKeys}
                  >
                    {versions.map((v, index) => (
                      <button
                        key={v.version}
                        type="button"
                        role="radio"
                        aria-checked={v.version === version}
                        tabIndex={rovingTabIndex(
                          v.version === version,
                          index,
                          versions.some((other) => other.version === version),
                        )}
                        onClick={() => setPickedVersion(v.version)}
                        title={v.enterprise ? t.communityAndEnterprise : "Community"}
                      >
                        <span className="mono">{v.version}</span>
                      </button>
                    ))}
                  </div>
                ) : (
                  <span className="faint">{t.loadingVersions}</span>
                )}
              </Field>
              <Field label={t.edition}>
                <div data-tour="new-edition">
                  <Segmented
                    brand
                    value={edition}
                    options={[
                      { value: "community", label: "Community", icon: <Package /> },
                      { value: "enterprise", label: "Enterprise", icon: <Building2 />, disabled: !enterpriseAvailable },
                    ]}
                    onChange={setEdition}
                  />
                </div>
                <p className="xsmall muted" role="status">
                  {edition === "enterprise"
                    ? t.enterpriseText
                    : !enterpriseAvailable
                      ? t.enterpriseMissing(version || t.thisVersion)
                      : t.communityText}
                </p>
              </Field>
            </div>
          </section>

          <section className="card" data-tour="new-stage">
            <div className="card-head">
              <Layers />
              <h2>{t.stage}</h2>
            </div>
            <div className="card-body stack">
              <StageChoice stage={stage} onChange={chooseStage} />
              {productionRefused && <Callout tone="warning">{productionRefused}</Callout>}
            </div>
          </section>

          <section className="card">
            <div className="card-head">
              <Blocks />
              <h2>{m.title}</h2>
            </div>
            <div className="card-body">
              <ModulePicker choice={moduleChoice} note={useBackup ? m.fromBackup : undefined} />
            </div>
          </section>

          {kubernetesOffered && (
            <section className="card">
              <div className="card-head">
                <Cpu />
                <div className="spacer">
                  <h2>{e.engine}</h2>
                  <div className="sub">{e.engineText}</div>
                </div>
              </div>
              <div className="card-body">
                <div className="grid-2" role="radiogroup" aria-label={e.engine} onKeyDown={radioGroupKeys}>
                  <button
                    type="button"
                    className="choice"
                    role="radio"
                    aria-checked={engine === "docker"}
                    tabIndex={engine === "docker" ? 0 : -1}
                    onClick={() => setEngine("docker")}
                  >
                    <Container />
                    <span>
                      <span className="t">{e.docker}</span>
                      <br />
                      <span className="d">{e.dockerText}</span>
                    </span>
                  </button>
                  <button
                    type="button"
                    className="choice"
                    role="radio"
                    aria-checked={engine === "kubernetes"}
                    tabIndex={engine === "kubernetes" ? 0 : -1}
                    disabled={edition === "enterprise"}
                    onClick={() => setEngine("kubernetes")}
                  >
                    <Boxes />
                    <span>
                      <span className="t">
                        {e.kubernetes} <Tag tone="accent">{e.beta}</Tag>
                      </span>
                      <br />
                      <span className="d">{e.kubernetesText}</span>
                    </span>
                  </button>
                </div>
              </div>
            </section>
          )}

          {/* several servers (premium): which server the instance goes to */}
          <PremiumSlot
            name="instance.create.server"
            props={{ value: server, onChange: setServer, servers: plan?.servers ?? [], fromBackup: useBackup }}
          />

          {mayUseBackups && (
            <section className="card">
              <div className="card-head">
                <Archive />
                <h2>{t.fromBackup}</h2>
                <span className="sub">{t.optional}</span>
                <span className="spacer" />
                <Switch checked={useBackup} onChange={setUseBackup} label={t.useBackup} />
              </div>
              {useBackup && (
                <div className="card-body stack">
                  <BackupText version={version} kept={keepData} />
                  <BackupPicker
                    version={version}
                    edition={edition}
                    value={fromBackup}
                    onChange={setFromBackup}
                    onlyCompatible
                  />
                  <KeepData
                    file={fromBackup}
                    request={{
                      ...(plain ? { project: projectChoice } : { repo: repo.trim(), branch: branch || "main" }),
                      name: typedName || (plain ? (plan?.name ?? "") : ""),
                      version,
                      edition,
                      stage,
                    }}
                    value={keepData}
                    onChange={setKeepData}
                  />
                </div>
              )}
            </section>
          )}
        </div>

        <aside className="stack">
          <section className="card">
            <div className="card-head">
              <SlidersHorizontal />
              <h2>{t.options}</h2>
            </div>
            <div className="card-body stack">
              {!plain && (
                <Switch
                  checked={installModules}
                  onChange={setInstallModules}
                  label={useBackup ? t.installMissing : t.install}
                  hint={useBackup ? t.installMissingHint : t.installHint}
                />
              )}
              {!useBackup && <Switch checked={demo} onChange={setDemo} label={t.demo} hint={t.demoHint} />}
              {!plain && (
                <Switch checked={autoUpdate} onChange={setAutoUpdate} label={t.autoUpdate} hint={t.autoUpdateHint} />
              )}
              {production ? (
                <p className="small muted">{t.productionNote}</p>
              ) : (
                <>
                  <Switch checked={autoPause} onChange={setAutoPause} label={t.autoPause} hint={t.autoPauseHint} />
                  <LifetimeField days={lifetime ?? 30} onChange={setLifetime} />
                </>
              )}
            </div>
            <div className="card-foot">
              <Button
                variant="primary"
                size="lg"
                block
                loading={create.isPending}
                disabled={!canCreate}
                onClick={submit}
                data-tour="new-create"
              >
                {t.create}
              </Button>
            </div>
          </section>
          <CapacityNote />
          {quota?.max_running_own ? (
            <p className="xsmall faint" style={{ textAlign: "center" }}>
              {t.running(quota.running_own ?? 0, quota.max_running_own)}
            </p>
          ) : null}
          {quota && (quota.max_instances || quota.max_instances_per_user) && (
            <p className="xsmall faint" style={{ textAlign: "center" }}>
              {quota.max_instances ? t.onServer(quota.instances, quota.max_instances) : ""}
              {quota.max_instances && quota.max_instances_per_user ? " · " : ""}
              {quota.max_instances_per_user ? t.yours(quota.own_instances, quota.max_instances_per_user) : ""}
            </p>
          )}
        </aside>
      </div>
    </Page>
  );
}
