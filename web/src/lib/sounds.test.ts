import { describe, expect, it } from "vitest";
import { gainOf, LEVEL_DB, playSound, previewSound, SOUND_OF, TONES, toneSamples } from "./sounds";

const rmsDb = (samples: Float32Array) =>
  20 * Math.log10(Math.sqrt(samples.reduce((sum, x) => sum + x * x, 0) / samples.length));
const peak = (samples: Float32Array) => samples.reduce((top, x) => Math.max(top, Math.abs(x)), 0);

describe("the made sounds", () => {
  it.each(Object.entries(TONES))("%s starts and ends at silence, with headroom, at the shared loudness", (_, tone) => {
    const samples = toneSamples(tone);
    expect(samples.length).toBe(Math.round(tone[0] * 48000));
    expect(Math.abs(samples[0]!)).toBe(0);
    expect(Math.abs(samples.at(-1)!)).toBe(0);
    expect(peak(samples)).toBeLessThanOrEqual(0.4701);
    // at the shared level, unless the peak limit holds it a little lower
    const level = rmsDb(samples);
    expect(level).toBeLessThanOrEqual(LEVEL_DB + 0.01);
    expect(level).toBeGreaterThan(LEVEL_DB - 3);
  });

  it("the four made sounds are within 3 dB of each other", () => {
    const levels = Object.values(TONES).map((tone) => rmsDb(toneSamples(tone)));
    expect(Math.max(...levels) - Math.min(...levels)).toBeLessThan(3);
  });

  it("every event has its sound; success is the recording", () => {
    expect(SOUND_OF).toEqual({
      push_received: "P1",
      build_started: "B2",
      build_succeeded: "success",
      build_failed: "E10",
      warning: "W2",
    });
  });

  it("the volume is squared into a gain and kept within 0 to 1", () => {
    expect(gainOf(0)).toBe(0);
    expect(gainOf(50)).toBeCloseTo(0.25);
    expect(gainOf(100)).toBe(1);
    expect(gainOf(150)).toBe(1);
    expect(gainOf(-5)).toBe(0);
  });

  it("is silent, never an error, where sound is not possible (no gesture yet, no Web Audio)", async () => {
    await expect(playSound("build_failed", 70)).resolves.toBe(false);
    await expect(previewSound("build_failed", 70)).resolves.toBe(false);
  });
});
