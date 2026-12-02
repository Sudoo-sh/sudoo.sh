import { describe, expect, it } from "vitest";
import { creationOptions, credentialJson, fromBase64url, problemOf, requestOptions, toBase64url } from "./webauthn";

const bytes = (...values: number[]) => new Uint8Array(values);
const asArray = (buffer: ArrayBuffer | ArrayBufferView) =>
  Array.from(buffer instanceof ArrayBuffer ? new Uint8Array(buffer) : new Uint8Array(buffer.buffer));

describe("base64url", () => {
  it("writes bytes without padding and with the URL-safe alphabet", () => {
    expect(toBase64url(bytes())).toBe("");
    expect(toBase64url(bytes(0xfb))).toBe("-w");
    expect(toBase64url(bytes(0xff, 0xff))).toBe("__8");
    expect(toBase64url(bytes(0xfb, 0xff, 0xbf))).toBe("-_-_");
    expect(toBase64url(new TextEncoder().encode("Sudoo.sh"))).toBe("U3Vkb28uc2g");
  });
  it("reads with or without padding", () => {
    expect(asArray(fromBase64url("-w"))).toEqual([0xfb]);
    expect(asArray(fromBase64url("-w=="))).toEqual([0xfb]);
    expect(new TextDecoder().decode(fromBase64url("U3Vkb28uc2g"))).toBe("Sudoo.sh");
    expect(asArray(fromBase64url(""))).toEqual([]);
  });
  it("goes both ways for every byte value and length", () => {
    const all = Uint8Array.from({ length: 256 }, (_, i) => i);
    for (let length = 0; length <= 40; length++) {
      const part = all.slice(length * 3, length * 3 + length);
      expect(asArray(fromBase64url(toBase64url(part)))).toEqual(Array.from(part));
    }
    expect(asArray(fromBase64url(toBase64url(all)))).toEqual(Array.from(all));
  });
  it("takes a view of part of a buffer", () => {
    const whole = bytes(1, 2, 3, 4, 5);
    expect(toBase64url(whole.subarray(1, 3))).toBe(toBase64url(bytes(2, 3)));
  });
  it("refuses text that is not base64url", () => {
    expect(() => fromBase64url("ab+c")).toThrow();
    expect(() => fromBase64url("ab/c")).toThrow();
    expect(() => fromBase64url("a")).toThrow();
    expect(() => fromBase64url("ab c")).toThrow();
  });
});

describe("options", () => {
  it("turns the creation options' challenge, user id and excluded passkeys into bytes", () => {
    const made = creationOptions({
      rp: { id: "panel.example.com", name: "Sudoo.sh" },
      user: { id: "AQID", name: "sam@example.com", displayName: "Sam" },
      challenge: "BAUG",
      pubKeyCredParams: [{ type: "public-key", alg: -7 }],
      excludeCredentials: [{ id: "BwgJ", type: "public-key", transports: ["internal"] }],
      authenticatorSelection: { residentKey: "required", userVerification: "required" },
    });
    expect(asArray(made.challenge as ArrayBuffer)).toEqual([4, 5, 6]);
    expect(asArray(made.user.id as ArrayBuffer)).toEqual([1, 2, 3]);
    expect(made.user.name).toBe("sam@example.com");
    expect(asArray(made.excludeCredentials![0]!.id as ArrayBuffer)).toEqual([7, 8, 9]);
    expect(made.authenticatorSelection?.userVerification).toBe("required");
  });
  it("leaves the allowed list out when there is none (signing in on its own)", () => {
    const alone = requestOptions({ challenge: "BAUG", rpId: "panel.example.com", userVerification: "required" });
    expect(alone.allowCredentials).toBeUndefined();
    expect(alone.rpId).toBe("panel.example.com");
    const own = requestOptions({
      challenge: "BAUG",
      rpId: "x",
      allowCredentials: [{ id: "BwgJ", type: "public-key" }],
    });
    expect(asArray(own.allowCredentials![0]!.id as ArrayBuffer)).toEqual([7, 8, 9]);
  });
});

describe("credentialJson", () => {
  it("writes an assertion's binary values as base64url", () => {
    const answer = {
      id: "BwgJ",
      rawId: bytes(7, 8, 9).buffer,
      type: "public-key",
      authenticatorAttachment: "platform",
      response: {
        clientDataJSON: bytes(1).buffer,
        authenticatorData: bytes(2).buffer,
        signature: bytes(3).buffer,
        userHandle: bytes(4).buffer,
      },
      getClientExtensionResults: () => ({}),
    } as unknown as PublicKeyCredential;
    expect(credentialJson(answer)).toEqual({
      id: "BwgJ",
      rawId: "BwgJ",
      type: "public-key",
      authenticatorAttachment: "platform",
      response: { clientDataJSON: "AQ", authenticatorData: "Ag", signature: "Aw", userHandle: "BA" },
      clientExtensionResults: {},
    });
  });
  it("writes an attestation and its transports", () => {
    const answer = {
      id: "AQ",
      rawId: bytes(1).buffer,
      type: "public-key",
      response: { clientDataJSON: bytes(1).buffer, attestationObject: bytes(5).buffer, getTransports: () => ["usb"] },
    } as unknown as PublicKeyCredential;
    expect(credentialJson(answer).response).toEqual({
      clientDataJSON: "AQ",
      attestationObject: "BQ",
      transports: ["usb"],
    });
  });
});

describe("problemOf", () => {
  it("tells a closed prompt from a browser that cannot", () => {
    expect(problemOf(new DOMException("x", "NotAllowedError"))).toBe("cancelled");
    expect(problemOf(new DOMException("x", "InvalidStateError"))).toBe("exists");
    expect(problemOf(new DOMException("x", "SecurityError"))).toBe("unsupported");
    expect(problemOf(new Error("x"))).toBe("failed");
  });
});
