// The demo's terminal of an ERPNext instance (webshell/welcome_other.bash, Framework.shells): a shell, its console and
// its database, answered by a few made-up answers. No process runs anywhere.

import type { Instance, ShellTarget } from "@/api/types";
import { runs } from "./erpnext";

export const OTHER_TARGETS: ShellTarget[] = ["shell", "console", "database"];

const RESET = "\x1b[0m";
const DIM = "\x1b[2m";
const NAMED = "\x1b[38;5;181m";
const BENCH = "bench --site site.internal";

const HELP: [string, string][] = [
  [`${BENCH} list-apps`, "The installed apps and their versions"],
  [`${BENCH} console`, "A Python console on this instance's data"],
  [`${BENCH} clear-cache`, "Forget what is cached"],
  [`${BENCH} doctor`, "The background jobs that wait and who works on them"],
  [`${BENCH} mariadb`, "SQL on this instance's database, signed in already"],
  ["sudoo-help", "Show this list again"],
];
const help = () =>
  `\x1b[1mUseful commands${RESET}\r\n` +
  HELP.map(([command, does]) => `  ${NAMED}${command}${RESET}\r\n      ${does}\r\n`).join("") +
  "  Logs, restarts and backups are in the panel, in this instance's tabs.\r\n";

interface Answers {
  banner: string;
  prompt: () => string;
  /** the answer to a line; null: it ends the shell */
  run: (line: string) => string | null;
}

const console_ = (instance: Instance): Answers => ({
  banner: `Apps in this namespace:\r\n${(instance.apps ?? []).map((app) => app.name).join(", ")}\r\n\r\n`,
  prompt: () => "In [1]: ",
  run: (line) => {
    const code = line.trim();
    if (["exit", "exit()", "quit", "quit()"].includes(code)) return null;
    if (/^frappe\.db\.count\(["']Sales Order["']\)$/.test(code)) return "Out[1]: 318\r\n\r\n";
    if (code === "frappe.session.user") return "Out[1]: 'Administrator'\r\n\r\n";
    if (!code) return "";
    return `${DIM}This is the demo: try frappe.session.user, frappe.db.count("Sales Order") or exit().${RESET}\r\n`;
  },
});

const database = (): Answers => ({
  banner: "Welcome to the MariaDB monitor.  Commands end with ; or \\g.\r\nServer version: 11.8\r\n\r\n",
  prompt: () => "MariaDB [site]> ",
  run: (line) => {
    const sql = line.trim().replace(/;$/, "").toLowerCase();
    if (["exit", "quit", "\\q"].includes(sql)) return null;
    if (sql === "select 1") return "+---+\r\n| 1 |\r\n+---+\r\n| 1 |\r\n+---+\r\n1 row in set (0.000 sec)\r\n\r\n";
    if (sql === "select count(*) from `tabsales order`" || sql === "select count(*) from tabitem")
      return "+----------+\r\n| count(*) |\r\n+----------+\r\n|      318 |\r\n+----------+\r\n1 row in set (0.001 sec)\r\n\r\n";
    if (!sql) return "";
    return `${DIM}The demo has no database: try select 1; select count(*) from tabItem; or exit.${RESET}\r\n`;
  },
});

export function otherAnswers(instance: Instance, target: ShellTarget): Answers {
  if (target === "console") return console_(instance);
  if (target === "database") return database();
  const colour = { production: "\x1b[1;31m", staging: "\x1b[1;33m", development: "\x1b[1;32m" }[instance.stage];
  const apps = instance.apps ?? [];
  let inside: Answers | null = null; // the console or the database opened from the shell
  const opened = (next: Answers) => {
    inside = next;
    return next.banner;
  };
  const commands: Record<string, () => string> = {
    "sudoo-help": help,
    help,
    ls: () => "apps  config  env  logs  sites\r\n",
    pwd: () => "/home/frappe/frappe-bench\r\n",
    whoami: () => "frappe\r\n",
    hostname: () => `${instance.name}\r\n`,
    "ls apps": () => `${apps.map((app) => app.name).join("  ")}\r\n`,
    [`${BENCH} list-apps`]: () => apps.map((app) => `${app.name.padEnd(16)} ${app.ref.replace(/^v/, "")}\r\n`).join(""),
    [`${BENCH} clear-cache`]: () => "",
    [`${BENCH} doctor`]: () =>
      `-----Checking scheduler status-----\r\nScheduler ${instance.stage === "production" ? "active" : "disabled"} for site.internal\r\nWorkers online: ${instance.stage === "production" ? 2 : 1}\r\n-----site.internal Jobs-----\r\n`,
    [`${BENCH} console`]: () => opened(console_(instance)),
    [`${BENCH} mariadb`]: () => opened(database()),
  };
  const own = `${colour}${instance.name} [${instance.stage}]\x1b[0;1m:~$${RESET} `;
  return {
    banner:
      `You are connected to the ${colour}${instance.stage}${RESET} instance ${colour}${instance.name}${RESET}\r\n` +
      `running ${runs(instance)}\r\n` +
      (instance.stage === "production" ? `\x1b[1;31mThis is production: changes affect live users.${RESET}\r\n` : "") +
      `The code cannot be changed here: change it in its repository.\r\n\r\n${help()}\r\n` +
      `${DIM}This is the demo: a simulated terminal that knows the commands above.${RESET}\r\n`,
    prompt: () => inside?.prompt() ?? own,
    run: (line) => {
      if (inside) {
        const answer = inside.run(line);
        if (answer !== null) return answer;
        inside = null;
        return "";
      }
      const command = line.trim().replace(/\s+/g, " ");
      if (command === "exit" || command === "logout") return null;
      if (!command) return "";
      if (command.startsWith("echo ")) return `${command.slice(5).replace(/^["']|["']$/g, "")}\r\n`;
      return (
        commands[command]?.() ?? `bash: ${command.split(" ")[0]}: not in the demo. ${DIM}Try sudoo-help.${RESET}\r\n`
      );
    },
  };
}
