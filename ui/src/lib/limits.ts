/** Mirror of engine/src/voicegui/domain/models.py. The engine does the real validation. */
export const MIN_REFERENCE_S = 3;
export const MAX_REFERENCE_S = 30;
export const MAX_RECORDING_S = 60;
export const MAX_TEXT_CHARS = 10_000;
export const MAX_NAME_CHARS = 60;
export const MAX_UPLOAD_BYTES = 500 * 1024 * 1024;
export const MIN_SPEED = 0.75;
export const MAX_SPEED = 1.5;
export const SPEED_STEP = 0.05;
export const PEAK_BUCKETS = 400;
export const PEAK_BUCKETS_PER_CHUNK = 40;
