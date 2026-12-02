import type { Check, Generation, InputDevice, LanguageOption, Voice } from "../../ports/apiClient";
import { PEAK_BUCKETS } from "../../lib/limits";
import { speechPeaks } from "./mockAudio";

export const LANGUAGES: LanguageOption[] = [
  { code: "en", label: "English" },
  { code: "pt", label: "Portuguese" },
  { code: "es", label: "Spanish" },
  { code: "fr", label: "French" },
  { code: "de", label: "German" },
  { code: "it", label: "Italian" },
  { code: "ja", label: "Japanese" },
  { code: "ko", label: "Korean" },
  { code: "zh", label: "Chinese" },
  { code: "ru", label: "Russian" },
];

/** What the engine answers when the interface is in Portuguese. */
export const LANGUAGES_PT: LanguageOption[] = [
  { code: "en", label: "Inglês" },
  { code: "pt", label: "Português" },
  { code: "es", label: "Espanhol" },
  { code: "fr", label: "Francês" },
  { code: "de", label: "Alemão" },
  { code: "it", label: "Italiano" },
  { code: "ja", label: "Japonês" },
  { code: "ko", label: "Coreano" },
  { code: "zh", label: "Chinês" },
  { code: "ru", label: "Russo" },
];

export const DEVICES: InputDevice[] = [
  { id: "usb-mic", name: "USB microphone", is_default: true },
  { id: "built-in", name: "Built-in microphone", is_default: false },
  { id: "headset", name: "Headset microphone", is_default: false },
];

export const OK_CHECKS: Check[] = [
  { id: "gpu", label: "NVIDIA graphics card", ok: true, detail: "NVIDIA GeForce RTX 3060: 10820 MiB free of 12288 MiB.", fix: null },
  { id: "voice_model", label: "Voice model", ok: true, detail: "Qwen/Qwen3-TTS-12Hz-0.6B-Base installed.", fix: null },
  { id: "worker", label: "Voice engine", ok: true, detail: "Voice engine environment installed.", fix: null },
  { id: "ffmpeg", label: "ffmpeg", ok: true, detail: "ffmpeg and ffprobe installed.", fix: null },
  { id: "microphone", label: "Microphone", ok: true, detail: "Default microphone: USB microphone.", fix: null },
  { id: "transcription", label: "Automatic transcription", ok: true, detail: "Transcription model installed.", fix: null },
];

export const FAILING_CHECKS: Check[] = [
  OK_CHECKS[0]!,
  {
    id: "voice_model",
    label: "Voice model",
    ok: false,
    detail: "Qwen/Qwen3-TTS-12Hz-0.6B-Base was not found.",
    fix: "Run the installation again (make setup).",
  },
  OK_CHECKS[2]!,
  OK_CHECKS[3]!,
  OK_CHECKS[4]!,
  {
    id: "transcription",
    label: "Automatic transcription",
    ok: false,
    detail: "The transcription model was not downloaded. You can type the text by hand.",
    fix: "Run: python -m voicegui.adapters.transcribe.download (or make setup).",
  },
];

export const TRANSCRIPTS = [
  "When the rain stops, the whole street smells of wet earth, and you feel like going for a slow walk around the block.",
  "This morning I woke up early, made a strong coffee and sat on the porch watching the birds in the old maple tree.",
  "We agreed to meet at the square, right by the bandstand, a little before the bell rings at noon.",
];
export const TRANSCRIPT_PT =
  "Quando a chuva passa, a rua fica com aquele cheiro bom de terra molhada, e dá vontade de sair caminhando devagar.";

const voice = (id: string, name: string, duration_s: number, daysAgo: number, now: number, source: string): Voice => ({
  id,
  name,
  language: "en",
  transcript: TRANSCRIPTS[daysAgo % TRANSCRIPTS.length]!,
  duration_s,
  created_at: new Date(now - daysAgo * 86_400_000).toISOString(),
  source_filename: source,
  peaks: speechPeaks(id, PEAK_BUCKETS),
});

/** Demo voices. Generic names on purpose: the screenshots in the README come from here. */
export function seedVoices(now: number): Voice[] {
  return [
    voice("a1narrator", "Narrator", 12.4, 1, now, "narration-sample.mp3"),
    voice("b2host", "Podcast Host", 18.7, 6, now, "episode-intro.ogg"),
    voice("c3mine", "My Voice", 14.2, 12, now, "recording.wav"),
  ];
}

export function seedGenerations(now: number): Generation[] {
  const make = (
    id: string,
    voiceId: string,
    voiceName: string,
    minutesAgo: number,
    duration_s: number,
    text: string,
  ): Generation => ({
    id,
    voice_id: voiceId,
    voice_name: voiceName,
    text,
    language: "en",
    seed: 4021 + minutesAgo,
    duration_s,
    created_at: new Date(now - minutesAgo * 60_000).toISOString(),
    peaks: speechPeaks(`${id}-${text.length}`, PEAK_BUCKETS),
  });
  return [
    make("g1", "a1narrator", "Narrator", 6, 9.8, "Good morning, everyone! Today's episode is about small-town street markets and the people who make them happen."),
    make("g2", "a1narrator", "Narrator", 95, 4.1, "Don't forget to water the plants on the balcony before you leave."),
    make("g3", "b2host", "Podcast Host", 60 * 26, 15.3, "Once upon a time there was a boy who kept the sound of the rain inside a little matchbox."),
    make("g4", "c3mine", "My Voice", 60 * 24 * 9, 6.6, "Hi, you've reached my voicemail. Leave a message and I'll get back to you as soon as I can."),
  ];
}
