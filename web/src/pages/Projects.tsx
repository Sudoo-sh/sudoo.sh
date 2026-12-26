// The Projects pages (the Odoo.sh model): the list of projects (one GitHub repository each), a project (its branches
// by stage in a workspace, components/ProjectWorkspace.tsx), the project's settings, and the new-project wizard (link
// a repository, or create a new, empty one through the GitHub App).

import { ProjectMasking } from "@/components/ProjectMasking";
import {
  Activity,
  Archive,
  Bell,
  ArrowUpRight,
  Boxes,
  FolderGit2,
  FolderPlus,
  GitBranch,
  Hammer,
  Layers,
  LayoutGrid,
  Plus,
  RefreshCw,
  RotateCcw,
  Rows3,
  Search,
  ShieldCheck,
  UserRoundCheck,
  Trash2,
} from "lucide-react";
import { useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router";
import { api, ApiError, errorText } from "@/api/client";
import {
  keys,
  useCall,
  useDeletedInstances,
  isTrashed,
  useInstances,
  useLiveInstances,
  useProject,
  useProjects,
  useRepositoryOwners,
  useVersions,
} from "@/api/queries";
import { TagsEditor } from "@/components/ProjectTags";
import cardWords from "@/i18n/project-cards";
import type { Permission, Project, ProjectDetail, ProjectMeta, ProjectOptions } from "@/api/types";
import { AccessTab } from "@/components/ProjectAccess";
import { ClientsTab, ClosedNotice } from "@/components/ClientAccess";
import { RepositoryInput } from "@/components/RepositoryInput";
import { RepositoryStatus } from "@/components/ConnectRepository";
import { GitHubCheckCard } from "@/components/GitHubCheckCard";
import { ProjectAuditLink } from "@/components/ProjectAuditLink";
import { ProjectBackups } from "@/components/ProjectBackups";
import { ProjectBuildDefaults } from "@/components/BuildOptions";
import { SubmoduleProjects } from "@/components/SubmoduleProjects";
import { ProjectResources } from "@/components/ProjectResources";
import { ProjectOpenOdoo } from "@/components/OpenOdooSettings";
import { ColumnsMenu, Parts } from "@/components/Customise";
import { AREAS } from "@/lib/ui-layout-registry";
import { ProjectCodeChecks } from "@/components/CodeChecks";
import { ProjectBackupSchedule } from "@/components/BackupScheduleSettings";
import { ProjectDeployWindows } from "@/components/DeployWindows";
import { ServerPin } from "@/components/ServerPin";
import { ProjectStarterData } from "@/components/StarterDataRules";
import { ProjectBuilds } from "@/components/ProjectBuilds";
import { ProjectNotifications } from "@/components/ProjectNotifications";
import { ProjectStatus } from "@/components/ProjectStatus";
import { ProjectWorkspace, type ProjectHeadBranch } from "@/components/ProjectWorkspace";
import { CreateMenu } from "@/components/CreateMenu";
import { PullRequestPreviews } from "@/components/PullRequestPreviews";
import { RepoGuard } from "@/components/RepoGuard";
import { ProjectInstances } from "@/components/ProjectInstances";
import { PlainInstances } from "@/components/ProjectConnect";
import { NewAppProject, ProjectCode, useAppFrameworks } from "@/components/AppProject";
import { RunsChoice } from "@/components/NewInstanceParts";
import { OdooshMove } from "@/components/OdooshMove";
import { OdooshSsh } from "@/components/OdooshSsh";
import { ProjectMove } from "@/components/ProjectMove";
import { ProjectDangerZone } from "@/components/ProjectDelete";
import { ProjectHandoff } from "@/components/ProjectHandoff";
import { StagingRefresh } from "@/components/StagingRefresh";
import { Page, PageHead, useCan, useMe, usePageTitleParts, useSubCrumb } from "@/components/Shell";
import { Button, Callout, Empty, Field, LoadFailed, Segmented, Skeleton, Switch, Tag } from "@/components/app/basics";
import {
  PRODUCTION_STATES,
  PROJECT_SORTS,
  ProjectCard,
  ProjectCardSkeleton,
  ProjectTable,
  PROJECT_COLUMNS,
  productionOf,
  searchRows,
  sortRows,
  useListSettings,
  useProjectRows,
  type ProductionState,
  type ProjectSort,
} from "@/components/ProjectList";
import { readRemembered } from "@/lib/remembered";
import { oneOf, usePreference, usePreferencesReady } from "@/lib/preferences";
import { Input } from "@/components/ui/input";
import { SelectBox } from "@/components/app/select";
import { SettingRow } from "@/components/app/setting-row";
import { OdooUpdatesSetting } from "@/components/OdooUpdates";
import odooUpdateWords from "@/i18n/odoo-updates";
import { useToast } from "@/components/app/overlay";
import { bucketCounts, inBucket, PROJECT_BUCKETS, type ProjectBucket } from "@/lib/project-buckets";
import { OverflowLinks } from "@/components/app/OverflowLinks";
import statusWords from "@/i18n/status";
import { useT } from "@/i18n";
import { useNewProjects, useOdoo } from "@/lib/odoo";
import common from "@/i18n/common";
import buildWords from "@/i18n/builds";
import words from "@/i18n/projects";
import clientWords from "@/i18n/clients";
import appWords from "@/i18n/app-projects";
import { cleanName, friendlyName } from "@/lib/naming";
import { pathPart } from "@/lib/path-part";
import { ProjectNameField, useProjectNameCheck } from "@/components/ProjectNameField";
import { ProjectAddress } from "@/components/ProjectAddress";
import { ProjectPictures } from "@/components/ProjectPictures";
import { ProjectIcon } from "@/components/ProjectArt";
import { PROJECTS_TOUR } from "@/lib/tour";
import { useClearDissolve } from "@/components/app/effects";
import { otherVersion, projectKind, projectVersion } from "@/lib/runs";

function useInstanceMap() {
  const { data } = useLiveInstances();
  return useMemo(() => new Map((data ?? []).map((i) => [i.name, i])), [data]);
}

// ---------------------------------------------------------------- the list

interface ProjectFilters {
  status?: string;
  version?: string;
  tag?: string;
  bucket?: string;
}
const NO_FILTERS: ProjectFilters = {};
const isProjectFilters = (value: unknown): value is ProjectFilters =>
  Boolean(value) &&
  typeof value === "object" &&
  !Array.isArray(value) &&
  Object.values(value as object).every((v) => typeof v === "string");

export function ProjectsPage() {
  const can = useCan();
  const { data, isPending, isError, error, refetch } = useProjects();
  const instances = useInstanceMap();
  const t = useT(words);
  const b = t.browse;
  const [params, setParams] = useSearchParams();
  const query = params.get("q") ?? "";
  // the query is in the address (?q=): it can be shared, and it survives a reload
  const setQuery = (value: string) =>
    setParams(
      (current) => {
        const next = new URLSearchParams(current);
        if (value) next.set("q", value);
        else next.delete("q");
        return next;
      },
      { replace: true },
    );
  // kept for the account (lib/preferences.ts); a choice made in this browser before is the starting value
  const [view, setView] = usePreference<"grid" | "list">(
    "projects.view",
    readRemembered("projects.view", ["grid", "list"], "grid"),
    oneOf(["grid", "list"] as const),
  );
  const [sort, setSort] = usePreference<ProjectSort>(
    "projects.sort",
    readRemembered("projects.sort", PROJECT_SORTS, "recent"),
    oneOf(PROJECT_SORTS),
  );
  const [filters, setFilters] = usePreference<ProjectFilters>("projects.filters", NO_FILTERS, isProjectFilters);
  const status = (PRODUCTION_STATES as readonly string[]).includes(filters.status ?? "")
    ? (filters.status as ProductionState)
    : "all";
  const version = filters.version || "all";
  const tag = filters.tag || "all";
  const bucket = (PROJECT_BUCKETS as readonly string[]).includes(filters.bucket ?? "")
    ? (filters.bucket as ProjectBucket)
    : "all";
  const setFilter = (key: keyof ProjectFilters, value: string) => {
    const next = { ...filters, [key]: value };
    for (const name of Object.keys(next) as (keyof ProjectFilters)[]) if (next[name] === "all") delete next[name];
    setFilters(next);
  };
  const setStatus = (value: ProductionState | "all") => setFilter("status", value);
  const setVersion = (value: string) => setFilter("version", value);
  const setTag = (value: string) => setFilter("tag", value);
  const setBucket = (value: ProjectBucket) => setFilter("bucket", value);
  const listSettings = useListSettings();
  const me = useMe();
  const mayTag = listSettings.tags && (me.role === "super_admin" || me.role === "admin");
  const [tagging, setTagging] = useState<Project | null>(null);
  const c = useT(cardWords);
  const rows = useProjectRows(data?.projects, instances);
  const versions = [...new Set(rows.map((r) => projectVersion(r.project)).filter(Boolean))].sort((x, y) =>
    y.localeCompare(x, undefined, { numeric: true }),
  );
  const tags = listSettings.tags
    ? [...new Set(rows.flatMap((r) => r.project.tags ?? []))].sort((x, y) => x.localeCompare(y))
    : [];
  // the count tabs show how many projects each holds under the other filters (search, status, version, tag)
  const filtered = searchRows(rows, query).filter(
    (r) =>
      (status === "all" || r.state === status) &&
      (version === "all" || projectVersion(r.project) === version) &&
      (tag === "all" || (r.project.tags ?? []).includes(tag)),
  );
  const counts = bucketCounts(filtered);
  const shown = sortRows(
    filtered.filter((r) => inBucket(r, bucket)),
    sort,
    listSettings.pins,
  );
  const searchBox = useRef<HTMLInputElement>(null);
  // cleared at once (Escape, the field's ×), the words dissolve where they stood
  useClearDissolve(query, searchBox);
  useEffect(() => {
    // "/" anywhere on the page (not while typing elsewhere) goes to the search box
    const onKey = (event: KeyboardEvent) => {
      const target = event.target as HTMLElement | null;
      const typing = target?.closest("input, textarea, select, [contenteditable='true']");
      if (event.key === "/" && !typing && !event.metaKey && !event.ctrlKey && !event.altKey) {
        event.preventDefault();
        searchBox.current?.focus();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);
  // the instances in the trash (stopped at the end of their lifetime) and those deleted lately are on their own page
  const { data: deleted } = useDeletedInstances();
  const { data: everyInstance } = useInstances();
  const trashed = (deleted?.length ?? 0) + (everyInstance?.filter(isTrashed).length ?? 0);
  const clearAll = () => {
    setQuery("");
    setFilters(bucket === "all" ? NO_FILTERS : { bucket });
  };
  // a project is made on its own from a repository: of Odoo, or of an app of another framework that takes one
  const offered = useNewProjects();
  const newProject = offered && can("projects.manage") && (
    <Button asChild variant="primary" data-tour="projects-new">
      <Link to="/projects/new" viewTransition>
        <FolderPlus /> {t.list.newProject}
      </Link>
    </Button>
  );
  return (
    <Page>
      <PageHead title={t.list.title} actions={newProject} tour={PROJECTS_TOUR}>
        {t.list.text}
      </PageHead>
      {can("projects.manage") && (data?.sandboxOffer.length ?? 0) > 0 && (
        <SandboxOffer count={data?.sandboxOffer.length ?? 0} />
      )}
      {(data?.projects.length ?? 0) > 0 && (
        <div className="toolbar pl-toolbar" role="search">
          <div className="input-group pl-search">
            <Search />
            <Input
              ref={searchBox}
              type="search"
              placeholder={b.search}
              aria-label={b.searchLabel}
              aria-keyshortcuts="/"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Escape") {
                  if (query) setQuery("");
                  else e.currentTarget.blur();
                }
              }}
            />
            {!query && (
              <kbd className="pl-kbd" aria-hidden>
                /
              </kbd>
            )}
          </div>
          <Segmented<ProjectBucket>
            value={bucket}
            onChange={setBucket}
            options={PROJECT_BUCKETS.map((value) => ({
              value,
              label: (
                <>
                  {b.buckets[value]} <span className="pl-bucket-count">{counts[value]}</span>
                </>
              ),
            }))}
          />
          <SelectBox
            className="pl-filter"
            aria-label={b.status}
            value={status}
            onValueChange={(value) => setStatus(value as ProductionState | "all")}
          >
            <option value="all">{b.allStatuses}</option>
            {PRODUCTION_STATES.map((s) => (
              <option key={s} value={s}>
                {b.states[s]}
              </option>
            ))}
          </SelectBox>
          {versions.length > 1 && (
            <SelectBox
              className="pl-filter"
              dir="ltr"
              aria-label={b.version}
              value={version}
              onValueChange={setVersion}
            >
              <option value="all">{b.allVersions}</option>
              {versions.map((v) => (
                <option key={v} value={v}>
                  {v}
                </option>
              ))}
            </SelectBox>
          )}
          {tags.length > 0 && (
            <SelectBox className="pl-filter" aria-label={c.tags.filter} value={tag} onValueChange={setTag}>
              <option value="all">{c.tags.all}</option>
              {tags.map((name) => (
                <option key={name} value={name}>
                  {name}
                </option>
              ))}
            </SelectBox>
          )}
          <SelectBox
            className="pl-filter"
            aria-label={b.sort}
            value={sort}
            onValueChange={(value) => setSort(value as ProjectSort)}
          >
            <option value="recent">{b.sortRecent}</option>
            <option value="name">{b.sortName}</option>
            <option value="attention">{b.sortAttention}</option>
          </SelectBox>
          <span className="spacer" />
          {view === "list" && (
            <ColumnsMenu list="projects" area={AREAS.projectColumns} ids={PROJECT_COLUMNS} labels={b.columns} />
          )}
          <Segmented<"grid" | "list">
            value={view}
            onChange={setView}
            options={[
              {
                value: "grid",
                label: (
                  <>
                    <LayoutGrid aria-hidden /> <span className="pl-view-word">{b.grid}</span>
                  </>
                ),
              },
              {
                value: "list",
                label: (
                  <>
                    <Rows3 aria-hidden /> <span className="pl-view-word">{b.list}</span>
                  </>
                ),
              },
            ]}
          />
        </div>
      )}
      {(data?.projects.length ?? 0) > 0 && (
        <p className="small muted pl-count row-wrap" aria-live="polite">
          <span>
            {b.count(shown.length, rows.length)}
            {listSettings.pins && rows.some((r) => r.pinned) ? ` · ${c.pinnedFirst}` : ""}
          </span>
          {trashed > 0 && (
            <>
              <span className="spacer" />
              <Link to="/recently-deleted" viewTransition className="pl-trash-link">
                <Trash2 aria-hidden /> {c.trash.link(trashed)}
              </Link>
            </>
          )}
        </p>
      )}
      {isError && !data ? (
        <div className="card">
          <LoadFailed error={error} onRetry={refetch} />
        </div>
      ) : isPending ? (
        <div className="pl-grid">
          {[0, 1, 2, 3, 4, 5].map((i) => (
            <ProjectCardSkeleton key={i} />
          ))}
        </div>
      ) : shown.length ? (
        view === "list" ? (
          <ProjectTable
            rows={shown}
            query={query}
            sort={sort}
            onSort={setSort}
            onTags={mayTag ? setTagging : undefined}
          />
        ) : (
          <div className="pl-grid stagger">
            {shown.map((row, index) => (
              <ProjectCard
                key={row.project.id}
                row={row}
                query={query}
                tour={index === 0 ? "projects-grid" : undefined}
                onTags={mayTag ? setTagging : undefined}
              />
            ))}
          </div>
        )
      ) : (
        <div className="card pl-empty">
          {data?.projects.length ? (
            <Empty
              icon={<Search />}
              title={query.trim() ? c.empty.noMatchTitle(query.trim()) : c.empty.noMatchFilters}
              action={<Button onClick={clearAll}>{c.empty.clear}</Button>}
            >
              {c.empty.noMatchText}
            </Empty>
          ) : (
            <Empty
              icon={<FolderGit2 />}
              title={c.empty.noneTitle}
              action={
                <div className="row-wrap pl-empty-actions">
                  {offered && can("projects.manage") && (
                    <Button asChild variant="primary">
                      <Link to="/projects/new" viewTransition>
                        <FolderPlus /> {c.empty.create}
                      </Link>
                    </Button>
                  )}
                  {!offered && can("instances.create") && (
                    <Button asChild variant="primary">
                      <Link to="/new" viewTransition>
                        <Plus /> {c.empty.createInstance}
                      </Link>
                    </Button>
                  )}
                  <Button asChild variant="ghost">
                    <Link to="/help" viewTransition>
                      {c.empty.learn}
                    </Link>
                  </Button>
                </div>
              }
            >
              {!can("projects.manage") ? c.empty.noneReader : offered ? c.empty.noneText : c.empty.withInstance}
            </Empty>
          )}
        </div>
      )}
      {tagging && <TagsEditor project={tagging} max={listSettings.tags_max} onClose={() => setTagging(null)} />}
    </Page>
  );
}

/** The one-time choice after the upgrade: gather the loose instances (each now in a project of its own) in one
 *  Sandbox project, or keep them apart. Asked once; the server stops offering it after the answer. */
function SandboxOffer({ count }: { count: number }) {
  const t = useT(words).list;
  const choose = useCall(
    (keep: boolean) => api.post("/projects/sandbox", keep ? { keep: true } : {}),
    [keys.projects, keys.instances],
  );
  return (
    <Callout tone="info">
      <p>
        <strong>{t.sandboxTitle}</strong>
      </p>
      <p className="small">{t.sandboxText(count)}</p>
      <div className="row-wrap">
        <Button size="sm" onClick={() => choose.mutate(false)} disabled={choose.isPending}>
          {t.sandboxGather}
        </Button>
        <Button size="sm" variant="ghost" onClick={() => choose.mutate(true)} disabled={choose.isPending}>
          {t.sandboxKeep}
        </Button>
      </div>
    </Callout>
  );
}

// ---------------------------------------------------------------- a project

type Own = Partial<Record<keyof ProjectOptions, ProjectOptions[keyof ProjectOptions] | null>>;

function OptionRow({
  label,
  hint,
  children,
  onReset,
  own,
}: {
  label: string;
  hint?: string;
  children: ReactNode;
  onReset: () => void;
  own: boolean;
}) {
  const s = useT(words).settings;
  return (
    <SettingRow name={label} description={[own ? s.ownValue : s.follows, hint]}>
      <div className="row option-control">
        {children}
        {own && (
          <Button
            size="sm"
            variant="ghost"
            icon={<RotateCcw />}
            onClick={onReset}
            aria-label={s.useDefault}
            title={s.useDefault}
          />
        )}
      </div>
    </SettingRow>
  );
}

function SettingsTab({ project, meta }: { project: ProjectDetail; meta: ProjectMeta }) {
  const s = useT(words).settings;
  const can = useCan();
  const toast = useToast();
  const { data: versions } = useVersions();
  const [name, setName] = useState(project.name);
  const nameState = useProjectNameCheck(name, project.id, project.name);
  const updatesWords = useT(odooUpdateWords);
  const appSettings = useT(appWords).settings;
  const nameHint = useT(words).names;
  const editable = can("projects.manage");
  const save = useCall(
    (body: Record<string, unknown>) => api.patch<Project>(`/projects/${pathPart(project.id)}`, body),
    [keys.project(project.id), keys.projects],
  );
  const send = (body: Record<string, unknown>) =>
    save.mutate(body, {
      onSuccess: () => toast("success", s.saved),
      onError: (e) => toast("error", s.notSaved, errorText(e)),
    });
  const setOption = (key: keyof ProjectOptions, value: Own[keyof ProjectOptions]) =>
    send({ options: { [key]: value } });
  const own = project.own_options;
  const value = <K extends keyof ProjectOptions>(key: K) => project.options[key];
  const flag = (key: "auto_development" | "upgrade_test_on_push" | "email_pusher") => (
    <OptionRow label={s[key]} hint={s[`hint_${key}`]} own={key in own} onReset={() => setOption(key, null)}>
      <Switch checked={Boolean(value(key))} disabled={!editable} onChange={(v) => setOption(key, v)} label="" />
    </OptionRow>
  );
  const choice = (
    key: "staging_on_push" | "branch_deleted" | "branch_create_start_instance",
    options: string[],
    hint?: string,
  ) => (
    <OptionRow label={s[key]} hint={hint ?? s[`hint_${key}`]} own={key in own} onReset={() => setOption(key, null)}>
      <SelectBox
        value={String(value(key))}
        disabled={!editable}
        onValueChange={(value) => setOption(key, value as ProjectOptions[typeof key])}
      >
        {options.map((o) => (
          <option key={o} value={o}>
            {s[o as "rebuild"]}
          </option>
        ))}
      </SelectBox>
    </OptionRow>
  );
  const days = (
    key: "max_auto_development" | "development_lifetime_days" | "staging_lifetime_days" | "restore_test_every_days",
  ) => (
    <OptionRow label={s[key]} hint={s[`hint_${key}`]} own={key in own} onReset={() => setOption(key, null)}>
      <Input
        className="number"
        type="number"
        min={0}
        max={key === "max_auto_development" ? 100 : key === "restore_test_every_days" ? 365 : 3650}
        disabled={!editable}
        defaultValue={value(key)}
        key={`${key}-${value(key)}`}
        onBlur={(e) => {
          const n = Number(e.target.value);
          if (Number.isInteger(n) && n >= 0 && n !== value(key)) setOption(key, n);
        }}
      />
    </OptionRow>
  );
  return (
    <div className="stack tab-panel">
      <Parts
        area={AREAS.projectSettings}
        parts={{
          "project-settings:general": (
            <section className="card">
              <div className="card-head">
                <h2>{s.general}</h2>
              </div>
              <div className="card-body stack">
                <p className="small muted">
                  {!project.odoo ? s.generalTextOther : project.repository ? s.generalText : s.generalTextAlone}
                </p>
                <div className="form-grid">
                  <ProjectNameField
                    label={s.name}
                    value={name}
                    state={nameState}
                    hint={project.repository ? undefined : nameHint.hintAlone}
                    disabled={!editable}
                    onChange={setName}
                    onBlur={() => {
                      // never a name known to be taken; the server checks again, under its lock (409: taken meanwhile)
                      if (nameState === "free" || nameState === "checking") send({ name: cleanName(name) });
                    }}
                  />
                  {project.odoo && (
                    <>
                      <Field label={s.version}>
                        <SelectBox
                          dir="ltr"
                          value={project.odoo.version}
                          disabled={!editable}
                          onValueChange={(value) => send({ odoo_version: value })}
                        >
                          {(versions ?? [{ version: project.odoo.version, enterprise: true }]).map((v) => (
                            <option key={v.version}>{v.version}</option>
                          ))}
                        </SelectBox>
                      </Field>
                      <Field label={s.edition}>
                        <SelectBox
                          value={project.odoo.edition}
                          disabled={!editable}
                          onValueChange={(value) => send({ edition: value })}
                        >
                          <option value="community">Community</option>
                          <option value="enterprise">Enterprise</option>
                        </SelectBox>
                      </Field>
                    </>
                  )}
                </div>
              </div>
            </section>
          ),
          "project-settings:code": project.code && <ProjectCode project={project} editable={editable} />,
          "project-settings:address": <ProjectAddress project={project} />,
          "project-settings:pictures": <ProjectPictures project={project} />,
          "project-settings:automation": project.repository && (
            <section className="card">
              <div className="card-head">
                <h2>{s.automation}</h2>
              </div>
              <div className="card-body stack">
                {project.odoo && <p className="small muted">{s.automationText}</p>}
                <div className="settings-list card-flush">
                  {/* what a push starts by itself: only for Odoo until the others are updated by one (app_updates.py) */}
                  {project.odoo && flag("auto_development")}
                  {project.odoo && days("max_auto_development")}
                  {project.odoo && (
                    <OptionRow
                      label={s.new_branch_version}
                      hint={s.hint_new_branch_version}
                      own={"new_branch_version" in own}
                      onReset={() => setOption("new_branch_version", null)}
                    >
                      <SelectBox
                        value={String(value("new_branch_version"))}
                        disabled={!editable}
                        onValueChange={(v) =>
                          setOption("new_branch_version", v as ProjectOptions["new_branch_version"])
                        }
                      >
                        <option value="modules">{s.version_from_modules}</option>
                        <option value="project">{s.version_from_project}</option>
                      </SelectBox>
                    </OptionRow>
                  )}
                  {project.odoo && choice("staging_on_push", ["rebuild", "keep_data"])}
                  {choice("branch_deleted", ["keep", "archive", "delete"])}
                  {choice(
                    "branch_create_start_instance",
                    ["true", "development_only", "false"],
                    project.code && appSettings.newBranch,
                  )}
                  {project.odoo && flag("upgrade_test_on_push")}
                  {project.odoo && flag("email_pusher")}
                </div>
              </div>
            </section>
          ),
          "project-settings:odoo-updates": project.odoo && project.odoo_updates && (
            <OdooUpdatesSetting
              summary={project.odoo_updates}
              editable={editable}
              readOnly={updatesWords.project.readOnly}
              busy={save.isPending}
              onChoose={(choice) => setOption("odoo_auto_update", choice)}
            />
          ),
          "project-settings:build-defaults": project.odoo && project.repository && (
            <ProjectBuildDefaults project={project} meta={meta} editable={editable} />
          ),
          "project-settings:submodules": project.odoo && !project.workspace && project.kind !== "plain" && (
            <SubmoduleProjects project={project} editable={editable} />
          ),
          "project-settings:masking": project.odoo && <ProjectMasking project={project.id} editable={editable} />,
          "project-settings:resources": project.odoo && <ProjectResources project={project} meta={meta} />,
          "project-settings:open-odoo": project.odoo && <ProjectOpenOdoo project={project} />,
          "project-settings:backup-schedule": <ProjectBackupSchedule project={project} />,
          "project-settings:deploy-windows": project.kind !== "plain" && !project.workspace && (
            <ProjectDeployWindows project={project} />
          ),
          "project-settings:code-checks": project.odoo && !project.workspace && project.kind !== "plain" && (
            <ProjectCodeChecks project={project} />
          ),
          "project-settings:servers": (
            <ServerPin
              kind="project"
              id={project.id}
              pinned={project.pinned_servers ?? []}
              editable={can("projects.manage")}
            />
          ),
          "project-settings:starter-data": project.odoo && <ProjectStarterData project={project} />,
          "project-settings:staging-refresh": project.odoo && project.repository && (
            <StagingRefresh project={project} />
          ),
          "project-settings:move": <ProjectMove project={project} />,
          "project-settings:odoosh-move": project.odoo && project.repository && <OdooshMove project={project} />,
          "project-settings:odoosh-ssh": project.odoo && project.repository && <OdooshSsh project={project} />,
          "project-settings:pr-previews": project.odoo && project.repository && (
            <PullRequestPreviews project={project} />
          ),
          "project-settings:lifetimes": (
            <section className="card">
              <div className="card-head">
                <h2>{s.lifetimes}</h2>
              </div>
              <div className="card-body stack">
                <p className="small muted">{s.lifetimesText}</p>
                <div className="settings-list card-flush">
                  {days("development_lifetime_days")}
                  {days("staging_lifetime_days")}
                  {project.odoo && days("restore_test_every_days")}
                </div>
              </div>
            </section>
          ),
          "project-settings:github-check": (project.odoo || project.code) && project.repository && (
            <GitHubCheckCard project={project} />
          ),
          "project-settings:repo-guard": project.odoo && project.repository && <RepoGuard project={project} />,
          "project-settings:handoff": <ProjectHandoff project={project} />,
        }}
      />
      <section className="card">
        <div className="card-head">
          <h2 className="spacer">{s.access}</h2>
          {can("projects.access") && (
            <Button asChild size="sm">
              <Link to={`/projects/${pathPart(project.id)}/access`} viewTransition>
                <ShieldCheck /> {s.manageAccess}
              </Link>
            </Button>
          )}
        </div>
        <div className="card-body">
          <p className="small muted">{project.access.mode === "restricted" ? s.accessRestricted : s.accessText}</p>
        </div>
      </section>
      {editable && <ProjectDangerZone project={project} />}
    </div>
  );
}

const PROJECT_TABS = ["", "builds", "status", "notifications", "settings", "backups", "access", "clients"] as const;

/** The project page opens on the tab the person used last (kept for the account): coming to /projects/<id> from
 *  elsewhere goes to that tab, once; a link to a tab or a branch opens what it names. Every tab chosen is kept. */
function useLastTab(
  id: string,
  pageTab: string,
  branch: string | undefined,
  tab: string,
  data: ReturnType<typeof useProject>["data"],
) {
  const [saved, setSaved] = usePreference<string>("project.tab", "", oneOf(PROJECT_TABS));
  const ready = usePreferencesReady();
  const navigate = useNavigate();
  const can = useCan();
  const restored = useRef<string | null>(null);
  const current = branch !== undefined ? "" : tab;
  useEffect(() => {
    if (!ready || !data) return;
    if (restored.current !== id) {
      restored.current = id;
      const meta = data.meta.permissions;
      const may = (permission: Permission) => (meta ? meta.includes(permission) : can(permission));
      const open: Record<string, boolean> = {
        builds: Boolean(data.project.repository),
        status: true,
        settings: true,
        notifications: may("projects.manage"),
        backups: may("backups.manage"),
        access: may("projects.access"),
        clients: Boolean(data.project.client_access) || can("clients.manage"),
      };
      if (branch === undefined && pageTab === "" && saved && open[saved]) {
        void navigate(`/projects/${pathPart(id)}/${pathPart(saved)}`, { replace: true });
        return;
      }
    }
    if (current !== saved) setSaved(current);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [ready, data, id, current]);
}

export function ProjectPage() {
  const { id = "", tab: pageTab = "", branch, view = "" } = useParams();
  // a branch (/projects/<id>/branches/<branch>/<view>) is shown in the Branches tab, the workspace
  const asked =
    branch === undefined &&
    ["builds", "status", "notifications", "settings", "backups", "access", "clients"].includes(pageTab)
      ? pageTab
      : "";
  const can = useCan();
  const { data, isPending, error, refetch } = useProject(id);
  const t = useT(words).page;
  const b = useT(buildWords).builds;
  const status = useT(statusWords).tabs;
  const more = useT(common).common.more;
  const c = useT(clientWords).staff;
  const [refreshing, setRefreshing] = useState(false);
  const instances = useInstanceMap();
  useSubCrumb(data?.project.name ?? null);
  usePageTitleParts(branch ? [branch] : null); // a branch's page: "main · Acme · Projects · Sudoo.sh"
  // a project without a repository has no builds: an address of theirs shows its first tab
  const tab = asked === "builds" && data && !data.project.repository ? "" : asked;
  useLastTab(id, pageTab, branch, tab, data);
  if (isPending)
    return (
      <Page>
        <Skeleton height={44} width="40%" />
        <Skeleton height={240} />
      </Page>
    );
  // busy (503), a server error or no network is not "this project does not exist": say so, with a retry
  if (!data && error && !(error instanceof ApiError && error.status === 404))
    return (
      <Page>
        <div className="card">
          <LoadFailed error={error} onRetry={refetch} />
        </div>
      </Page>
    );
  if (!data || (error instanceof ApiError && error.status === 404))
    return (
      <Page>
        <div className="card">
          <Empty
            icon={<FolderGit2 />}
            title={t.notFound}
            action={
              <Button asChild>
                <Link to="/projects" viewTransition>
                  {t.allProjects}
                </Link>
              </Button>
            }
          >
            {t.notFoundText}
          </Empty>
        </div>
      </Page>
    );
  const { project, meta } = data;
  const members = project.instances.names.flatMap((name) => instances.get(name) ?? []);
  const version = projectVersion(project) || otherVersion(project, productionOf(members).instance ?? members[0]);
  const mayManageAccess = meta.permissions ? meta.permissions.includes("projects.access") : can("projects.access");
  const mayManageBackups = meta.permissions ? meta.permissions.includes("backups.manage") : can("backups.manage");
  const mayManage = meta.permissions ? meta.permissions.includes("projects.manage") : can("projects.manage");
  const refresh = async () => {
    setRefreshing(true);
    try {
      await api.page(`/projects/${pathPart(project.id)}?refresh=1`);
      await refetch();
    } finally {
      setRefreshing(false);
    }
  };
  // the project's header and its tabs; on the Branches tab the workspace adds the chosen branch to it (its name, tags
  // and menu under the project's details, its commands under Open on GitHub)
  const head = (branchArea?: ProjectHeadBranch) => (
    <>
      <PageHead
        title={
          // the project's logo beside its name; the banner is for the project cards only
          <span className="project-title">
            <ProjectIcon project={project} size="lg" />
            <bdi>{project.name}</bdi>
          </span>
        }
        below={branchArea?.identity}
        side={branchArea?.tools}
        actions={
          project.repository ? (
            <Button asChild>
              <a href={project.repository.url} target="_blank" rel="noreferrer">
                <FolderGit2 /> {t.openOnGitHub} <ArrowUpRight className="flip-rtl" />
              </a>
            </Button>
          ) : undefined
        }
      >
        <span className="row-wrap">
          {project.repository && (
            <bdi dir="ltr" className="mono small">
              {project.repository.full_name}
            </bdi>
          )}
          {version && <Tag mono>{version}</Tag>}
          <Tag>{projectKind(project)}</Tag>
          <ProjectAuditLink project={project.id} />
          {project.repository && <PlainInstances names={project.plain_instances} odoo={!!project.odoo} />}
        </span>
      </PageHead>
      <OverflowLinks
        label={project.name}
        more={more}
        links={(
          [
            // without a repository there are no branches and no builds: the instances themselves come first
            ["", t.branchesTab, <GitBranch />, !!project.repository],
            ["", t.instancesTab, <Boxes />, !project.repository],
            ["builds", b.tab, <Layers />, !!project.repository],
            ["status", status.status, <Activity />, true],
            ["notifications", status.notifications, <Bell />, mayManage],
            ["settings", t.settingsTab, <Hammer />, true],
            ["backups", t.backupsTab, <Archive />, mayManageBackups],
            ["access", t.accessTab, <ShieldCheck />, mayManageAccess],
            ["clients", c.clientsTitle, <UserRoundCheck />, project.client_access || can("clients.manage")],
          ] as const
        ).flatMap(([key, label, icon, show]) =>
          show
            ? [
                {
                  to: `/projects/${pathPart(project.id)}${key ? `/${pathPart(key)}` : ""}`,
                  label,
                  icon,
                  current: tab === key,
                },
              ]
            : [],
        )}
      />
      {tab !== "clients" && (
        <ClosedNotice projectId={project.id} projectName={project.name} branch={null} access={project.client_access} />
      )}
    </>
  );
  return (
    <Page wide>
      <CreateMenu />
      {(tab !== "" || !project.repository) && head()}
      {tab === "access" ? (
        <AccessTab key={project.id} project={project} permitted={mayManageAccess} />
      ) : tab === "clients" ? (
        <ClientsTab key={project.id} project={project} />
      ) : tab === "backups" && mayManageBackups ? (
        <ProjectBackups key={project.id} project={project} />
      ) : tab === "status" ? (
        <ProjectStatus key={project.id} project={project} />
      ) : tab === "notifications" && mayManage ? (
        <ProjectNotifications key={project.id} project={project} />
      ) : tab === "builds" ? (
        <ProjectBuilds key={project.id} project={project} />
      ) : tab === "settings" ? (
        <SettingsTab key={project.id} project={project} meta={meta} />
      ) : !project.repository ? (
        <ProjectInstances project={project} mayCreate={can("instances.create")} mayConnect={mayManage} />
      ) : (
        <ProjectWorkspace
          project={project}
          meta={meta}
          selected={branch}
          view={view}
          onRefresh={refresh}
          refreshing={refreshing}
          backups={mayManageBackups}
          head={head}
        />
      )}
    </Page>
  );
}

// ---------------------------------------------------------------- the wizard

export function NewProjectPage() {
  const t = useT(words).wizard;
  const app = useT(appWords).wizard;
  const { offered: odoo } = useOdoo();
  const others = useAppFrameworks();
  const [runs, setRuns] = useState("");
  const other = others.find((one) => one.id === runs) ?? (odoo ? undefined : others[0]);
  const choice = others.length > 0 && (odoo || others.length > 1) && (
    <RunsChoice odoo={odoo} others={others} runs={other?.id ?? "odoo"} onChange={setRuns} />
  );
  if (other)
    return (
      <Page>
        <PageHead title={t.title}>{app.text}</PageHead>
        <div className="stack narrow-page">
          {choice}
          <NewAppProject key={other.id} framework={other} />
        </div>
      </Page>
    );
  if (odoo) return <NewProjectForm choice={choice} />;
  return (
    <Page>
      <PageHead title={t.title} />
      <Callout>{t.notOffered}</Callout>
    </Page>
  );
}

/** `choice`: what the project runs, where this panel offers more than Odoo. */
function NewProjectForm({ choice }: { choice: ReactNode }) {
  const t = useT(words).wizard;
  const githubWord = useT(common).nav.github;
  useSubCrumb(t.title);
  const can = useCan();
  const toast = useToast();
  const navigate = useNavigate();
  const { data: versions } = useVersions();
  const [mode, setMode] = useState<"link" | "create">("link");
  const [repository, setRepository] = useState("");
  const [owner, setOwner] = useState("");
  const [repoName, setRepoName] = useState("");
  const [isPrivate, setPrivate] = useState(true);
  const [description, setDescription] = useState("");
  const [name, setName] = useState("");
  // the project's name shows the repository's own name (what the server calls it when none is given) until typed in
  const [nameEdited, setNameEdited] = useState(false);
  const [version, setVersion] = useState("");
  const [edition, setEdition] = useState<"community" | "enterprise">("community");
  const owners = useRepositoryOwners(mode === "create" && can("github.manage"));
  const [checking, setChecking] = useState(false);
  const chosenVersion = version || versions?.at(-1)?.version || "";
  const enterpriseAvailable = versions?.find((v) => v.version === chosenVersion)?.enterprise ?? false;
  const chosenOwner =
    owners.data?.owners.find((o) => o.account === owner) ??
    owners.data?.owners.find((o) => o.possible) ??
    owners.data?.owners[0];
  const suggestedName = friendlyName(mode === "link" ? repository : `${chosenOwner?.account ?? "owner"}/${repoName}`);
  const shownName = nameEdited ? name : suggestedName;
  const create = useCall(
    () =>
      api.post<Project>("/projects", {
        ...(mode === "link"
          ? { repository: repository.trim() }
          : {
              create: {
                owner: chosenOwner?.account ?? "",
                name: repoName.trim(),
                private: isPrivate,
                description: description.trim(),
              },
            }),
        ...(cleanName(shownName) ? { name: cleanName(shownName) } : {}),
        odoo_version: chosenVersion,
        edition: enterpriseAvailable ? edition : "community",
      }),
    [keys.projects],
  );
  // held from "Create project" until the page moves on (or creating fails): the refreshed list has the new name
  const nameState = useProjectNameCheck(shownName, undefined, undefined, create.isPending || create.isSuccess);
  const ready =
    !!chosenVersion &&
    nameState !== "taken" &&
    nameState !== "hidden" &&
    nameState !== "checking" &&
    !(nameEdited && nameState === "empty") &&
    (mode === "link"
      ? repository.trim().length > 2
      : !!chosenOwner?.possible && /^[A-Za-z0-9._-]{1,100}$/.test(repoName.trim()));
  const checkAgain = async () => {
    setChecking(true);
    try {
      await api.page("/projects/repository-owners?refresh=1");
      await owners.refetch();
    } finally {
      setChecking(false);
    }
  };
  const shownRepo =
    mode === "link"
      ? repository.trim().replace(/^https:\/\/github\.com\//, "")
      : `${chosenOwner?.account ?? "…"}/${repoName.trim() || "…"}`;
  return (
    <Page>
      <PageHead title={t.title}>{t.text}</PageHead>
      <div className="stack narrow-page">
        {choice}
        <section className="card">
          <div className="card-head">
            <FolderGit2 />
            <h2>{t.steps[0]}</h2>
          </div>
          <div className="card-body form-grid">
            <div className="full grid-2" role="radiogroup" aria-label={t.steps[0]}>
              <button
                type="button"
                className="choice"
                role="radio"
                aria-checked={mode === "link"}
                aria-pressed={mode === "link"}
                onClick={() => setMode("link")}
              >
                <FolderGit2 />
                <span>
                  <span className="t">{t.link}</span>
                  <br />
                  <span className="d">{t.linkText}</span>
                </span>
              </button>
              <button
                type="button"
                className="choice"
                role="radio"
                aria-checked={mode === "create"}
                aria-pressed={mode === "create"}
                disabled={!can("github.manage")}
                onClick={() => setMode("create")}
              >
                <FolderPlus />
                <span>
                  <span className="t">{t.create}</span>
                  <br />
                  <span className="d">{t.createText}</span>
                </span>
              </button>
            </div>
            {mode === "link" ? (
              <Field className="full" label={t.repository} hint={t.repositoryHint}>
                <div className="stack-sm">
                  <RepositoryInput value={repository} onChange={setRepository} onPick={(r) => setRepository(r.url)} />
                  <RepositoryStatus address={repository} />
                </div>
              </Field>
            ) : owners.isPending ? (
              <Skeleton height={64} />
            ) : !owners.data?.owners.length ? (
              <Callout tone="warning">
                {t.noApp}{" "}
                <Link to="/github" viewTransition>
                  {githubWord}
                </Link>
              </Callout>
            ) : (
              <>
                <Field label={t.organisation}>
                  <SelectBox dir="ltr" value={chosenOwner?.account ?? ""} onValueChange={(value) => setOwner(value)}>
                    {owners.data.owners.map((o) => (
                      <option key={o.account} value={o.account}>
                        {o.account}
                      </option>
                    ))}
                  </SelectBox>
                </Field>
                <Field label={t.repositoryName} hint={t.repositoryNameHint}>
                  <Input
                    dir="ltr"
                    placeholder="client-erp"
                    value={repoName}
                    maxLength={100}
                    onChange={(e) => setRepoName(e.target.value)}
                  />
                </Field>
                {chosenOwner && !chosenOwner.possible && (
                  <div className="full">
                    <Callout tone="warning">
                      <span className="stack-sm">
                        <span>{chosenOwner.message}</span>
                        <span className="row-wrap">
                          {chosenOwner.url &&
                            (chosenOwner.url.startsWith("/") ? (
                              <Button asChild size="sm">
                                <Link to={chosenOwner.url} viewTransition>
                                  {chosenOwner.label}
                                </Link>
                              </Button>
                            ) : (
                              <Button asChild size="sm">
                                <a href={chosenOwner.url} target="_blank" rel="noreferrer">
                                  {chosenOwner.label} <ArrowUpRight className="flip-rtl" />
                                </a>
                              </Button>
                            ))}
                          {chosenOwner.accept_url && (
                            <Button asChild size="sm">
                              <a href={chosenOwner.accept_url} target="_blank" rel="noreferrer">
                                {t.acceptHere} <ArrowUpRight className="flip-rtl" />
                              </a>
                            </Button>
                          )}
                          <Button
                            size="sm"
                            variant="ghost"
                            icon={<RefreshCw />}
                            loading={checking}
                            onClick={checkAgain}
                          >
                            {t.checkAgain}
                          </Button>
                        </span>
                      </span>
                    </Callout>
                  </div>
                )}
                <Field className="full" label={t.description} hint={t.descriptionHint}>
                  <Input value={description} maxLength={350} onChange={(e) => setDescription(e.target.value)} />
                </Field>
                <div className="full">
                  <Switch checked={isPrivate} onChange={setPrivate} label={t.private} hint={t.privateHint} />
                </div>
              </>
            )}
          </div>
        </section>
        <section className="card">
          <div className="card-head">
            <Boxes />
            <h2>{t.steps[1]}</h2>
          </div>
          <div className="card-body form-grid">
            <ProjectNameField
              label={t.projectName}
              hint={t.projectNameHint}
              clearable
              value={shownName}
              state={shownName || nameEdited ? nameState : "unchanged"}
              onChange={(value) => {
                setNameEdited(true);
                setName(value);
              }}
            />
            <Field label={t.version} hint={t.versionHint}>
              <SelectBox dir="ltr" value={chosenVersion} onValueChange={(value) => setVersion(value)}>
                {(versions ?? []).map((v) => (
                  <option key={v.version}>{v.version}</option>
                ))}
              </SelectBox>
            </Field>
            <Field label={t.edition} hint={t.editionHint}>
              <SelectBox
                value={enterpriseAvailable ? edition : "community"}
                onValueChange={(value) => setEdition(value as "community" | "enterprise")}
              >
                <option value="community">{t.community}</option>
                <option value="enterprise" disabled={!enterpriseAvailable}>
                  {t.enterprise}
                </option>
              </SelectBox>
            </Field>
          </div>
        </section>
        <section className="card form-end">
          <div className="card-body row-wrap">
            <p className="small muted spacer">
              {mode === "link"
                ? t.summaryLink(
                    <bdi key="r" dir="ltr" className="mono">
                      {shownRepo || "…"}
                    </bdi>,
                  )
                : t.summaryCreate(
                    <bdi key="r" dir="ltr" className="mono">
                      {shownRepo}
                    </bdi>,
                  )}
            </p>
            <Button
              variant="primary"
              icon={<FolderPlus />}
              disabled={!ready}
              loading={create.isPending}
              onClick={() =>
                create.mutate(undefined, {
                  onSuccess: (project) => {
                    toast("success", t.createdToast(project.name));
                    navigate(`/projects/${pathPart(project.id)}`, { viewTransition: true });
                  },
                  onError: (e) => toast("error", t.notCreated, errorText(e)),
                })
              }
            >
              {t.createProject}
            </Button>
          </div>
        </section>
      </div>
    </Page>
  );
}
