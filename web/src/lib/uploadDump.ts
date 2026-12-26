// Upload one dump to an instance in pieces (web/v1/imports.py) and give back the upload's id, for the guided move
// from Odoo.sh. Same remembered upload as the Import database dialog (components/ImportDatabase.tsx): choosing the
// same file again after a reload continues where the server stopped. A refusal (4xx) is final; a dropped connection
// or a busy server is tried again, a little later each time.

import { api, ApiError, csrfHeaders } from "@/api/client";
import { pathPart } from "@/lib/path-part";

export interface DumpUpload {
  id: string;
  file_name: string;
  format: string;
  size: number;
  received: number;
  complete: boolean;
  chunk_size: number;
}

export const ACCEPTED_DUMP = /\.(zip|dump|sql|sql\.gz)$/i;
const TRIES = 8;
const storeKey = (instance: string, slot?: string) => `sudoo.import.${instance}${slot ? `.${slot}` : ""}`;

interface Remembered {
  id: string;
  name: string;
  size: number;
  modified: number;
}

function remembered(instance: string, slot?: string): Remembered | null {
  try {
    return JSON.parse(localStorage.getItem(storeKey(instance, slot)) ?? "null") as Remembered | null;
  } catch {
    return null;
  }
}

function remember(instance: string, value: Remembered | null, slot?: string) {
  try {
    if (value) localStorage.setItem(storeKey(instance, slot), JSON.stringify(value));
    else localStorage.removeItem(storeKey(instance, slot));
  } catch {
    // a private window: an interrupted upload starts again from the beginning
  }
}

const wait = (ms: number, signal: AbortSignal) =>
  new Promise<void>((resolve, reject) => {
    const timer = setTimeout(resolve, ms);
    signal.addEventListener(
      "abort",
      () => {
        clearTimeout(timer);
        reject(new DOMException("aborted", "AbortError"));
      },
      { once: true },
    );
  });

async function sendPiece(
  instance: string,
  upload: DumpUpload,
  offset: number,
  piece: Blob,
  signal: AbortSignal,
): Promise<DumpUpload> {
  const response = await fetch(
    `/api/v1/instances/${pathPart(instance)}/imports/${pathPart(upload.id)}?offset=${offset}`,
    {
      method: "PUT",
      headers: { "Content-Type": "application/octet-stream", Accept: "application/json", ...csrfHeaders() },
      credentials: "same-origin",
      body: piece,
      signal,
    },
  );
  const json = await response.json().catch(() => ({}));
  if (response.status === 409) return { ...upload, received: Number(json.meta?.received ?? offset) };
  if (!response.ok) throw new ApiError(response.status, json.detail ?? response.statusText);
  return json.data as DumpUpload;
}

export interface UploadHooks {
  signal: AbortSignal;
  onProgress: (done: number, total: number) => void;
  /** the upload continues from a earlier one: how much the server already has */
  onResume: (received: number) => void;
  onRetry: (retrying: boolean) => void;
}

/** Upload `file` into `instance`; resolves with the finished upload. Rejects on a refusal or when aborted. `slot`: one of
 *  several files that belong together, remembered apart, also when it is finished: until forgetUpload. */
export async function uploadDump(instance: string, file: File, hooks: UploadHooks, slot?: string): Promise<DumpUpload> {
  let upload: DumpUpload | null = null;
  const earlier = remembered(instance, slot);
  if (earlier && earlier.name === file.name && earlier.size === file.size && earlier.modified === file.lastModified) {
    upload = await api
      .get<DumpUpload>(`/instances/${pathPart(instance)}/imports/${pathPart(earlier.id)}`)
      .catch(() => null);
    if (upload?.received) hooks.onResume(upload.received);
  }
  if (!upload) {
    upload = await api.post<DumpUpload>(`/instances/${pathPart(instance)}/imports`, {
      file_name: file.name,
      size: file.size,
    });
    remember(instance, { id: upload.id, name: file.name, size: file.size, modified: file.lastModified }, slot);
  }
  let failures = 0;
  hooks.onProgress(upload.received, file.size);
  while (upload.received < file.size) {
    const offset: number = upload.received;
    try {
      upload = await sendPiece(instance, upload, offset, file.slice(offset, offset + upload.chunk_size), hooks.signal);
      failures = 0;
      hooks.onRetry(false);
    } catch (problem) {
      if (hooks.signal.aborted) throw problem;
      if (problem instanceof ApiError && problem.status >= 400 && problem.status < 500) throw problem;
      if (++failures > TRIES) throw problem;
      hooks.onRetry(true);
      await wait(Math.min(30_000, 1000 * 2 ** failures), hooks.signal);
      upload =
        (await api
          .get<DumpUpload>(`/instances/${pathPart(instance)}/imports/${pathPart(upload.id)}`)
          .catch(() => null)) ?? upload;
    }
    hooks.onProgress(upload.received, file.size);
  }
  if (!slot) remember(instance, null);
  return upload;
}

export const forgetUpload = (instance: string, slot: string) => remember(instance, null, slot);
