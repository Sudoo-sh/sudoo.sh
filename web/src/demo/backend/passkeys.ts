// The demo's passkeys (src/sudoo/auth/passkeys.py, web/v1/account.py, web/v1/session.py): the visitor's passkeys kept
// in memory for the visit, with the real API's rules (PASSKEYS, PASSKEYS_MAX_PER_ACCOUNT, names, single-use
// ceremonies). The demo has no device to ask: the web app's helpers answer the prompt for it (lib/webauthn.ts), and
// this backend accepts any answer to a ceremony it started.

import type { Passkey, PasskeyStatus } from "@/api/types";
import { confirmed } from "./confirm";
import { ME, record, setting } from "./state";
import { DAY, hex, iso, OPENED, Problem } from "./util";

type Answer = { status: number; body?: unknown; headers?: Record<string, string> };
type Handler = (request: {
  params: Record<string, string>;
  query: URLSearchParams;
  body: Record<string, unknown>;
}) => Answer;

/** What the demo's router lends this module (demo/backend/api.ts). */
export interface Router {
  route: (method: string, path: string, handler: Handler) => void;
  ok: (data: unknown, meta?: Record<string, unknown>, status?: number) => Answer;
  created: (data: unknown) => Answer;
  none: () => Answer;
  signedIn: () => void;
  signIn: () => Answer;
}

const FAILED = "That passkey did not work. Try again, or use another way.";
const GONE = "This passkey step has expired. Start again.";
const LIMIT = "This account already has the most passkeys it can have. Remove one first.";
const OFF = "Passkeys are turned off on this panel: new passkeys cannot be added.";

/** The visitor's passkeys: one synced with a password manager, added a month ago. */
const passkeys: Passkey[] = [
  {
    id: "a1b2c3d4e5f6",
    name: "MacBook Pro",
    created_at: iso(OPENED - 33 * DAY),
    last_used_at: iso(OPENED - 2 * DAY),
    synced: true,
    transports: ["internal", "hybrid"],
  },
];
/** Ceremonies started and not used yet: token -> purpose, five minutes each. */
const ceremonies = new Map<string, { purpose: string; until: number }>();

export const passkeysOn = () => setting("passkeys") === true;
const max = () => Math.min(10, Math.max(1, Number(setting("passkeys_max_per_account") ?? 10)));

export function passkeyStatus(): PasskeyStatus {
  return { count: passkeys.length, max: max(), registration_open: passkeysOn(), available: true };
}

const rpId = () => (typeof location === "undefined" ? "demo.sudoo.sh" : location.hostname);
const random = () => btoa(hex(32)).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");

function start(purpose: string, options: Record<string, unknown>) {
  const ceremony = random();
  ceremonies.set(ceremony, { purpose, until: Date.now() + 5 * 60_000 });
  return { ceremony, options: { challenge: random(), timeout: 60000, userVerification: "required", ...options } };
}

/** For "Confirm it's you" (demo/backend/confirm.ts): how many passkeys, and a ceremony of the check. */
export const passkeyCount = () => passkeys.length;
export const startStepUp = () => start("step_up", { rpId: rpId(), allowCredentials: allowList() });
export const takeStepUp = (token: unknown) => take(token, "step_up");

function take(token: unknown, purpose: string) {
  const found = typeof token === "string" ? ceremonies.get(token) : undefined;
  if (typeof token === "string") ceremonies.delete(token);
  return found !== undefined && found.purpose === purpose && found.until > Date.now();
}

function cleanName(value: unknown): string {
  const name = typeof value === "string" ? value.split(/\s+/).filter(Boolean).join(" ") : "";
  if (!name || name.length > 64 || /[<>]/.test(name))
    throw new Problem(400, "A passkey's name is 1 to 64 characters, without < or >.");
  return name;
}

const allowList = () => passkeys.map((p) => ({ id: p.id, type: "public-key", transports: p.transports }));

export function installPasskeys({ route, ok, created, none, signedIn, signIn }: Router) {
  route("GET", "/account/passkeys", () => {
    signedIn();
    return ok(passkeys, { ...passkeyStatus() });
  });
  route("POST", "/account/passkeys/options", () => {
    signedIn();
    if (!passkeysOn()) throw new Problem(404, OFF);
    confirmed();
    if (passkeys.length >= max()) throw new Problem(409, LIMIT);
    return ok(
      start("register", {
        rp: { id: rpId(), name: "Sudoo.sh" },
        user: { id: random(), name: "sara@example.com", displayName: "Sara Nassar" },
        pubKeyCredParams: [
          { type: "public-key", alg: -7 },
          { type: "public-key", alg: -257 },
        ],
        excludeCredentials: allowList(),
        authenticatorSelection: { residentKey: "required", requireResidentKey: true, userVerification: "required" },
        attestation: "none",
      }),
    );
  });
  route("POST", "/account/passkeys", ({ body }) => {
    signedIn();
    if (!passkeysOn()) throw new Problem(404, OFF);
    const name = cleanName(body.name);
    if (!take(body.ceremony, "register")) throw new Problem(409, GONE);
    if (passkeys.length >= max()) throw new Problem(409, LIMIT);
    const added: Passkey = {
      id: hex(12),
      name,
      created_at: new Date().toISOString(),
      last_used_at: null,
      synced: false,
      transports: ["internal"],
    };
    passkeys.push(added);
    record(ME, "passkey added", { detail: name });
    return created(added);
  });
  route("PATCH", "/account/passkeys/:id", ({ params, body }) => {
    signedIn();
    const found = passkeys.find((p) => p.id === params.id);
    if (!found) throw new Problem(404, "No such passkey.");
    found.name = cleanName(body.name);
    record(ME, "passkey renamed", { detail: found.name });
    return ok(found);
  });
  route("DELETE", "/account/passkeys/:id", ({ params }) => {
    signedIn();
    const at = passkeys.findIndex((p) => p.id === params.id);
    if (at < 0) throw new Problem(404, "No such passkey.");
    confirmed();
    const [gone] = passkeys.splice(at, 1);
    record(ME, "passkey removed", { detail: gone!.name });
    return none();
  });

  route("POST", "/session/passkey/options", () => ok(start("sign_in", { rpId: rpId() })));
  route("POST", "/session/passkey", ({ body }) => {
    if (!take(body.ceremony, "sign_in") || !passkeys.length) throw new Problem(401, FAILED);
    passkeys[0]!.last_used_at = new Date().toISOString();
    record(ME, "signed in with a passkey");
    return signIn();
  });
  route("POST", "/session/second-factor/passkey/options", () =>
    ok(start("second_step", { rpId: rpId(), allowCredentials: allowList() })),
  );
  route("POST", "/session/second-factor/passkey/verify", ({ body }) => {
    if (!take(body.ceremony, "second_step")) throw new Problem(401, FAILED);
    return signIn();
  });
  route("POST", "/credential-step-up/passkey/options", () => {
    signedIn();
    if (!passkeys.length) throw new Problem(409, "This account has no passkey.");
    return ok(start("step_up", { rpId: rpId(), allowCredentials: allowList() }));
  });
  route("POST", "/credential-step-up/passkey", ({ body }) => {
    signedIn();
    if (!String(body.password ?? "")) throw new Problem(400, "The password is not correct.");
    if (!take(body.ceremony, "step_up")) throw new Problem(401, FAILED);
    record(ME, "second-factor check passed for instance passwords", { detail: "passkey" });
    return ok({ fresh_for_seconds: 300, expires_at: Math.floor(Date.now() / 1000) + 300 });
  });
}
