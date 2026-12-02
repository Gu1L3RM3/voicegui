import type { Segment } from "../ports/apiClient";
import { MAX_REFERENCE_S, MIN_REFERENCE_S } from "./limits";

const round = (value: number) => Math.round(value * 100) / 100;
const clamp = (value: number, min: number, max: number) => Math.min(Math.max(value, min), max);

const segment = (start: number, end: number): Segment => ({ start_s: round(start), end_s: round(end) });

export function moveStart(current: Segment, start: number, duration: number): Segment {
  const end = Math.min(current.end_s, duration);
  return segment(clamp(start, Math.max(0, end - MAX_REFERENCE_S), end - MIN_REFERENCE_S), end);
}

export function moveEnd(current: Segment, end: number, duration: number): Segment {
  const start = current.start_s;
  return segment(start, clamp(end, start + MIN_REFERENCE_S, Math.min(duration, start + MAX_REFERENCE_S)));
}

export function shiftSegment(current: Segment, delta: number, duration: number): Segment {
  const length = current.end_s - current.start_s;
  const start = clamp(current.start_s + delta, 0, Math.max(0, duration - length));
  return segment(start, start + length);
}

/** Fits any segment (the engine's suggestion) into the rules and the audio duration. */
export function fitSegment(wanted: Segment, duration: number): Segment {
  const length = clamp(wanted.end_s - wanted.start_s, MIN_REFERENCE_S, Math.min(MAX_REFERENCE_S, duration));
  const start = clamp(wanted.start_s, 0, Math.max(0, duration - length));
  return segment(start, start + length);
}
