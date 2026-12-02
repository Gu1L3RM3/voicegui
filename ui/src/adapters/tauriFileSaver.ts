import { save, type SaveDialogOptions } from "@tauri-apps/plugin-dialog";
import type { FileSaver, SaveOutcome, SaveRequest } from "../ports/fileSaver";

type SaveDialog = (options: SaveDialogOptions) => Promise<string | null>;

/** A native dialog picks the path; the engine writes the file. */
export class TauriFileSaver implements FileSaver {
  constructor(private readonly dialog: SaveDialog = save) {}

  async save(request: SaveRequest): Promise<SaveOutcome> {
    const chosen = await this.dialog({
      defaultPath: request.suggestedName,
      filters: [{ name: request.description, extensions: [request.extension] }],
    });
    if (!chosen) return { kind: "cancelled" };
    const suffix = `.${request.extension}`;
    const destination = chosen.toLowerCase().endsWith(suffix) ? chosen : `${chosen}${suffix}`;
    return { kind: "saved", path: await request.writeTo(destination) };
  }
}
