import { describe, expect, it } from "vitest";
import { chunkBars, resamplePeaks } from "../../src/lib/peaks";

describe("waveform", () => {
  it("reduces the peaks keeping the largest of each bucket", () => {
    expect(resamplePeaks([0.1, 0.9, 0.2, 0.3], 2)).toEqual([0.9, 0.3]);
  });

  it("repeats values when there are fewer peaks than bars", () => {
    expect(resamplePeaks([0.5, 1], 4)).toEqual([0.5, 0.5, 1, 1]);
  });

  it("keeps values between 0 and 1 and accepts an empty list", () => {
    expect(resamplePeaks([-1, 3], 2)).toEqual([0, 1]);
    expect(resamplePeaks([], 3)).toEqual([]);
  });

  it("fills only the part of the parts already done", () => {
    const peaks = [...Array(40).fill(0.8), ...Array(40).fill(0.4)];
    const bars = chunkBars(peaks, { done: 2, total: 4 }, 8);
    expect(bars.values).toEqual([0.8, 0.8, 0.4, 0.4, null, null, null, null]);
    expect(bars.boundaries).toEqual([2, 4, 6]);
  });

  it("stays all pending while the number of parts is unknown", () => {
    expect(chunkBars([], { done: 0, total: 0 }, 3).values).toEqual([null, null, null]);
  });

  it("does not show as done a part whose peaks have not arrived", () => {
    const bars = chunkBars(Array(40).fill(0.5), { done: 2, total: 2 }, 4);
    expect(bars.values).toEqual([0.5, 0.5, null, null]);
  });
});
