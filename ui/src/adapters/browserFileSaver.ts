import type { FileSaver, SaveOutcome, SaveRequest } from "../ports/fileSaver";

/** In the browser there is no path to give the engine: download the file through the URL with the token. */
export class BrowserFileSaver implements FileSaver {
  async save(request: SaveRequest): Promise<SaveOutcome> {
    const link = document.createElement("a");
    link.href = request.downloadUrl();
    link.download = request.suggestedName;
    document.body.append(link);
    link.click();
    link.remove();
    return { kind: "downloading", fileName: request.suggestedName };
  }
}
