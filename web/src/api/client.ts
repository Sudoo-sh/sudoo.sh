// Calls to /api/v1 with the browser's session: JSON in and out, the CSRF token on every change, and errors as
// ApiError built from the RFC 9457 problem details the API answers with.

import { words } from "@/i18n";
import appProjects from "@/i18n/app-projects";
import common from "@/i18n/common";
import refusals from "@/i18n/refusals";
import subAddress from "@/i18n/sub-address";
import { noteError } from "@/lib/diagnostics";
import { resolvesElsewhere } from "@/lib/path-part";
import { isActivity } from "@/lib/presence";
import { serverReason } from "@/lib/server-reasons";
import type { Envelope } from "./types";

export class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly detail: string,
    readonly requestId?: string,
    readonly retryAfter?: number,
    /** The problem's own code, when it has one: "confirm_required", "second_factor_required", "confirm_cancelled". */
    readonly code?: string,
    /** what else a refusal says (the API adds "state", "created" and "resume" to a failed branch creation, and
     *  "login" to an Open Odoo whose default user is missing) */
    readonly extra: Record<string, unknown> = {},
  ) {
    super(detail);
  }
}

/** Opens "Confirm it's you" with the methods the server named, and answers whether the person confirmed. Set once by
 *  the confirm dialog's host (components/ConfirmDialog.tsx); without one, the refusal reaches the caller as it is. */
export type ConfirmHandler = (methods: string[]) => Promise<boolean>;
let confirmHandler: ConfirmHandler | null = null;
export const setConfirmHandler = (handler: ConfirmHandler | null) => {
  confirmHandler = handler;
};
/** Several calls refused at once share one dialog. */
let confirming: Promise<boolean> | null = null;
function askToConfirm(methods: string[]): Promise<boolean> {
  if (!confirmHandler) return Promise.resolve(false);
  confirming ??= confirmHandler(methods).finally(() => {
    confirming = null;
  });
  return confirming;
}

let csrfToken = "";
export const setCsrfToken = (token: string) => {
  csrfToken = token;
};
let setupCode = "";
/** The first-run setup code (pages/Setup.tsx): sent as X-Setup-Code with every call to /setup/... while the first
 *  account does not exist yet (web/v1/setup_wizard.py), never in an address. */
export const setSetupCode = (code: string) => {
  setupCode = code;
};
/** The CSRF header for a change sent without call() (a piece of an uploaded file, components/ImportDatabase.tsx). */
export const csrfHeaders = (): Record<string, string> => (csrfToken ? { "X-CSRF-Token": csrfToken } : {});

type Method = "GET" | "POST" | "PUT" | "PATCH" | "DELETE";

// A change sent twice at once (a double click, Enter twice) is sent once: the second caller gets the first one's
// answer. The key is the method, the path and the body, and it is forgotten when the answer arrives.
const inFlight = new Map<string, Promise<Envelope<unknown>>>();

export function call<T>(method: Method, path: string, body?: unknown, signal?: AbortSignal): Promise<Envelope<T>> {
  if (method === "GET") return send<T>(method, path, body, signal);
  const key = `${method} ${path} ${body === undefined ? "" : JSON.stringify(body)}`;
  const running = inFlight.get(key);
  if (running) return running as Promise<Envelope<T>>;
  const started = send<T>(method, path, body, signal).finally(() => inFlight.delete(key));
  inFlight.set(key, started);
  return started;
}

// A sensitive change refused for want of a confirmation (403 "confirm_required", web/credential_gate.py): the dialog
// opens once with the methods of the answer, and after a confirmation the same request is sent again, once.
async function send<T>(
  method: Method,
  path: string,
  body?: unknown,
  signal?: AbortSignal,
  retried = false,
): Promise<Envelope<T>> {
  // a path is sent as it is written, or not at all (lib/path-part.ts)
  if (resolvesElsewhere(path)) throw new ApiError(0, words(common).common.error);
  const headers: Record<string, string> = { Accept: "application/json" };
  if (body !== undefined) headers["Content-Type"] = "application/json";
  if (method !== "GET" && csrfToken) headers["X-CSRF-Token"] = csrfToken;
  if (setupCode && path.startsWith("/setup")) headers["X-Setup-Code"] = setupCode;
  // a request that follows a real input of the person (never a poll or a refetch): it keeps "Confirm it's you" open
  // on the server (web/step_up.py, lib/presence.ts)
  if (isActivity(method)) headers["X-Sudoo-Activity"] = "1";
  let response: Response;
  try {
    response = await fetch(`/api/v1${path}`, {
      method,
      headers,
      credentials: "same-origin",
      body: body === undefined ? undefined : JSON.stringify(body),
      signal,
    });
  } catch (error) {
    if (signal?.aborted) throw error; // cancelled on purpose (a newer request replaced it): not a network problem
    throw new ApiError(0, words(common).common.unreachable);
  }
  if (response.status === 204) return { data: undefined as T };
  const json = await response.json().catch(() => ({}));
  if (!response.ok) {
    const retry = Number(response.headers.get("Retry-After")) || undefined;
    if (response.status === 403 && json.code === "confirm_required" && !retried && confirmHandler) {
      const methods = Array.isArray(json.methods) ? (json.methods as unknown[]).map(String) : [];
      if (await askToConfirm(methods)) return send<T>(method, path, body, signal, true);
      throw new ApiError(403, words(common).common.notConfirmed, json.request_id, undefined, "confirm_cancelled");
    }
    // signed out (401) is not an error to report
    if (response.status !== 401)
      noteError(json.request_id ?? response.headers.get("X-Request-ID") ?? undefined, response.status);
    throw new ApiError(response.status, json.detail ?? response.statusText, json.request_id, retry, json.code, {
      ...(typeof json.state === "string" ? { state: json.state } : {}),
      ...(json.created === true ? { created: true } : {}),
      ...(json.resume === true ? { resume: true } : {}),
      ...(typeof json.login === "string" ? { login: json.login } : {}),
      // a refused sub-addressed e-mail address: the address without its tag
      ...(typeof json.base === "string" ? { base: json.base } : {}),
      // a site's backup without its key or a part of its files (components/ImportSite.tsx)
      ...(Array.isArray(json.missing) ? { missing: json.missing } : {}),
      // a merge refused because the source moved since its review; an address whose checks failed
      ...(json.moved === true ? { moved: true } : {}),
      ...(Array.isArray(json.checks) ? { checks: json.checks } : {}),
      // a backup kept from deletion by hand (409 "backup_too_new"): its age limit and when it can go
      ...(typeof json.hours === "number" ? { hours: json.hours } : {}),
      ...(typeof json.deletable_at === "string" ? { deletable_at: json.deletable_at } : {}),
    });
  }
  return json as Envelope<T>;
}

export const api = {
  get: <T>(path: string) => call<T>("GET", path).then((r) => r.data),
  page: <T>(path: string) => call<T>("GET", path),
  post: <T>(path: string, body: unknown = {}, signal?: AbortSignal) =>
    call<T>("POST", path, body, signal).then((r) => r.data),
  /** a POST whose answer's meta counts too */
  postPage: <T>(path: string, body: unknown = {}) => call<T>("POST", path, body),
  put: <T>(path: string, body: unknown = {}) => call<T>("PUT", path, body).then((r) => r.data),
  patch: <T>(path: string, body: unknown) => call<T>("PATCH", path, body).then((r) => r.data),
  del: <T = void>(path: string, body?: unknown) => call<T>("DELETE", path, body).then((r) => r.data),
};

/** A refusal the web app words itself, in the reader's language (the server's text is English): a sub-addressed
 *  e-mail address refused by SUB_ADDRESS_POLICY, an unfinished copy that was to become a production instance, a stage the reader may not change. */
function ownWords(error: ApiError): string | null {
  const t = words(subAddress);
  if (error.code === "sub_address_tag") return t.sub_address_tag(String(error.extra.base ?? ""));
  if (error.code === "sub_address_shared") return t.sub_address_shared;
  if (error.code === "copy_unfinished") return words(refusals).copy_unfinished;
  const own = words(appProjects).refusals;
  if (error.code && Object.hasOwn(own, error.code))
    return own[error.code as keyof typeof own]((error.extra.values ?? {}) as Record<string, string>);
  if (error.code === "stage_not_allowed") return words(refusals).stage_not_allowed;
  return null;
}

export const errorText = (error: unknown) =>
  error instanceof ApiError
    ? (ownWords(error) ?? serverReason(error.detail))
    : error instanceof Error
      ? error.message
      : words(common).common.error;
