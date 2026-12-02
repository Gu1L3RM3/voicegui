/** Synthetic sounds and peaks for the demo mode. Nothing here reaches the real engine. */

function random(seed: string): () => number {
  let state = 2166136261;
  for (const char of seed) state = Math.imul(state ^ char.codePointAt(0)!, 16777619);
  return () => {
    state = Math.imul(state ^ (state >>> 15), 2246822507);
    state = Math.imul(state ^ (state >>> 13), 3266489909);
    return ((state ^= state >>> 16) >>> 0) / 4294967296;
  };
}

/** A speech-like envelope: syllables, stresses and pauses between sentences. */
export function speechPeaks(seed: string, count: number): number[] {
  const next = random(seed);
  const peaks: number[] = [];
  let loudness = 0.55;
  let pause = 0;
  let syllable = 0;
  let width = 6;
  for (let i = 0; i < count; i++) {
    if (pause > 0) {
      pause--;
      peaks.push(0.02 + next() * 0.04);
      continue;
    }
    if (syllable >= width) {
      syllable = 0;
      width = 4 + Math.floor(next() * 8);
      loudness = 0.3 + next() * 0.68;
      if (next() < 0.09) pause = 5 + Math.floor(next() * 12);
    }
    const shape = Math.sin(Math.PI * ((syllable++ + 0.5) / width));
    peaks.push(Math.min(1, 0.08 + loudness * shape * (0.75 + next() * 0.35)));
  }
  return peaks;
}

const SAMPLE_RATE = 8000;

/** A short WAV whose volume follows the peaks, so the player has something to play. */
export function toneUrl(peaks: readonly number[], seconds: number, pitch: number, fallback: string): string {
  if (typeof URL.createObjectURL !== "function") return fallback;
  const samples = Math.max(1, Math.round(seconds * SAMPLE_RATE));
  const view = new DataView(new ArrayBuffer(44 + samples * 2));
  const ascii = (offset: number, text: string) =>
    [...text].forEach((c, i) => view.setUint8(offset + i, c.charCodeAt(0)));
  ascii(0, "RIFF");
  view.setUint32(4, 36 + samples * 2, true);
  ascii(8, "WAVEfmt ");
  view.setUint32(16, 16, true);
  view.setUint16(20, 1, true);
  view.setUint16(22, 1, true);
  view.setUint32(24, SAMPLE_RATE, true);
  view.setUint32(28, SAMPLE_RATE * 2, true);
  view.setUint16(32, 2, true);
  view.setUint16(34, 16, true);
  ascii(36, "data");
  view.setUint32(40, samples * 2, true);
  let phase = 0;
  for (let i = 0; i < samples; i++) {
    const level = peaks[Math.floor((i * peaks.length) / samples)] ?? 0;
    phase += (2 * Math.PI * pitch * (1 + 0.06 * Math.sin(i / 900))) / SAMPLE_RATE;
    const tone = Math.sin(phase) + 0.35 * Math.sin(2 * phase) + 0.15 * Math.sin(3 * phase);
    view.setInt16(44 + i * 2, tone * level * 6000, true);
  }
  return URL.createObjectURL(new Blob([view.buffer], { type: "audio/wav" }));
}
