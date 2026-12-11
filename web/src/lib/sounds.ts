// The five sounds of the notifications. A build that succeeded plays a short recorded chime (public/sounds/success.*,
// CC0 1.0, THIRD_PARTY_NOTICES.md); the four others are made here with the Web Audio API, so they weigh nothing:
//
//   push received    P1   one soft chime
//   build started    B2   one short pop
//   build failed     E10  two chimes falling
//   warning          W2   two chimes, the second lower
//
// All five sit at the same loudness (LEVEL_DB, RMS; the recording was levelled to it). Browsers let a page make
// sound only after the person has clicked or typed on it: the AudioContext is made at that first gesture
// (installAudioUnlock), and until then, or when the browser refuses, a sound is simply not played: never an error.

import type { NotifyKind } from "./notify";

const RATE = 48000;
const TURN = Math.PI * 2;
/** The loudness of every sound, in dBFS (RMS). */
export const LEVEL_DB = -26;
const PEAK = 0.47;

const smooth = (x: number) => {
  const t = Math.min(1, Math.max(0, x));
  return t * t * (3 - 2 * t);
};

/** [start s, frequency Hz, length s, weight] */
type Note = readonly [number, number, number, number];
/** [length s, notes, sheen (upper partials), attack style, pitch bend] */
export type Tone = readonly [number, readonly Note[], number, "chime" | "pop", number];

export const TONES = {
  P1: [0.38, [[0, 582, 0.35, 1]], 0.126, "chime", -0.017],
  B2: [0.31, [[0, 729, 0.28, 1]], 0.088, "pop", -0.042],
  E10: [
    0.77,
    [
      [0, 512, 0.37, 0.94],
      [0.153, 385, 0.59, 0.91],
    ],
    0.073,
    "chime",
    0.012,
  ],
  W2: [
    0.62,
    [
      [0, 695, 0.29, 0.8],
      [0.16, 610, 0.43, 0.93],
    ],
    0.105,
    "chime",
    -0.011,
  ],
} as const satisfies Record<string, Tone>;

/** The samples of a tone (mono, RATE), at LEVEL_DB, its peak at most PEAK, starting and ending at silence. */
export function toneSamples([length, notes, sheen, style, bend]: Tone, levelDb = LEVEL_DB): Float32Array {
  const out = new Float32Array(Math.round(length * RATE));
  const partials: readonly (readonly [number, number, number])[] = [
    [1, 1, 0.235],
    [1.996, 0.095, 0.109],
    [2.667, sheen, 0.068],
    [4.084, sheen * 0.34, 0.032],
  ];
  for (const [on, hz, life, weight] of notes) {
    const start = Math.round(on * RATE);
    const count = Math.min(out.length - start, Math.floor(life * RATE));
    for (let i = 0; i < count; i++) {
      const t = i / RATE;
      const clock = t + 0.019 * bend * (1 - Math.exp(-t / 0.019));
      let sum = 0;
      for (const [ratio, amplitude, decay] of partials)
        sum += amplitude * Math.exp(-t / (life * decay)) * Math.sin(TURN * hz * ratio * clock);
      const attack = smooth(t / (style === "pop" ? 0.012 : 0.015));
      const release = smooth((count - 1 - i) / (RATE * 0.051));
      out[start + i] = out[start + i]! + weight * sum * attack * release;
    }
  }
  // a gentle low-pass with two faint echoes, then a fade to silence at the very end
  const dry = out.slice();
  const alpha = 1 - Math.exp((-TURN * 2360) / RATE);
  let low = 0;
  let squares = 0;
  let peak = 0;
  for (let i = 0; i < out.length; i++) {
    low += alpha * (dry[i]! + 0.07 * (dry[i - 1008] ?? 0) + 0.027 * (dry[i - 1824] ?? 0) - low);
    out[i] = low * smooth((out.length - 1 - i) / (RATE * 0.06));
    squares += out[i]! * out[i]!;
    peak = Math.max(peak, Math.abs(out[i]!));
  }
  if (!squares || !peak) return out;
  const scale = Math.min(Math.pow(10, levelDb / 20) / Math.sqrt(squares / out.length), PEAK / peak);
  return out.map((value) => scale * value);
}

export const SOUND_OF: Record<NotifyKind, keyof typeof TONES | "success"> = {
  push_received: "P1",
  build_started: "B2",
  build_succeeded: "success",
  build_failed: "E10",
  warning: "W2",
};

/** A volume of 0 to 100 as a gain: squared, so the slider feels even to the ear. */
export const gainOf = (volume: number) => Math.pow(Math.min(100, Math.max(0, volume)) / 100, 2);

let context: AudioContext | null = null;
const buffers = new Map<string, AudioBuffer>();
let recording: Promise<AudioBuffer | null> | null = null;

/** Make (or wake) the AudioContext; only works inside a gesture of the person. Never throws. */
export function unlockAudio(): void {
  try {
    const Context =
      window.AudioContext ?? (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext;
    if (!Context) return;
    context ??= new Context();
    if (context.state === "suspended") void context.resume().catch(() => undefined);
  } catch {
    context = null; // refused: the panel stays silent
  }
}

let installed = false;
/** Unlock the sounds at the person's first click or key press on the page. */
export function installAudioUnlock(): void {
  if (installed || typeof window === "undefined") return;
  installed = true;
  const once = () => {
    unlockAudio();
    if (context?.state === "running" || context?.state === "suspended") {
      window.removeEventListener("pointerdown", once, true);
      window.removeEventListener("keydown", once, true);
    }
  };
  window.addEventListener("pointerdown", once, true);
  window.addEventListener("keydown", once, true);
}

function successFile(): string {
  const base = import.meta.env.BASE_URL ?? "/";
  let ogg = false;
  try {
    ogg = new Audio().canPlayType('audio/ogg; codecs="vorbis"') !== "";
  } catch {
    ogg = false;
  }
  return `${base}sounds/success.${ogg ? "ogg" : "mp3"}`;
}

async function recorded(audio: AudioContext): Promise<AudioBuffer | null> {
  recording ??= fetch(successFile())
    .then((answer) => (answer.ok ? answer.arrayBuffer() : Promise.reject(new Error(String(answer.status)))))
    .then((bytes) => audio.decodeAudioData(bytes))
    .catch(() => {
      recording = null; // tried again next time
      return null;
    });
  return recording;
}

function synthesised(audio: AudioContext, name: keyof typeof TONES): AudioBuffer {
  let buffer = buffers.get(name);
  if (!buffer) {
    const samples = toneSamples(TONES[name]);
    buffer = audio.createBuffer(1, samples.length, RATE);
    buffer.getChannelData(0).set(samples);
    buffers.set(name, buffer);
  }
  return buffer;
}

/** Play the sound of `kind` at `volume` (0 to 100). Silent, never an error, while the browser does not allow sound. */
export async function playSound(kind: NotifyKind, volume: number): Promise<boolean> {
  const audio = context;
  if (!audio || audio.state !== "running" || volume <= 0) return false;
  try {
    const name = SOUND_OF[kind];
    const buffer = name === "success" ? await recorded(audio) : synthesised(audio, name);
    if (!buffer) return false;
    const source = audio.createBufferSource();
    const gain = audio.createGain();
    gain.gain.value = gainOf(volume);
    source.buffer = buffer;
    source.connect(gain).connect(audio.destination);
    source.onended = () => {
      source.disconnect();
      gain.disconnect();
    };
    source.start();
    return true;
  } catch {
    return false;
  }
}

/** Play a sound from a press of the person (the Play buttons of My account): the sounds are unlocked first. */
export async function previewSound(kind: NotifyKind, volume: number): Promise<boolean> {
  unlockAudio();
  try {
    await context?.resume();
  } catch {
    return false;
  }
  return playSound(kind, volume);
}
