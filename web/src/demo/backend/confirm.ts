// "Confirm it's you" in the demo (src/sudoo/web/step_up.py, web/v1/confirm.py, web/credential_gate.py): one window of
// CONFIRM_WINDOW_MINUTES in this browser tab for every sensitive change. A sensitive route calls confirmed() and is
// refused with 403 "confirm_required" and the visitor's methods until a check passes. Offline: any 6 digits are a
// right code, any recovery code or password is right, and the passkey prompt is the browser's own.

import { Problem } from "./util";

/** A refusal with the problem's extension members (the real API's "code" and "methods"). */
export class ConfirmRequired extends Problem {
  constructor(readonly extra: Record<string, unknown>) {
    super(
      403,
      "This needs a fresh check that it is you: confirm it's you (POST /api/v1/session/confirm), then try again.",
    );
  }
}

let until = 0;

/** The window's length: the setting, kept between 5 and 60 minutes as the server keeps it. */
function minutes(read: (key: string) => unknown) {
  const value = Number(read("confirm_window_minutes") ?? 15);
  return Math.min(60, Math.max(5, Number.isFinite(value) ? Math.round(value) : 15));
}

/** End the window: a sign-out, a password change, the other sessions ended, or the web app's quiet lock when the person is away. */
export function lockConfirmation() {
  until = 0;
}

export interface ConfirmDeps {
  route: (method: string, path: string, handler: (request: { body: Record<string, unknown> }) => unknown) => void;
  ok: (data: unknown) => unknown;
  none: () => unknown;
  signedIn: () => void;
  record: (detail: string, method?: string) => void;
  setting: (key: string) => unknown;
  /** The visitor's second factors ("totp", "email"), passkeys and recovery codes left, read when asked. */
  factors: () => string[];
  passkeys: () => number;
  recoveryLeft: () => number;
  takePasskey: (ceremony: unknown) => boolean;
  startPasskey: () => unknown;
}

let deps: ConfirmDeps | null = null;

/** The methods the visitor's account has, as GET /session/confirm names them. */
export function methods(): string[] {
  if (!deps) return [];
  const factors = deps.factors();
  const found = deps.passkeys() > 0 ? ["passkey"] : [];
  if (factors.includes("totp")) found.push("totp");
  if (factors.includes("email")) found.push("email");
  if (factors.includes("totp") && deps.recoveryLeft() > 0) found.push("recovery");
  if (found.length === 0) found.push("password");
  return found;
}

/** Throw the refusal unless the window is open; nothing renews it. */
export function confirmed() {
  if (Date.now() < until) return;
  throw new ConfirmRequired({ code: "confirm_required", methods: methods() });
}

/** What GET /session/confirm answers: never how long the window lasts. */
function state() {
  const idle = Number(deps?.setting("confirm_idle_minutes") ?? 5);
  return {
    confirmed: Date.now() < until,
    methods: methods(),
    idle_minutes: Math.min(30, Math.max(1, Number.isFinite(idle) ? Math.round(idle) : 5)),
  };
}

/** A sign-in that finished opens the window (SIGN_IN_CONFIRMS), as a confirmation would: a second factor or a passkey
 *  always (`strong`), a first factor alone only for an account that has nothing stronger. */
export function confirmBySignIn(strong: boolean) {
  if (!deps || deps.setting("sign_in_confirms") === false) return;
  if (strong || methods().every((m) => m === "password")) until = Date.now() + minutes(deps.setting) * 60_000;
}

export function installConfirm(given: ConfirmDeps) {
  deps = given;
  const { route, ok, none, signedIn, record } = given;
  route("GET", "/session/confirm", () => {
    signedIn();
    return ok(state());
  });
  route("POST", "/session/confirm", ({ body }) => {
    signedIn();
    const method = String(body.method ?? "");
    if (!methods().includes(method)) {
      if (method === "password")
        throw new Problem(400, "This account has a second factor: confirm with it, not with the password alone.");
      throw new Problem(400, `Choose one of: ${methods().join(", ")}.`);
    }
    const code = String(body.code ?? "").replace(/\s/g, "");
    const passed =
      method === "passkey"
        ? given.takePasskey(body.ceremony)
        : method === "password"
          ? String(body.password ?? "") !== ""
          : method === "recovery"
            ? code.length >= 8
            : /^\d{6}$/.test(code);
    if (!passed) {
      record("confirmation refused", method);
      throw new Problem(
        400,
        method === "password" ? "The password is not correct." : "The code is not correct, or it has expired.",
      );
    }
    until = Date.now() + minutes(given.setting) * 60_000;
    record("confirmed it's you", method);
    return ok(state());
  });
  route("POST", "/session/confirm/email", () => {
    signedIn();
    if (!given.factors().includes("email")) throw new Problem(400, "This account does not use a code that is sent.");
    return ok({ sent_to: "s***@example.com" });
  });
  route("POST", "/session/confirm/passkey/options", () => {
    signedIn();
    if (!given.passkeys()) throw new Problem(409, "This account has no passkey.");
    return ok(given.startPasskey());
  });
  route("DELETE", "/session/confirm", () => {
    signedIn();
    if (Date.now() < until) record("confirmation locked");
    lockConfirmation();
    return none();
  });
}
