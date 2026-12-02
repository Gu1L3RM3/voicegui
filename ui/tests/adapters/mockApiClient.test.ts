import { describe, expect, it } from "vitest";
import { MockApiClient, type MockOptions } from "../../src/adapters/mock/mockApiClient";

function setup(options: MockOptions = {}) {
  let time = 1_000_000;
  const api = new MockApiClient({ now: () => time, latencyMs: 0, ...options });
  return { api, advance: (ms: number) => (time += ms) };
}

const twoChunks = `${"A long sentence that fills a whole part on its own. ".repeat(4)}And one more at the end.`;

describe("MockApiClient: generation", () => {
  it("goes through loading the model, generating part by part and assembling, with real peaks", async () => {
    const { api, advance } = setup();
    const [voice] = await api.listVoices();
    const before = (await api.listGenerations()).length;
    const first = await api.createGeneration({ voice_id: voice!.id, text: twoChunks, language: "pt" });
    expect(first.state).toBe("queued");

    const seen: string[] = [];
    let job = first;
    for (let i = 0; i < 200 && job.state !== "done"; i++) {
      advance(200);
      job = await api.getJob(first.id);
      expect(job.peaks).toHaveLength(job.progress.done * 40);
      seen.push(`${job.phase}:${job.progress.done}/${job.progress.total}`);
    }

    expect(job.state).toBe("done");
    expect(seen.some((s) => s.startsWith("loading_model"))).toBe(true);
    expect(seen).toContain("generating:1/2");
    expect(seen).toContain("assembling:2/2");
    const generation = await api.getGeneration(job.generation_id!);
    expect(generation).toMatchObject({ voice_id: voice!.id, voice_name: voice!.name, text: twoChunks.trim() });
    expect(generation.peaks).toHaveLength(400);
    expect(await api.listGenerations()).toHaveLength(before + 1);
    expect((await api.listGenerations())[0]!.id).toBe(generation.id);
    expect((await api.diagnostics()).engine_state).toBe("ready");
  });

  it("refuses a second generation while another runs, and cancels", async () => {
    const { api, advance } = setup();
    const [voice] = await api.listVoices();
    const request = { voice_id: voice!.id, text: "Oi.", language: "pt" as const };
    const job = await api.createGeneration(request);
    await expect(api.createGeneration(request)).rejects.toMatchObject({ code: "engine_busy", status: 409 });
    await expect(api.cancelJob(job.id)).resolves.toMatchObject({ state: "cancelled" });
    advance(60_000);
    await expect(api.getJob(job.id)).resolves.toMatchObject({ state: "cancelled", generation_id: null });
    await expect(api.createGeneration(request)).resolves.toMatchObject({ state: "queued" });
  });

  it("validates like the engine", async () => {
    const { api } = setup();
    const [voice] = await api.listVoices();
    await expect(api.createGeneration({ voice_id: voice!.id, text: "  ", language: "pt" })).rejects.toMatchObject({
      code: "empty_text",
    });
    await expect(api.createGeneration({ voice_id: "nada", text: "oi", language: "pt" })).rejects.toMatchObject({
      code: "voice_not_found",
    });
    await expect(api.getJob("nada")).rejects.toMatchObject({ code: "job_not_found" });
  });
});

describe("MockApiClient: voices and speech", () => {
  it("creates a voice only with consent and lists the newest first", async () => {
    const { api } = setup();
    const source = await api.uploadSource(new File(["x"], "ana.mp3"));
    const request = {
      source_id: source.id,
      segment: source.suggested,
      name: "Ana",
      language: "pt" as const,
      transcript: "Hello",
      consent: false,
    };
    await expect(api.createVoice(request)).rejects.toMatchObject({ code: "consent_required" });
    const voice = await api.createVoice({ ...request, consent: true });
    expect(voice).toMatchObject({ name: "Ana", source_filename: "ana.mp3" });
    expect((await api.listVoices())[0]!.id).toBe(voice.id);
  });

  it("refuses an unknown format", async () => {
    const { api } = setup();
    await expect(api.uploadSource(new File(["x"], "notas.txt"))).rejects.toMatchObject({ code: "unsupported_format" });
    await expect(api.importVoice(new File(["x"], "voice.zip"))).rejects.toMatchObject({ code: "invalid_package" });
  });

  it("imports with a name that does not repeat", async () => {
    const { api } = setup({ empty: true });
    await expect(api.importVoice(new File(["x"], "Bia.voicegui"))).resolves.toMatchObject({ name: "Bia" });
    await expect(api.importVoice(new File(["x"], "Bia.voicegui"))).resolves.toMatchObject({ name: "Bia (2)" });
  });

  it("deleting a voice keeps the speech generated with it", async () => {
    const { api } = setup();
    const generations = await api.listGenerations();
    await api.deleteVoice(generations[0]!.voice_id);
    expect(await api.listGenerations()).toHaveLength(generations.length);
  });

  it("renames and deletes speech, updating disk usage", async () => {
    const { api } = setup();
    const [voice] = await api.listVoices();
    await expect(api.renameVoice(voice!.id, " Novo ")).resolves.toMatchObject({ name: "Novo" });
    const before = (await api.storage()).generations_bytes;
    await api.deleteGeneration((await api.listGenerations())[0]!.id);
    expect((await api.storage()).generations_bytes).toBeLessThan(before);
  });

  it("starts empty when asked", async () => {
    const { api } = setup({ empty: true });
    expect(await api.listVoices()).toEqual([]);
    expect(await api.listGenerations()).toEqual([]);
  });
});

describe("MockApiClient: recording", () => {
  it("measures time and levels, and becomes a source when stopped", async () => {
    const { api, advance } = setup();
    await expect(api.stopRecording()).rejects.toMatchObject({ code: "not_recording" });
    await api.startRecording(null);
    await expect(api.startRecording(null)).rejects.toMatchObject({ code: "already_recording" });
    advance(5_000);
    const status = await api.recordingStatus();
    expect(status).toMatchObject({ recording: true, elapsed_s: 5, max_seconds: 60 });
    expect(status.rms_dbfs).toBeGreaterThan(-60);
    await expect(api.stopRecording()).resolves.toMatchObject({ duration_s: 5 });
  });

  it("stops by itself at 60 s and still delivers the recording", async () => {
    const { api, advance } = setup();
    await api.startRecording(null);
    advance(75_000);
    await expect(api.recordingStatus()).resolves.toMatchObject({ recording: false, elapsed_s: 60 });
    await expect(api.stopRecording()).resolves.toMatchObject({ duration_s: 60 });
  });

  it("refuses a recording that is too short and allows discarding it", async () => {
    const { api, advance } = setup();
    await api.startRecording(null);
    advance(1_000);
    await expect(api.stopRecording()).rejects.toMatchObject({ code: "audio_too_short" });
    await api.startRecording(null);
    await expect(api.cancelRecording()).resolves.toMatchObject({ recording: false });
  });
});
