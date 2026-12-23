/** The Odoo version a branch's name stands for: "19.0", "19.0-fix-taxes" or "staging-19.0"; none when it names no
 * version the panel offers, or several. */
export function versionOfBranch(branch: string, offered: string[]): string | undefined {
  // whole numbers only: neither "saas-19.10" nor "release-2.19.0" is Odoo 19.0
  const numbers = new Set(branch.match(/\d+(?:\.\d+)*/g) ?? []);
  const named = offered.filter((version) => numbers.has(version));
  return named.length === 1 ? named[0] : undefined;
}
