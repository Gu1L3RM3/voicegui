import { afterEach, describe, expect, it, vi } from "vitest";
import { BrowserFileSaver } from "../../src/adapters/browserFileSaver";
import { TauriFileSaver } from "../../src/adapters/tauriFileSaver";
import { fileName } from "../../src/lib/fileName";
import type { SaveRequest } from "../../src/ports/fileSaver";

const request = (over: Partial<SaveRequest> = {}): SaveRequest => ({
  suggestedName: "bom dia.mp3",
  extension: "mp3",
  description: "MP3 audio",
  writeTo: vi.fn(async (destination: string) => destination),
  downloadUrl: () => "http://engine/download?token=t",
  ...over,
});

describe("TauriFileSaver", () => {
  it("asks where to save and sends the path to the engine", async () => {
    const dialog = vi.fn(async () => "/home/a/Music/hi.mp3");
    const req = request();
    await expect(new TauriFileSaver(dialog).save(req)).resolves.toEqual({
      kind: "saved",
      path: "/home/a/Music/hi.mp3",
    });
    expect(dialog).toHaveBeenCalledWith({
      defaultPath: "bom dia.mp3",
      filters: [{ name: "MP3 audio", extensions: ["mp3"] }],
    });
    expect(req.writeTo).toHaveBeenCalledWith("/home/a/Music/hi.mp3");
  });

  it("adds the extension when the dialog returns a name without it", async () => {
    const req = request();
    await new TauriFileSaver(async () => "/tmp/oi").save(req);
    expect(req.writeTo).toHaveBeenCalledWith("/tmp/oi.mp3");
  });

  it("does not call the engine if the person gives up", async () => {
    const req = request();
    await expect(new TauriFileSaver(async () => null).save(req)).resolves.toEqual({ kind: "cancelled" });
    expect(req.writeTo).not.toHaveBeenCalled();
  });

  it("passes the engine error along", async () => {
    const req = request({ writeTo: () => Promise.reject(new Error("disco cheio")) });
    await expect(new TauriFileSaver(async () => "/tmp/a.mp3").save(req)).rejects.toThrow("disco cheio");
  });
});

describe("BrowserFileSaver", () => {
  afterEach(() => vi.restoreAllMocks());

  it("downloads through the URL with the token, without asking the engine to write", async () => {
    const clicked: { href: string; download: string }[] = [];
    vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function (this: HTMLAnchorElement) {
      clicked.push({ href: this.href, download: this.download });
    });
    const req = request();
    await expect(new BrowserFileSaver().save(req)).resolves.toEqual({ kind: "downloading", fileName: "bom dia.mp3" });
    expect(clicked).toEqual([{ href: "http://engine/download?token=t", download: "bom dia.mp3" }]);
    expect(document.querySelector("a")).toBeNull();
    expect(req.writeTo).not.toHaveBeenCalled();
  });
});

describe("fileName", () => {
  it("turns a text into a safe file name", () => {
    expect(fileName('Bom dia: "pessoal" / tudo?', "wav")).toBe("Bom dia pessoal tudo.wav");
    expect(fileName("..", "mp3")).toBe("voicegui.mp3");
    expect(fileName("a".repeat(100), "ogg")).toBe(`${"a".repeat(48)}.ogg`);
  });
});
