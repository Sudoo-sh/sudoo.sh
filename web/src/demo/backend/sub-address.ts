// SUB_ADDRESS_POLICY in the demo, as src/sudoo/sub_address.py does it: name+tag@example.com reaches the inbox of
// name@example.com. "allow" accepts it, "flag" marks the account (sub_address_of) and audit-logs it, "refuse" answers
// 422 with the code the web app words (sub_address_tag, with the address without its tag, or sub_address_shared).

import type { User } from "@/api/types";
import { ME, record, setting, users } from "./state";
import { Problem } from "./util";

/** A 422 with its problem code: api.ts passes `extra` on as the real API's extension members. */
export class SubAddressRefused extends Problem {
  constructor(
    detail: string,
    readonly extra: Record<string, unknown>,
  ) {
    super(422, detail);
  }
}

const separators = () => String(setting("sub_address_separators") || "+");
const domains = () =>
  String(setting("sub_address_domains") ?? "")
    .split(",")
    .map((d) => d.trim().toLowerCase().replace(/^@/, ""))
    .filter(Boolean);

function parts(email: string): [string, string] {
  const lower = email.trim().toLowerCase();
  const at = lower.lastIndexOf("@");
  return at < 0 ? [lower, ""] : [lower.slice(0, at), lower.slice(at + 1)];
}

function tagAt(local: string): number {
  const found = [...separators()].map((mark) => local.indexOf(mark)).filter((at) => at > 0);
  return found.length ? Math.min(...found) : -1;
}

/** The address lower-cased, without its tag: for comparing only. */
export function normalise(email: string): string {
  const [local, domain] = parts(email);
  if (!domain) return email.trim().toLowerCase();
  const cut = tagAt(local);
  return `${cut > 0 ? local.slice(0, cut) : local}@${domain}`;
}

const inScope = (email: string) => !domains().length || domains().includes(parts(email)[1]);
const tagged = (email: string) => tagAt(parts(email)[0]) > 0;

/** Another account's address that reaches the same inbox, or null. */
function twin(email: string, otherThan?: string): string | null {
  const wanted = normalise(email);
  const typed = email.trim().toLowerCase();
  const found = users.find(
    (u) => u.name !== otherThan && u.email && u.email.toLowerCase() !== typed && normalise(u.email) === wanted,
  );
  return found?.email ?? null;
}

interface Verdict {
  code: "sub_address_tag" | "sub_address_shared";
  base: string;
}

function judge(email: string, otherThan?: string): Verdict | null {
  if (!email.includes("@") || !inScope(email)) return null;
  if (tagged(email)) return { code: "sub_address_tag", base: normalise(email) };
  const shared = twin(email, otherThan);
  return shared ? { code: "sub_address_shared", base: shared } : null;
}

const policy = () => String(setting("sub_address_policy") ?? "allow");

/** Refuse (422, audit-logged) an address SUB_ADDRESS_POLICY=refuse does not accept. */
export function screen(email: string, where: string, otherThan?: string, target?: string): void {
  if (policy() !== "refuse") return;
  const verdict = judge(email, otherThan);
  if (!verdict) return;
  record(ME, "refused: sub-addressed e-mail", {
    ok: false,
    detail: `${where}: ${email} (same inbox as ${verdict.base})`,
    target: target ?? email,
  });
  if (verdict.code === "sub_address_tag")
    throw new SubAddressRefused(
      `This panel does not accept sub-addressed e-mail addresses (with a tag such as name+tag@). Use the address without the tag: ${verdict.base}.`,
      { code: verdict.code, base: verdict.base },
    );
  throw new SubAddressRefused("This address reaches the same inbox as an existing account. Use another address.", {
    code: verdict.code,
  });
}

/** After an account got `email`: marked under "flag" (audit-logged), unmarked otherwise. */
export function mark(user: User): void {
  const verdict = policy() === "flag" && user.email ? judge(user.email, user.name) : null;
  user.sub_address_of = verdict?.base ?? null;
  if (verdict)
    record(ME, "account flagged as a sub-address", {
      detail: `${user.email}: same inbox as ${verdict.base}`,
      target: user.name,
    });
}

/** What the Accounts page's Sub-addresses tab lists: marked, or a sub-address whatever the policy. */
export const looksLikeOne = (user: User): boolean =>
  !!user.sub_address_of ||
  (!!user.email && inScope(user.email) && (tagged(user.email) || !!twin(user.email, user.name)));
