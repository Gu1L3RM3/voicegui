import { PEAK_BUCKETS_PER_CHUNK } from "./limits";

const unit = (value: number) => Math.min(1, Math.max(0, value));

/** Spreads the peaks over `count` bars, keeping the largest value of each bucket. */
export function resamplePeaks(peaks: readonly number[], count: number): number[] {
  if (peaks.length === 0) return [];
  return Array.from({ length: count }, (_, i) => {
    const from = Math.floor((i * peaks.length) / count);
    const to = Math.max(from + 1, Math.floor(((i + 1) * peaks.length) / count));
    let max = 0;
    for (let j = from; j < to; j++) max = Math.max(max, unit(peaks[j]!));
    return max;
  });
}

export interface ChunkBars {
  /** One entry per bar; `null` while the part is not done. */
  values: (number | null)[];
  /** Index of the first bar of each part, except the first one. */
  boundaries: number[];
}

/** Spreads a job's peaks over the full width, reserving equal room for each part. */
export function chunkBars(
  peaks: readonly number[],
  progress: { done: number; total: number },
  count: number,
): ChunkBars {
  const values: (number | null)[] = Array.from({ length: count }, () => null);
  const boundaries: number[] = [];
  const { total } = progress;
  const ready = Math.min(progress.done, Math.floor(peaks.length / PEAK_BUCKETS_PER_CHUNK));
  for (let chunk = 0; chunk < total; chunk++) {
    const from = Math.floor((chunk * count) / total);
    const to = Math.floor(((chunk + 1) * count) / total);
    if (chunk > 0) boundaries.push(from);
    if (chunk >= ready) continue;
    const slice = peaks.slice(chunk * PEAK_BUCKETS_PER_CHUNK, (chunk + 1) * PEAK_BUCKETS_PER_CHUNK);
    resamplePeaks(slice, to - from).forEach((value, i) => (values[from + i] = value));
  }
  return { values, boundaries };
}
