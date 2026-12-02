import type {
  ApiClient,
  Check,
  ErrorCode,
  ExportFormat,
  ExportRequest,
  Generation,
  Job,
  JobPhase,
  Language,
  NewGeneration,
  NewVoice,
  RecordingStatus,
  Segment,
  Source,
  Voice,
} from "../../ports/apiClient";
import { ApiError } from "../../ports/errors";
import {
  MAX_NAME_CHARS,
  MAX_RECORDING_S,
  MAX_REFERENCE_S,
  MAX_TEXT_CHARS,
  MIN_REFERENCE_S,
  PEAK_BUCKETS,
  PEAK_BUCKETS_PER_CHUNK,
} from "../../lib/limits";
import { textLength } from "../../lib/text";
import { speechPeaks, toneUrl } from "./mockAudio";
import { getLocale } from "../../i18n/locale";
import { DEVICES, LANGUAGES, LANGUAGES_PT, OK_CHECKS, TRANSCRIPT_PT, TRANSCRIPTS, seedGenerations, seedVoices } from "./mockData";

export interface MockOptions {
  now?: () => number;
  latencyMs?: number;
  empty?: boolean;
  checks?: Check[];
  queueMs?: number;
  loadModelMs?: number;
  chunkMs?: number;
  assembleMs?: number;
}

const ERRORS = {
  unsupported_format: [422, "Unrecognized format. Use WAV, MP3, M4A, OGG, Opus, FLAC, WebM, AIFF, WMA, MP4 or MKV."],
  audio_too_short: [422, "The audio is too short. At least 3 seconds of speech are needed."],
  segment_invalid: [422, "Choose a segment between 3 and 30 seconds within the audio."],
  invalid_name: [422, "Use a name with 1 to 60 characters."],
  empty_text: [422, "Type the text the voice will say."],
  text_too_long: [422, "The text is over 10,000 characters. Split it into smaller parts."],
  empty_transcript: [422, "Write what is said in the chosen segment."],
  consent_required: [422, "Confirm that you are authorized to use this voice."],
  invalid_package: [422, "This file is not a valid VoiceGui voice package."],
  source_not_found: [404, "The uploaded audio is no longer available. Upload it again."],
  voice_not_found: [404, "This voice no longer exists."],
  generation_not_found: [404, "This audio no longer exists."],
  job_not_found: [404, "This generation no longer exists."],
  engine_busy: [409, "Speech is already being generated. Wait or cancel it."],
  already_recording: [409, "A recording is already in progress."],
  not_recording: [409, "No recording is in progress."],
} satisfies Partial<Record<ErrorCode, [number, string]>>;

function fail(code: keyof typeof ERRORS): never {
  const [status, message] = ERRORS[code] as [number, string];
  throw new ApiError(code, message, status);
}

const AUDIO_EXTENSIONS = /\.(wav|mp3|m4a|ogg|opus|flac|webm|aiff?|wma|mp4|mkv)$/i;
const BYTES_PER_SECOND = 96_000;

interface RunningJob {
  job: Job;
  request: NewGeneration & { text: string };
  voice: Voice;
  chunks: number[][];
  startedAt: number;
  loadMs: number;
}

/** Fake in-memory engine, with the same timings and rules as the real one. */
export class MockApiClient implements ApiClient {
  private readonly now: () => number;
  private readonly options: Required<Omit<MockOptions, "now" | "empty" | "checks">>;
  private readonly checks: Check[];
  private voices: Voice[];
  private generations: Generation[];
  private readonly sources = new Map<string, Source>();
  private readonly jobs = new Map<string, RunningJob>();
  private readonly audio = new Map<string, string>();
  private recordingSince: number | null = null;
  private modelLoaded = false;
  private counter = 0;

  constructor(options: MockOptions = {}) {
    this.now = options.now ?? (() => Date.now());
    this.options = {
      latencyMs: options.latencyMs ?? 120,
      queueMs: options.queueMs ?? 250,
      loadModelMs: options.loadModelMs ?? 2200,
      chunkMs: options.chunkMs ?? 1100,
      assembleMs: options.assembleMs ?? 600,
    };
    this.checks = options.checks ?? OK_CHECKS;
    this.voices = options.empty ? [] : seedVoices(this.now());
    this.generations = options.empty ? [] : seedGenerations(this.now());
  }

  diagnostics = () =>
    this.reply(() => {
      const active = this.activeJob();
      const phase = active?.job.phase;
      const engine_state = active
        ? phase === "loading_model"
          ? ("loading" as const)
          : ("busy" as const)
        : this.modelLoaded
          ? ("ready" as const)
          : ("unloaded" as const);
      return { checks: this.checks, engine_state, fake: true };
    });
  languages = () => this.reply(() => (getLocale() === "pt" ? LANGUAGES_PT : LANGUAGES));
  storage = () =>
    this.reply(() => {
      const bytes = (items: { duration_s: number }[]) =>
        Math.round(items.reduce((sum, item) => sum + item.duration_s * BYTES_PER_SECOND, 0));
      return {
        path: "/home/you/.local/share/voicegui/data",
        voices_bytes: bytes(this.voices),
        generations_bytes: bytes(this.generations),
      };
    });

  // ── sources ───────────────────────────────────────────────

  uploadSource = (file: File) =>
    this.reply(() => {
      if (!AUDIO_EXTENSIONS.test(file.name)) fail("unsupported_format");
      return this.addSource(file.name, 48.3, { start_s: 12.6, end_s: 24.6 });
    }, 5);
  deleteSource = (id: string) =>
    this.reply(() => {
      if (!this.sources.delete(id)) fail("source_not_found");
    });
  sourceAudioUrl = (id: string) => {
    const source = this.sources.get(id);
    return this.tone(`source-${id}`, source?.peaks ?? [], source?.duration_s ?? 1, 190);
  };
  transcribe = (id: string, segment: Segment, language: Language) =>
    this.reply(() => {
      this.source(id);
      this.assertSegment(segment);
      if (language === "pt") return TRANSCRIPT_PT;
      return TRANSCRIPTS[Math.floor(segment.start_s / 4) % TRANSCRIPTS.length]!;
    }, 8);

  // ── recording ─────────────────────────────────────────────

  recordingDevices = () => this.reply(() => DEVICES);
  recordingStatus = () => this.reply(() => this.currentRecording(), 0);
  startRecording = (_deviceId: string | null) =>
    this.reply(() => {
      if (this.recordingSince !== null) fail("already_recording");
      this.recordingSince = this.now();
      return this.currentRecording();
    });
  stopRecording = () =>
    this.reply(() => {
      if (this.recordingSince === null) fail("not_recording");
      const duration = this.elapsed();
      this.recordingSince = null;
      if (duration < MIN_REFERENCE_S) fail("audio_too_short");
      return this.addSource("recording.wav", duration, { start_s: 0, end_s: Math.min(duration, 12) });
    });
  cancelRecording = () =>
    this.reply(() => {
      this.recordingSince = null;
      return this.currentRecording();
    });

  // ── voices ────────────────────────────────────────────────

  listVoices = () => this.reply(() => [...this.voices]);
  createVoice = (request: NewVoice) =>
    this.reply(() => {
      if (!request.consent) fail("consent_required");
      const source = this.source(request.source_id);
      this.assertSegment(request.segment);
      if (!request.transcript.trim()) fail("empty_transcript");
      return this.addVoice({
        name: this.validName(request.name),
        language: request.language,
        transcript: request.transcript.trim(),
        duration_s: request.segment.end_s - request.segment.start_s,
        source_filename: source.filename,
      });
    }, 4);
  importVoice = (file: File) =>
    this.reply(() => {
      if (!file.name.endsWith(".voicegui")) fail("invalid_package");
      const base = file.name.replace(/\.voicegui$/, "").slice(0, MAX_NAME_CHARS) || "Imported voice";
      let name = base;
      for (let n = 2; this.voices.some((v) => v.name === name); n++) name = `${base} (${n})`;
      return this.addVoice({
        name,
        language: "pt",
        transcript: TRANSCRIPTS[0]!,
        duration_s: 11.2,
        source_filename: file.name,
      });
    });
  renameVoice = (id: string, name: string) =>
    this.reply(() => {
      const renamed = { ...this.voice(id), name: this.validName(name) };
      this.voices = this.voices.map((v) => (v.id === id ? renamed : v));
      return renamed;
    });
  deleteVoice = (id: string) =>
    this.reply(() => {
      this.voice(id);
      this.voices = this.voices.filter((v) => v.id !== id);
    });
  voiceAudioUrl = (id: string) => {
    const voice = this.voices.find((v) => v.id === id);
    return this.tone(`voice-${id}`, voice?.peaks ?? [], voice?.duration_s ?? 1, 170);
  };
  voicePackageUrl = (id: string) => `mock:package/${id}`;
  saveVoicePackage = (id: string, destination: string) =>
    this.reply(() => {
      this.voice(id);
      return destination;
    });

  // ── generation ────────────────────────────────────────────

  createGeneration = (request: NewGeneration) =>
    this.reply(() => {
      if (this.activeJob()) fail("engine_busy");
      const voice = this.voice(request.voice_id);
      const text = request.text.trim();
      if (!text) fail("empty_text");
      if (textLength(text) > MAX_TEXT_CHARS) fail("text_too_long");
      const id = this.nextId("j");
      const job: Job = {
        id,
        state: "queued",
        phase: null,
        progress: { done: 0, total: 0 },
        peaks: [],
        generation_id: null,
        error: null,
        created_at: new Date(this.now()).toISOString(),
      };
      const count = Math.max(1, Math.ceil(text.length / 180));
      this.jobs.set(id, {
        job,
        request: { ...request, text },
        voice,
        chunks: Array.from({ length: count }, (_, i) => speechPeaks(`${id}-${i}-${text}`, PEAK_BUCKETS_PER_CHUNK)),
        startedAt: this.now(),
        loadMs: this.modelLoaded ? 0 : this.options.loadModelMs,
      });
      return { ...job };
    });
  getJob = (id: string) => this.reply(() => ({ ...this.advance(this.running(id)) }), 0);
  cancelJob = (id: string) =>
    this.reply(() => {
      const running = this.running(id);
      const job = this.advance(running);
      if (job.state === "queued" || job.state === "running") {
        running.job = { ...job, state: "cancelled", phase: null };
      }
      return { ...running.job };
    });
  listGenerations = () =>
    this.reply(() => {
      this.activeJob();
      return [...this.generations];
    });
  getGeneration = (id: string) => this.reply(() => this.generation(id));
  deleteGeneration = (id: string) =>
    this.reply(() => {
      this.generation(id);
      this.generations = this.generations.filter((g) => g.id !== id);
    });
  generationAudioUrl = (id: string, speed: number) => {
    const generation = this.generations.find((g) => g.id === id);
    return this.tone(
      `generation-${id}-${speed}`,
      generation?.peaks ?? [],
      (generation?.duration_s ?? 1) / speed,
      230,
    );
  };
  generationDownloadUrl = (id: string, format: ExportFormat, speed: number) =>
    `mock:download/${id}.${format}?speed=${speed}`;
  exportGeneration = (id: string, request: ExportRequest) =>
    this.reply(() => {
      this.generation(id);
      return request.destination;
    }, 4);

  // ── internals ─────────────────────────────────────────────

  private async reply<T>(work: () => T, weight = 1): Promise<T> {
    const wait = this.options.latencyMs * weight;
    if (wait > 0) await new Promise((resolve) => setTimeout(resolve, wait));
    return work();
  }

  private nextId(prefix: string): string {
    return `${prefix}${(this.now() % 1_000_000).toString(36)}${(this.counter++).toString(36)}`;
  }

  private tone(key: string, peaks: readonly number[], seconds: number, pitch: number): string {
    let url = this.audio.get(key);
    if (!url) {
      url = toneUrl(peaks, seconds, pitch, `mock:audio/${key}`);
      this.audio.set(key, url);
    }
    return url;
  }

  private addSource(filename: string, duration_s: number, suggested: Segment): Source {
    const id = this.nextId("s");
    const source = { id, filename, duration_s, suggested, peaks: speechPeaks(`${filename}${id}`, PEAK_BUCKETS) };
    this.sources.set(id, source);
    return source;
  }

  private addVoice(data: Omit<Voice, "id" | "created_at" | "peaks">): Voice {
    const id = this.nextId("v");
    const voice = { ...data, id, created_at: new Date(this.now()).toISOString(), peaks: speechPeaks(id, PEAK_BUCKETS) };
    this.voices = [voice, ...this.voices];
    return voice;
  }

  private source(id: string): Source {
    return this.sources.get(id) ?? fail("source_not_found");
  }

  private voice(id: string): Voice {
    return this.voices.find((v) => v.id === id) ?? fail("voice_not_found");
  }

  private generation(id: string): Generation {
    return this.generations.find((g) => g.id === id) ?? fail("generation_not_found");
  }

  private running(id: string): RunningJob {
    return this.jobs.get(id) ?? fail("job_not_found");
  }

  private validName(name: string): string {
    const trimmed = name.trim();
    if (!trimmed || trimmed.length > MAX_NAME_CHARS) fail("invalid_name");
    return trimmed;
  }

  private assertSegment({ start_s, end_s }: Segment): void {
    const length = end_s - start_s;
    if (start_s < 0 || length < MIN_REFERENCE_S - 1e-6 || length > MAX_REFERENCE_S + 1e-6) fail("segment_invalid");
  }

  private elapsed(): number {
    return Math.min(MAX_RECORDING_S, (this.now() - this.recordingSince!) / 1000);
  }

  private currentRecording(): RecordingStatus {
    const idle = { recording: false, max_seconds: MAX_RECORDING_S, rms_dbfs: -120, peak_dbfs: -120, warning: null };
    if (this.recordingSince === null) return { ...idle, elapsed_s: 0 };
    const t = this.elapsed();
    if (t >= MAX_RECORDING_S) return { ...idle, elapsed_s: t };
    // A quiet start and an occasional clip, so the warnings show up in the demo.
    const silent = t < 0.8;
    const clipping = t % 9 > 7.2 && t % 9 < 8.1;
    const rms = silent ? -62 : clipping ? -6 : -24 + 9 * Math.sin(t * 7.3) * Math.sin(t * 2.1);
    return {
      recording: true,
      elapsed_s: t,
      max_seconds: MAX_RECORDING_S,
      rms_dbfs: rms,
      peak_dbfs: silent ? -55 : clipping ? 0 : Math.min(-1, rms + 10),
      warning: silent ? "silent" : clipping ? "clipping" : null,
    };
  }

  /** Advances the job by the elapsed time and returns the current snapshot. */
  private advance(running: RunningJob): Job {
    const { job, chunks, loadMs } = running;
    if (job.state === "done" || job.state === "cancelled" || job.state === "failed") return job;
    const { queueMs, chunkMs, assembleMs } = this.options;
    let t = this.now() - running.startedAt - queueMs;
    if (t < 0) return job;
    const total = chunks.length;
    let phase: JobPhase = "loading_model";
    let done = 0;
    if (t >= loadMs) {
      this.modelLoaded = true;
      t -= loadMs;
      done = Math.min(total, Math.floor(t / chunkMs));
      phase = done < total ? "generating" : "assembling";
      if (t >= total * chunkMs + assembleMs) {
        const generation = this.finish(running);
        running.job = {
          ...job,
          state: "done",
          phase: null,
          progress: { done: total, total },
          peaks: chunks.flat(),
          generation_id: generation.id,
        };
        return running.job;
      }
    }
    running.job = {
      ...job,
      state: "running",
      phase,
      progress: { done, total },
      peaks: chunks.slice(0, done).flat(),
    };
    return running.job;
  }

  private finish({ request, voice, chunks }: RunningJob): Generation {
    const peaks = chunks.flat();
    const generation: Generation = {
      id: this.nextId("g"),
      voice_id: voice.id,
      voice_name: voice.name,
      text: request.text,
      language: request.language ?? "pt",
      seed: request.seed ?? Math.floor((this.now() * 7919) % 2147483647),
      duration_s: Math.max(1.2, Math.round(request.text.length * 0.7) / 10),
      created_at: new Date(this.now()).toISOString(),
      peaks: Array.from({ length: PEAK_BUCKETS }, (_, i) => peaks[Math.floor((i * peaks.length) / PEAK_BUCKETS)]!),
    };
    this.generations = [generation, ...this.generations];
    return generation;
  }

  private activeJob(): RunningJob | undefined {
    return [...this.jobs.values()].find((running) => {
      const { state } = this.advance(running);
      return state === "queued" || state === "running";
    });
  }
}
