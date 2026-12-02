export interface SaveRequest {
  suggestedName: string;
  extension: string;
  /** File type name in the dialog, e.g. "MP3 audio". */
  description: string;
  /** Asks the engine to write to the chosen path; returns the final path. */
  writeTo(destination: string): Promise<string>;
  /** URL (with token) for when the browser does the saving. */
  downloadUrl(): string;
}

export type SaveOutcome =
  | { kind: "saved"; path: string }
  | { kind: "downloading"; fileName: string }
  | { kind: "cancelled" };

export interface FileSaver {
  save(request: SaveRequest): Promise<SaveOutcome>;
}
