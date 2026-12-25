// The demo's logs of an ERPNext instance: one for each of its programs (instances/logs.py names, log_lines.py), each
// with lines of its own form. What is written is made up, the same for the same instance and time.

import type { Instance } from "@/api/types";
import type { Level } from "@/lib/logs";
import { hash } from "./util";

/** The parts of an entry's first line, as the server names them: its lines have several forms. */
export interface Head {
  level: Level | "";
  logger: string;
  message: string;
}
interface Written {
  lines: string[];
  head: Head;
}

/** The logs of an instance, the first the one shown when none is named: production has two workers and the scheduler. */
export const namesOf = (instance: Instance): string[] =>
  instance.stage === "production"
    ? ["web.log", "worker-short.log", "worker-long.log", "scheduler.log", "live.log", "proxy.log", "db.log"]
    : ["web.log", "worker.log", "live.log", "proxy.log", "db.log"];

/** How many of a hundred moments (one every 1.5 seconds) have a line. */
const SHARE: Record<string, number> = {
  "web.log": 34,
  "proxy.log": 48,
  "scheduler.log": 1,
  "live.log": 1,
  "db.log": 1,
};
const share = (log: string) => SHARE[log] ?? 7;

const PATHS = [
  "GET /app/sales-order",
  "GET /app/item/PKG-0412",
  "POST /api/method/frappe.desk.reportview.get",
  "POST /api/method/frappe.desk.form.save.savedocs",
  "GET /api/method/frappe.desk.form.load.getdoc?doctype=Sales+Order&name=SAL-ORD-2026-00318",
  "POST /api/method/frappe.desk.search.search_link",
  "POST /api/method/erpnext.stock.get_item_details.get_item_details",
  "GET /api/method/frappe.realtime.get_user_info",
  "POST /api/method/orchard_packing.api.next_crate",
  "GET /api/resource/Stock%20Entry?limit_page_length=20",
  "GET /api/method/ping",
];
const JOBS = [
  "frappe.email.queue.flush",
  "frappe.utils.global_search.sync_global_search",
  "erpnext.stock.reorder_item.reorder_item",
  "erpnext.accounts.utils.run_ledger_health_checks",
  "orchard_packing.tasks.weigh_crates",
];
const AGENT = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36";

/** What `log` says at moment `n` (`at` in ms), or null: nothing then. */
export function written(instance: Instance, log: string, n: number, at: number): Written | null {
  const r = hash(`${instance.name}/${log}:${n}`);
  if (r % 100 >= share(log)) return null;
  const pick = hash(`${n}${log}${instance.name}`) % 1000;
  const iso = new Date(at).toISOString();
  const [day, clock] = [iso.slice(0, 10), iso.slice(11, 19)];
  const plain = (line: string, head: Partial<Head>): Written => ({
    lines: [line],
    head: { level: "", logger: "", message: line, ...head },
  });
  const python = (level: Level, logger: string, message: string, more: string[] = []): Written => ({
    lines: [`${day} ${clock},${iso.slice(20, 23)} ${level} ${logger} ${message}`, ...more],
    head: { level, logger, message },
  });
  const request = (from: string): Written => {
    const status = pick % 211 === 0 ? 502 : pick % 97 === 0 ? 404 : pick % 41 === 0 ? 304 : 200;
    const month = new Date(at).toUTCString().slice(5, 16).replace(/ /g, "/");
    const line = `${from} - - [${month}:${clock} +0000] "${PATHS[r % PATHS.length]} HTTP/1.1" ${status} ${200 + (r % 9000)} "-" "${AGENT}"`;
    return plain(line, { level: status >= 500 ? "ERROR" : "INFO" });
  };
  switch (log) {
    case "web.log":
      if (pick < 6)
        return python("ERROR", "frappe", "New Exception collected in error log", [
          "Traceback (most recent call last):",
          '  File "apps/frappe/frappe/app.py", line 121, in application',
          "    response = frappe.api.handle(request)",
          '  File "apps/orchard_packing/orchard_packing/api.py", line 48, in next_crate',
          '    frappe.throw(_("Crate {0} is not weighed yet.").format(crate.name))',
          `frappe.exceptions.ValidationError: Crate CR-${1000 + (r % 900)} is not weighed yet.`,
        ]);
      if (pick < 16) return python("WARNING", "orchard_packing.api", `The scale answered slowly: ${2 + (r % 4)}.4 s`);
      if (pick < 30) {
        const message = `Worker exiting (pid: ${20 + (r % 60)})`;
        return plain(`[${day} ${clock} +0000] [${20 + (r % 60)}] [INFO] ${message}`, { level: "INFO", message });
      }
      return request("127.0.0.1");
    case "proxy.log":
      if (pick < 5) {
        const message = `21#21: *${r % 9000} upstream timed out while reading the response header, client: 10.0.4.${r % 200}`;
        return plain(`${day.replace(/-/g, "/")} ${clock} [error] ${message}`, { level: "ERROR", message });
      }
      return request(`10.0.4.${r % 200}`);
    case "scheduler.log":
      return python("INFO", "scheduler", `Enqueued ${1 + (r % 6)} jobs`);
    case "live.log":
      return python("INFO", "realtime", `${r % 2 ? "Connected" : "Left"}: ${1 + (r % 24)} pages open`);
    case "db.log": {
      const message = `Aborted connection ${r % 9000} to db: 'site' (Got timeout reading communication packets)`;
      return plain(`${day} ${clock} ${r % 9000} [Warning] ${message}`, { level: "WARNING", message });
    }
    default: {
      const queue = log === "worker-long.log" ? "long" : "short";
      const id = hash(`${n}job`).toString(16).padStart(8, "0");
      const message =
        pick % 2
          ? `${queue}: ${JOBS[r % JOBS.length]}() (site.internal::${id})`
          : `${queue}: Job OK (site.internal::${id})`;
      return plain(`${clock} ${message}`, { message });
    }
  }
}
