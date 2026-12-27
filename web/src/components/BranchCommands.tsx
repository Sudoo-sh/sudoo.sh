// The command toolbar of a project's branch, the Odoo.sh way, in the project's header under Open on GitHub: a
// segmented control with a tab per task (Clone, Fork, Merge, SSH, SQL, Submodule, Delete) and one command for this
// branch under it, ready to copy, with the panel's own action beside it where there is one (the web shell, Add
// submodule, Delete instance). The tab chosen is kept for the session. The tabs do not scroll: on a narrow screen the
// ones that do not fit are under More (lib/use-fitting-tabs.ts).

import { Check, Copy, Ellipsis, GitBranchPlus, GitMerge, Plus, SquareTerminal, Trash2 } from "lucide-react";
import { useEffect, useRef, useState, type KeyboardEvent, type ReactNode } from "react";
import { flushSync } from "react-dom";
import { Link } from "react-router";
import type { Instance, ProjectBranch, ProjectDetail, Stage } from "@/api/types";
import type { BranchDialog } from "@/components/BranchDialogs";
import { Button } from "@/components/app/basics";
import { Menu, MenuItem } from "@/components/app/overlay";
import { SelectBox } from "@/components/app/select";
import { Input } from "@/components/ui/input";
import { useT } from "@/i18n";
import words from "@/i18n/branch-commands";
import flowWords from "@/i18n/branch-flows";
import commonWords from "@/i18n/common";
import instanceWords from "@/i18n/instance";
import { SubmoduleDialog, useRun } from "@/pages/Instance";
import { MorphIcon } from "./app/motion";
import { projectVersion, versionOf } from "@/lib/runs";
import { shellWord } from "@/lib/shell-word";
import { useFittingTabs } from "@/lib/use-fitting-tabs";

const TABS = ["clone", "fork", "merge", "ssh", "sql", "submodule", "delete"] as const;
type Tab = (typeof TABS)[number];
const KEY = "sudoo.branch-command";
const BRANCH_NAME = /^(?!-)(?!.*\.\.)[A-Za-z0-9._/-]{1,200}$/;

function remembered(): Tab {
  try {
    const value = sessionStorage.getItem(KEY);
    return (TABS as readonly string[]).includes(value ?? "") ? (value as Tab) : "clone";
  } catch {
    return "clone";
  }
}

/** The branch merged by default: production into development and staging, staging into production. */
function mergeDefault(branches: ProjectBranch[], branch: ProjectBranch): string {
  const others = branches.filter((b) => b.name !== branch.name && b.on_github !== false);
  const wanted: Stage = branch.stage === "production" ? "staging" : "production";
  return others.find((b) => b.stage === wanted)?.name ?? others[0]?.name ?? "";
}

/** The command, read-only and whole (it scrolls sideways when long), and its copy button. */
export function CommandField({ command, example }: { command: string; example?: boolean }) {
  const t = useT(words);
  const [copied, setCopied] = useState(false);
  const timer = useRef<number>(undefined);
  useEffect(() => () => window.clearTimeout(timer.current), []);
  const copy = async () => {
    await navigator.clipboard.writeText(command);
    setCopied(true);
    window.clearTimeout(timer.current);
    timer.current = window.setTimeout(() => setCopied(false), 1400);
  };
  return (
    <div className="bc-field">
      {example && <span className="bc-example">{t.example}</span>}
      <code dir="ltr" tabIndex={0}>
        {command}
      </code>
      <Button
        size="sm"
        variant="ghost"
        icon={<MorphIcon icons={{ copy: <Copy />, done: <Check /> }} active={copied ? "done" : "copy"} />}
        onClick={copy}
        aria-label={t.copy}
        title={copied ? t.copied : t.copy}
      />
    </div>
  );
}

export function BranchCommands({
  project,
  branch,
  instance,
  can,
  shellLink,
  onDialog,
  onJob,
}: {
  project: ProjectDetail;
  branch: ProjectBranch;
  instance: Instance | undefined;
  can: (
    permission:
      "instances.shell" | "instances.database_shell" | "instances.update" | "instances.delete" | "branches.create",
  ) => boolean;
  /** the instance's Shell tab in this branch */
  shellLink: string | null;
  onDialog: (dialog: BranchDialog) => void;
  onJob: (id: string) => void;
}) {
  const t = useT(words);
  const f = useT(flowWords);
  const more = useT(commonWords).common.more;
  const j = useT(instanceWords).jobs;
  const [tab, setTab] = useState<Tab>(remembered);
  const [forkName, setForkName] = useState("");
  const others = project.branches_list
    .filter((b) => b.name !== branch.name && b.on_github !== false)
    .map((b) => b.name);
  const [mergeFrom, setMergeFrom] = useState(() => mergeDefault(project.branches_list, branch));
  const [adding, setAdding] = useState(false);
  const run = useRun(instance?.name ?? "", onJob);

  // SSH and SQL need an instance, and the rights for its stage (project roles: never production's for a developer)
  const visible = TABS.filter(
    (name) =>
      (name !== "ssh" || (instance && can("instances.shell"))) &&
      (name !== "sql" || (instance && can("instances.database_shell"))) &&
      // the commands that name Odoo's containers, and submodules, which another application's build does not take
      (!project.code || (name !== "ssh" && name !== "sql" && name !== "submodule")),
  );
  const shown = visible.includes(tab) ? tab : "clone";
  const { control, row, withMore, hidden } = useFittingTabs<HTMLDivElement, HTMLDivElement>(
    [...visible],
    visible.indexOf(shown),
    4, // the padding of .bc-tabs
  );

  const choose = (next: Tab) => {
    setTab(next);
    try {
      sessionStorage.setItem(KEY, next);
    } catch {
      // private windows: the choice lasts for the page only
    }
  };
  // the arrows move between the tabs (in the reading direction), as in any tab list
  const onKey = (event: KeyboardEvent<HTMLDivElement>) => {
    const rtl = getComputedStyle(event.currentTarget).direction === "rtl";
    const step = { ArrowRight: rtl ? -1 : 1, ArrowLeft: rtl ? 1 : -1, Home: -99, End: 99 }[event.key];
    if (!step) return;
    event.preventDefault();
    const last = visible.length - 1;
    const at = visible.indexOf(shown) + step;
    const next = visible[Math.min(last, Math.max(0, at))]!;
    flushSync(() => choose(next)); // one that was under More is in the row before it is focused
    row.current?.querySelector<HTMLElement>(`[data-tab="${next}"]`)?.focus();
  };

  const repository = `${project.repository?.url ?? ""}.git`;
  const typed = forkName.trim();
  const newBranch = BRANCH_NAME.test(typed) ? typed : "new-branch";
  const names = instance?.containers;
  const shell = shellLink && can("instances.shell") && (
    <Button asChild size="sm">
      <Link to={shellLink} viewTransition>
        <SquareTerminal /> {t.webShell}
      </Link>
    </Button>
  );

  // each tab: a line saying what its command does, what it asks for, the command, and the panel's own action
  let text: string | null = null;
  let inputs: ReactNode = null;
  let command: { value: string; example?: boolean } | null = null;
  let action: ReactNode = null;
  switch (shown) {
    case "clone":
      text = project.code ? t.cloneApp : t.clone;
      command = {
        value: `git clone ${project.code ? "" : "--recurse-submodules "}--branch ${shellWord(branch.name)} ${shellWord(repository)}`,
      };
      break;
    case "fork":
      text = t.fork;
      inputs = (
        <Input
          dir="ltr"
          aria-label={t.forkName}
          placeholder="new-branch"
          value={forkName}
          maxLength={200}
          onChange={(e) => setForkName(e.target.value)}
          aria-invalid={typed && !BRANCH_NAME.test(typed) ? true : undefined}
        />
      );
      command = {
        value: `git checkout -b ${newBranch} ${shellWord(`origin/${branch.name}`)} && git push -u origin ${newBranch}`,
        example: true,
      };
      action = branch.on_github !== false && can("branches.create") && (
        <Button size="sm" icon={<GitBranchPlus />} onClick={() => onDialog({ kind: "fork", branch })}>
          {f.fork.action}
        </Button>
      );
      break;
    case "merge":
      text = project.code ? t.mergeApp : t.merge;
      inputs = others.length > 0 && (
        <SelectBox dir="ltr" size="sm" aria-label={t.mergeFrom} value={mergeFrom} onValueChange={setMergeFrom}>
          {others.map((name) => (
            <option key={name} value={name}>
              {name}
            </option>
          ))}
        </SelectBox>
      );
      command = {
        value: `git merge ${mergeFrom ? shellWord(mergeFrom) : "<branch>"} && git push -u origin ${shellWord(branch.name)}`,
        example: true,
      };
      action = mergeFrom && branch.on_github !== false && (
        <Button
          size="sm"
          icon={<GitMerge />}
          onClick={() => {
            const source = project.branches_list.find((b) => b.name === mergeFrom);
            if (source) onDialog({ kind: "merge", branch: source, target: branch.name });
          }}
        >
          {f.merge.reviewButton}
        </Button>
      );
      break;
    case "ssh":
      if (!names) break;
      text = names.host ? t.ssh : `${t.ssh} ${t.sshNoHost}`;
      command = {
        value: `ssh ${names.host ? shellWord(names.host) : "<server>"} docker exec -it ${shellWord(names.odoo)} bash`,
      };
      action = shell;
      break;
    case "sql":
      if (!names) break;
      text = t.sql;
      command = {
        value: `docker exec -it ${shellWord(names.db)} psql -U ${shellWord(names.db_user)} ${shellWord(instance!.odoo?.database ?? "")}`,
      };
      action = shell;
      break;
    case "submodule":
      text = t.submodule;
      command = {
        value: `git submodule add -b ${shellWord(instance?.odoo?.version ?? branch.odoo_version ?? projectVersion(project))} https://github.com/OCA/web.git oca/web && git commit -m "Add OCA web" && git push`,
        example: true,
      };
      action = instance && can("instances.update") && (
        <Button size="sm" icon={<Plus />} disabled={!!instance.current_job} onClick={() => setAdding(true)}>
          {t.addSubmodule}
        </Button>
      );
      break;
    case "delete":
      text = instance ? (project.code ? t.deleteTextApp : t.deleteText)(instance.name) : null;
      command = { value: `git push origin --delete ${shellWord(branch.name)}` };
      action = instance && can("instances.delete") && (
        <Button size="sm" variant="danger" icon={<Trash2 />} onClick={() => onDialog({ kind: "delete", instance })}>
          {t.deleteInstance}
        </Button>
      );
      break;
  }

  // one line of tabs, one line with the command (with what it asks for and the panel's action), and one line saying
  // what it does (cut short, whole on hover): the same height whatever the tab and the branch, so nothing moves
  return (
    <div className="bc" role="group" aria-label={t.label} ref={control}>
      <div className="bc-tabs" data-measured={withMore === null ? undefined : ""} data-more={withMore ? "" : undefined}>
        <div className="bc-tabs-row" role="tablist" aria-label={t.label} ref={row} onKeyDown={onKey}>
          {visible.map((name, index) => (
            <button
              key={name}
              type="button"
              role="tab"
              data-tab={name}
              data-tab-link
              data-out={hidden.includes(index) ? "" : undefined}
              id={`bc-tab-${name}`}
              aria-selected={shown === name}
              aria-controls="bc-panel"
              tabIndex={shown === name ? 0 : -1}
              className={name === "delete" ? "danger" : undefined}
              onClick={() => choose(name)}
            >
              {t.tabs[name]}
            </button>
          ))}
        </div>
        {withMore && (
          <Menu
            trigger={() => (
              <button type="button" className="bc-more">
                <Ellipsis aria-hidden /> {more}
              </button>
            )}
          >
            {() =>
              hidden.map((index) => {
                const name = visible[index];
                return (
                  name && (
                    <MenuItem key={name} danger={name === "delete"} onSelect={() => choose(name)}>
                      {t.tabs[name]}
                    </MenuItem>
                  )
                );
              })
            }
          </Menu>
        )}
      </div>
      <div
        className="bc-panel"
        id="bc-panel"
        role="tabpanel"
        aria-labelledby={`bc-tab-${shown}`}
        aria-describedby={text ? "bc-text" : undefined}
      >
        <div className="bc-row" key={shown}>
          {inputs && <div className="bc-inputs">{inputs}</div>}
          {command ? (
            <CommandField command={command.value} example={command.example} />
          ) : (
            <p className="bc-none truncate" title={t.noNames}>
              {t.noNames}
            </p>
          )}
          {action && <div className="bc-actions">{action}</div>}
        </div>
        <p className="bc-text truncate" id="bc-text" title={text ?? undefined}>
          {text}
        </p>
      </div>
      {adding && instance && (
        <SubmoduleDialog
          version={versionOf(instance)}
          onClose={() => setAdding(false)}
          onRun={(payload) => run.mutate({ action: "add-submodule", title: j.addSubmodule, body: payload })}
        />
      )}
    </div>
  );
}
