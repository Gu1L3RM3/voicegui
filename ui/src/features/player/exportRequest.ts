import { messages } from "../../i18n/locale";
import { fileName } from "../../lib/fileName";
import type { ExportFormat, Generation, GenerationsApi } from "../../ports/apiClient";
import type { SaveRequest } from "../../ports/fileSaver";

export interface FormatOption {
  format: ExportFormat;
  label: string;
}

/** The hint of each format is in the messages (`export.<format>`). */
export const EXPORT_FORMATS: FormatOption[] = [
  { format: "wav", label: "WAV" },
  { format: "mp3", label: "MP3" },
  { format: "flac", label: "FLAC" },
  { format: "ogg", label: "OGG (Opus)" },
  { format: "m4a", label: "M4A (AAC)" },
];

export function exportRequest(
  api: GenerationsApi,
  generation: Generation,
  { format, label }: FormatOption,
  speed: number,
): SaveRequest {
  return {
    suggestedName: fileName(generation.text, format),
    extension: format,
    description: messages().export.audio(label),
    writeTo: (destination) => api.exportGeneration(generation.id, { destination, format, speed }),
    downloadUrl: () => api.generationDownloadUrl(generation.id, format, speed),
  };
}
