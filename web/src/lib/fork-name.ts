/** The name the Fork dialog suggests for a new branch made from `source`: the source's name and the panel's suffix
 *  (BRANCH_FORK_SUFFIX), then -2, -3 while that name is taken; at most 200 characters, as git allows. */
export function forkName(source: string, taken: readonly string[], suffix: string | undefined): string {
  const end = suffix || "-fork";
  const used = new Set(taken);
  for (let n = 1; ; n++) {
    const tail = n === 1 ? end : `${end}-${n}`;
    const name = `${source.slice(0, 200 - tail.length)}${tail}`;
    if (!used.has(name)) return name;
  }
}
