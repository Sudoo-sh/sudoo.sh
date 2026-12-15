// Mutation testing of the web files changed on this branch: `npm run mutation:diff [base]` (default origin/main).
// Committed changes only: it refuses to run with uncommitted work, which `<base>...HEAD` would leave out.
import { execFileSync, spawnSync } from "node:child_process";

const base = process.argv[2] ?? "origin/main";
const git = (...args) => execFileSync("git", args, { encoding: "utf8" });

if (git("status", "--porcelain").trim()) {
  console.error("Uncommitted changes: commit them first (the diff is taken from the commits, " + base + "...HEAD).");
  process.exit(2);
}
const prefix = git("rev-parse", "--show-prefix").trim(); // "web/" when run from web/
const changed = git("diff", "--name-only", "-z", "--diff-filter=ACMRTUXB", `${base}...HEAD`)
  .split("\0")
  .filter((path) => path.startsWith(prefix))
  .map((path) => path.slice(prefix.length))
  .filter((path) => /^src\/.*\.(ts|tsx)$/.test(path))
  .filter((path) => !/\.(test|spec)\.(ts|tsx)$/.test(path) && !path.endsWith(".d.ts"))
  .filter((path) => !path.startsWith("src/demo/") && !path.startsWith("src/i18n/"));

if (!changed.length) {
  console.log(`No changed source files of the web app since ${base}: nothing to mutate.`);
  process.exit(0);
}
const withComma = changed.find((path) => path.includes(","));
if (withComma) {
  console.error(`Cannot pass "${withComma}" to Stryker (its --mutate list is comma-separated).`);
  process.exit(2);
}
console.log(`Mutating ${changed.length} file(s) changed since ${base}:\n  ${changed.join("\n  ")}`);
const result = spawnSync("node_modules/.bin/stryker", ["run", "--mutate", changed.join(",")], { stdio: "inherit" });
process.exit(result.status ?? 1);
