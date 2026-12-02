import { describe, expect, it } from "vitest";
import { fitSegment, moveEnd, moveStart, shiftSegment } from "../../src/lib/segment";

const base = { start_s: 10, end_s: 20 };

describe("reference segment choice", () => {
  it("moves the start without making the segment shorter than 3 s", () => {
    expect(moveStart(base, 19, 60)).toEqual({ start_s: 17, end_s: 20 });
  });

  it("moves the start without making the segment longer than 30 s or leaving the audio", () => {
    expect(moveStart({ start_s: 40, end_s: 50 }, 0, 60)).toEqual({ start_s: 20, end_s: 50 });
    expect(moveStart(base, -5, 60)).toEqual({ start_s: 0, end_s: 20 });
  });

  it("moves the end respecting 3 s, 30 s and the duration", () => {
    expect(moveEnd(base, 11, 60)).toEqual({ start_s: 10, end_s: 13 });
    expect(moveEnd(base, 55, 60)).toEqual({ start_s: 10, end_s: 40 });
    expect(moveEnd(base, 55, 25)).toEqual({ start_s: 10, end_s: 25 });
  });

  it("shifts the whole segment keeping its length", () => {
    expect(shiftSegment(base, 5, 60)).toEqual({ start_s: 15, end_s: 25 });
    expect(shiftSegment(base, -50, 60)).toEqual({ start_s: 0, end_s: 10 });
    expect(shiftSegment(base, 100, 60)).toEqual({ start_s: 50, end_s: 60 });
  });

  it("fits a suggestion within the rules", () => {
    expect(fitSegment({ start_s: -1, end_s: 100 }, 80)).toEqual({ start_s: 0, end_s: 30 });
    expect(fitSegment({ start_s: 5, end_s: 6 }, 7)).toEqual({ start_s: 4, end_s: 7 });
    expect(fitSegment({ start_s: 0, end_s: 3.4 }, 3.4)).toEqual({ start_s: 0, end_s: 3.4 });
  });

  it("does not accumulate floating point error in 0.1 s steps", () => {
    let segment = base;
    for (let i = 0; i < 3; i++) segment = moveStart(segment, segment.start_s + 0.1, 60);
    expect(segment.start_s).toBe(10.3);
  });
});
