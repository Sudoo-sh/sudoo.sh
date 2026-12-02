/**
 * Passkeys in the browser (WebAuthn). The panel sends the options of a ceremony as JSON, with every binary value in
 * base64url (auth/passkeys.py, py_webauthn's options_to_json); the browser's API wants ArrayBuffers, and its answer is
 * sent back as JSON with base64url again. These helpers do that conversion, and nothing else: the panel checks
 * everything (challenge, origin, relying party, user verification, sign count).
 */

/** Bytes as base64url without padding (RFC 4648, section 5). */
export function toBase64url(bytes: ArrayBuffer | ArrayBufferView): string {
  const view =
    bytes instanceof ArrayBuffer
      ? new Uint8Array(bytes)
      : new Uint8Array(bytes.buffer, bytes.byteOffset, bytes.byteLength);
  let binary = "";
  for (const byte of view) binary += String.fromCharCode(byte);
  return btoa(binary).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
}

/** base64url (with or without padding) as bytes. Throws on characters outside the alphabet. */
export function fromBase64url(text: string): ArrayBuffer {
  if (!/^[A-Za-z0-9_-]*={0,2}$/.test(text)) throw new Error("Not base64url.");
  const plain = text.replace(/=+$/, "").replace(/-/g, "+").replace(/_/g, "/");
  if (plain.length % 4 === 1) throw new Error("Not base64url.");
  const binary = atob(plain + "=".repeat((4 - (plain.length % 4)) % 4));
  const bytes = new Uint8Array(binary.length);
  for (let i = 0; i < binary.length; i++) bytes[i] = binary.charCodeAt(i);
  return bytes.buffer;
}

type Json = Record<string, unknown>;
type Descriptor = { id: string; type: string; transports?: string[] };

const descriptors = (list: unknown) =>
  Array.isArray(list)
    ? (list as Descriptor[]).map((d) => ({
        ...d,
        id: fromBase64url(d.id),
        type: "public-key" as const,
        transports: d.transports as AuthenticatorTransport[] | undefined,
      }))
    : undefined;

/** The panel's options for navigator.credentials.create(), with the binary values as bytes. */
export function creationOptions(options: Json): PublicKeyCredentialCreationOptions {
  const user = options.user as { id: string; name: string; displayName: string };
  return {
    ...(options as unknown as PublicKeyCredentialCreationOptions),
    challenge: fromBase64url(options.challenge as string),
    user: { ...user, id: fromBase64url(user.id) },
    excludeCredentials: descriptors(options.excludeCredentials) ?? [],
  };
}

/** The panel's options for navigator.credentials.get(), with the binary values as bytes. */
export function requestOptions(options: Json): PublicKeyCredentialRequestOptions {
  const allowed = descriptors(options.allowCredentials);
  return {
    ...(options as unknown as PublicKeyCredentialRequestOptions),
    challenge: fromBase64url(options.challenge as string),
    ...(allowed && allowed.length ? { allowCredentials: allowed } : { allowCredentials: undefined }),
  };
}

/** The shape of a credential the panel reads (only the fields it uses), binary values as base64url. */
export interface CredentialJson {
  id: string;
  rawId: string;
  type: string;
  authenticatorAttachment?: string | null;
  response: Record<string, string | string[] | null>;
  clientExtensionResults: Record<string, unknown>;
}

type AnyResponse = AuthenticatorResponse & {
  attestationObject?: ArrayBuffer;
  authenticatorData?: ArrayBuffer;
  signature?: ArrayBuffer;
  userHandle?: ArrayBuffer | null;
  getTransports?: () => string[];
};

/** A credential from the browser as JSON for the panel. */
export function credentialJson(credential: PublicKeyCredential): CredentialJson {
  const answer = credential.response as AnyResponse;
  const response: CredentialJson["response"] = { clientDataJSON: toBase64url(answer.clientDataJSON) };
  if (answer.attestationObject) {
    response.attestationObject = toBase64url(answer.attestationObject);
    response.transports = typeof answer.getTransports === "function" ? answer.getTransports() : [];
  }
  if (answer.authenticatorData) response.authenticatorData = toBase64url(answer.authenticatorData);
  if (answer.signature) response.signature = toBase64url(answer.signature);
  if (answer.userHandle) response.userHandle = toBase64url(answer.userHandle);
  return {
    id: credential.id,
    rawId: toBase64url(credential.rawId),
    type: credential.type,
    authenticatorAttachment: credential.authenticatorAttachment ?? null,
    response,
    clientExtensionResults: { ...(credential.getClientExtensionResults?.() ?? {}) },
  };
}

/** The demo (demo.sudoo.sh) has no relying party to check an answer: it answers the prompt itself, after a moment,
 *  as a device would, and its backend accepts that answer (demo/backend/passkeys.ts). */
const DEMO = import.meta.env.MODE === "demo";

async function demoAnswer(kind: "create" | "get"): Promise<CredentialJson> {
  await new Promise((resolve) => setTimeout(resolve, 600));
  const id = toBase64url(crypto.getRandomValues(new Uint8Array(16)));
  const sample = toBase64url(new TextEncoder().encode("demo"));
  return {
    id,
    rawId: id,
    type: "public-key",
    authenticatorAttachment: "platform",
    response:
      kind === "create"
        ? { clientDataJSON: sample, attestationObject: sample, transports: ["internal"] }
        : { clientDataJSON: sample, authenticatorData: sample, signature: sample },
    clientExtensionResults: {},
  };
}

/** Whether this browser can use passkeys at all (a secure page with the WebAuthn API). */
export function passkeysSupported(): boolean {
  if (DEMO) return true;
  return typeof window !== "undefined" && window.isSecureContext && typeof window.PublicKeyCredential === "function";
}

/** Why a passkey prompt ended without an answer: the person closed it ("cancelled"), the browser cannot ("unsupported")
 *  or the passkey is there already ("exists"); "failed" for anything else. */
export type PasskeyProblem = "cancelled" | "unsupported" | "exists" | "failed";

export function problemOf(error: unknown): PasskeyProblem {
  const name = error instanceof DOMException || error instanceof Error ? error.name : "";
  if (name === "NotAllowedError" || name === "AbortError") return "cancelled";
  if (name === "NotSupportedError" || name === "SecurityError") return "unsupported";
  if (name === "InvalidStateError") return "exists";
  return "failed";
}

export class PasskeyPromptError extends Error {
  constructor(readonly problem: PasskeyProblem) {
    super(problem);
    this.name = "PasskeyPromptError";
  }
}

/** Ask the browser to make a passkey from the panel's options; its answer as JSON. */
export async function createPasskey(options: Json): Promise<CredentialJson> {
  if (DEMO) return demoAnswer("create");
  if (!passkeysSupported()) throw new PasskeyPromptError("unsupported");
  try {
    const made = await navigator.credentials.create({ publicKey: creationOptions(options) });
    if (!made) throw new PasskeyPromptError("cancelled");
    return credentialJson(made as PublicKeyCredential);
  } catch (error) {
    throw error instanceof PasskeyPromptError ? error : new PasskeyPromptError(problemOf(error));
  }
}

/** Ask the browser for a passkey of the panel's options; its answer as JSON. */
export async function getPasskey(options: Json): Promise<CredentialJson> {
  if (DEMO) return demoAnswer("get");
  if (!passkeysSupported()) throw new PasskeyPromptError("unsupported");
  try {
    const found = await navigator.credentials.get({ publicKey: requestOptions(options) });
    if (!found) throw new PasskeyPromptError("cancelled");
    return credentialJson(found as PublicKeyCredential);
  } catch (error) {
    throw error instanceof PasskeyPromptError ? error : new PasskeyPromptError(problemOf(error));
  }
}
