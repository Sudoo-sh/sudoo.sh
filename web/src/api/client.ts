// Calls to /api/v1 with the browser's session: JSON in and out, the CSRF token on every change, and errors as
// ApiError built from the RFC 9457 problem details the API answers with.

import { words } from "@/i18n";
import common from "@/i18n/common";
import { noteError } from "@/lib/diagnostics";
import type { Envelope } from "./types";

export class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly detail: string,
    readonly requestId?: string,
    readonly retryAfter?: number,
    /** what else a refusal says (the API adds "state", "created" and "resume" to a failed branch creation) */
    readonly extra: Record<string, unknown> = {},
  ) {
    super(detail);
  }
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

async function send<T>(method: Method, path: string, body?: unknown, signal?: AbortSignal): Promise<Envelope<T>> {
  const headers: Record<string, string> = { Accept: "application/json" };
  if (body !== undefined) headers["Content-Type"] = "application/json";
  if (method !== "GET" && csrfToken) headers["X-CSRF-Token"] = csrfToken;
  if (setupCode && path.startsWith("/setup")) headers["X-Setup-Code"] = setupCode;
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
    // signed out (401) is not an error to report
    if (response.status !== 401)
      noteError(json.request_id ?? response.headers.get("X-Request-ID") ?? undefined, response.status);
    throw new ApiError(response.status, json.detail ?? response.statusText, json.request_id, retry, {
      ...(typeof json.state === "string" ? { state: json.state } : {}),
      ...(json.created === true ? { created: true } : {}),
      ...(json.resume === true ? { resume: true } : {}),
    });
  }
  return json as Envelope<T>;
}

export const api = {
  get: <T>(path: string) => call<T>("GET", path).then((r) => r.data),
  page: <T>(path: string) => call<T>("GET", path),
  post: <T>(path: string, body: unknown = {}, signal?: AbortSignal) =>
    call<T>("POST", path, body, signal).then((r) => r.data),
  put: <T>(path: string, body: unknown = {}) => call<T>("PUT", path, body).then((r) => r.data),
  patch: <T>(path: string, body: unknown) => call<T>("PATCH", path, body).then((r) => r.data),
  del: <T = void>(path: string, body?: unknown) => call<T>("DELETE", path, body).then((r) => r.data),
};

export const errorText = (error: unknown) =>
  error instanceof ApiError ? error.detail : error instanceof Error ? error.message : words(common).common.error;
