import { describe, expect, it, vi } from "vitest";
import { HttpApiClient } from "../../src/adapters/httpApiClient";
import { setLocale } from "../../src/i18n/locale";
import { ApiError } from "../../src/ports/errors";

function client(response: () => Response | Promise<Response> = () => Response.json([])) {
  const fetch = vi.fn(async (_url: string | URL | Request, _init?: RequestInit) => response());
  const api = new HttpApiClient({ baseUrl: "http://127.0.0.1:5000/", token: "s3gr3do&=" }, fetch);
  const call = (i = 0) => {
    const [url, init = {}] = fetch.mock.calls[i]!;
    return { url: String(url), init, headers: new Headers(init.headers) };
  };
  return { api, fetch, call };
}

describe("HttpApiClient", () => {
  it("sends the token in the header, not in the URL", async () => {
    const { api, call } = client();
    await api.listVoices();
    expect(call().url).toBe("http://127.0.0.1:5000/api/voices");
    expect(call().headers.get("Authorization")).toBe("Bearer s3gr3do&=");
  });

  it("asks the engine for messages in the interface language", async () => {
    const { api, call } = client();
    await api.listVoices();
    expect(call().headers.get("Accept-Language")).toBe("en-US");
    setLocale("pt");
    await api.listVoices();
    expect(call(1).headers.get("Accept-Language")).toBe("pt-BR");
  });

  it("sends JSON in operations with a body", async () => {
    const { api, call } = client(() => Response.json({ transcript: "oi" }));
    await expect(api.transcribe("abc", { start_s: 1, end_s: 9 }, "pt")).resolves.toBe("oi");
    expect(call().url).toBe("http://127.0.0.1:5000/api/sources/abc/transcribe");
    expect(call().init.method).toBe("POST");
    expect(call().headers.get("Content-Type")).toBe("application/json");
    expect(JSON.parse(call().init.body as string)).toEqual({ segment: { start_s: 1, end_s: 9 }, language: "pt" });
  });

  it("sends files as multipart in the file field, letting the browser set the Content-Type", async () => {
    const { api, call } = client(() => Response.json({}, { status: 201 }));
    await api.uploadSource(new File(["x"], "speech.mp3"));
    const body = call().init.body as FormData;
    expect((body.get("file") as File).name).toBe("speech.mp3");
    expect(call().headers.get("Content-Type")).toBeNull();
    await api.importVoice(new File(["x"], "a.voicegui"));
    expect(call(1).url).toBe("http://127.0.0.1:5000/api/voices/import");
  });

  it("accepts 204 responses without a body", async () => {
    const { api, call } = client(() => new Response(null, { status: 204 }));
    await expect(api.deleteVoice("v1")).resolves.toBeUndefined();
    expect(call().init.method).toBe("DELETE");
  });

  it("returns the saved path on exports", async () => {
    const { api, call } = client(() => Response.json({ path: "/home/x/a.mp3" }));
    await expect(api.exportGeneration("g1", { destination: "/home/x/a.mp3", format: "mp3", speed: 1.25 })).resolves.toBe(
      "/home/x/a.mp3",
    );
    await expect(api.saveVoicePackage("v1", "/tmp/v.voicegui")).resolves.toBe("/home/x/a.mp3");
    expect(JSON.parse(call(1).init.body as string)).toEqual({ destination: "/tmp/v.voicegui" });
  });

  it("passes along the engine error code and message", async () => {
    const { api } = client(() => Response.json({ code: "engine_busy", message: "Speech is already running." }, { status: 409 }));
    const error = await api.createGeneration({ voice_id: "v", text: "oi", language: "pt" }).catch((e) => e);
    expect(error).toBeInstanceOf(ApiError);
    expect(error).toMatchObject({ code: "engine_busy", message: "Speech is already running.", status: 409 });
  });

  it("explains an error response that does not follow the engine format", async () => {
    const { api } = client(() => new Response("<html>", { status: 502 }));
    await expect(api.listVoices()).rejects.toMatchObject({
      code: "internal",
      status: 502,
      message: expect.stringContaining("502"),
    });
  });

  it("explains when the engine does not answer", async () => {
    const { api } = client(() => Promise.reject(new TypeError("Failed to fetch")));
    await expect(api.listVoices()).rejects.toMatchObject({
      code: "unreachable",
      message: expect.stringContaining("engine"),
    });
  });

  it("builds audio and download URLs with the token in the query", () => {
    const { api } = client();
    const token = encodeURIComponent("s3gr3do&=");
    const base = "http://127.0.0.1:5000/api";
    expect(api.sourceAudioUrl("s1")).toBe(`${base}/sources/s1/audio?token=${token}`);
    expect(api.voiceAudioUrl("v1")).toBe(`${base}/voices/v1/audio?token=${token}`);
    expect(api.voicePackageUrl("v1")).toBe(`${base}/voices/v1/package?token=${token}`);
    expect(api.generationAudioUrl("g1", 1.25)).toBe(`${base}/generations/g1/audio?speed=1.25&token=${token}`);
    expect(api.generationDownloadUrl("g1", "ogg", 0.75)).toBe(
      `${base}/generations/g1/download?format=ogg&speed=0.75&token=${token}`,
    );
  });

  it.each([
    ["diagnostics", "GET", "/diagnostics", (a: HttpApiClient) => a.diagnostics()],
    ["languages", "GET", "/languages", (a: HttpApiClient) => a.languages()],
    ["storage", "GET", "/storage", (a: HttpApiClient) => a.storage()],
    ["deleteSource", "DELETE", "/sources/s", (a: HttpApiClient) => a.deleteSource("s")],
    ["recordingDevices", "GET", "/recording/devices", (a: HttpApiClient) => a.recordingDevices()],
    ["recordingStatus", "GET", "/recording", (a: HttpApiClient) => a.recordingStatus()],
    ["startRecording", "POST", "/recording/start", (a: HttpApiClient) => a.startRecording(null)],
    ["stopRecording", "POST", "/recording/stop", (a: HttpApiClient) => a.stopRecording()],
    ["cancelRecording", "POST", "/recording/cancel", (a: HttpApiClient) => a.cancelRecording()],
    ["createVoice", "POST", "/voices", (a: HttpApiClient) => a.createVoice({} as never)],
    ["renameVoice", "PATCH", "/voices/v", (a: HttpApiClient) => a.renameVoice("v", "Ana")],
    ["getJob", "GET", "/jobs/j", (a: HttpApiClient) => a.getJob("j")],
    ["cancelJob", "POST", "/jobs/j/cancel", (a: HttpApiClient) => a.cancelJob("j")],
    ["listGenerations", "GET", "/generations", (a: HttpApiClient) => a.listGenerations()],
    ["getGeneration", "GET", "/generations/g", (a: HttpApiClient) => a.getGeneration("g")],
    ["deleteGeneration", "DELETE", "/generations/g", (a: HttpApiClient) => a.deleteGeneration("g")],
  ])("%s usa %s %s", async (_name, method, path, run) => {
    const { api, call } = client(() => Response.json({}));
    await run(api);
    expect(call().init.method ?? "GET").toBe(method);
    expect(call().url).toBe(`http://127.0.0.1:5000/api${path}`);
  });
});
