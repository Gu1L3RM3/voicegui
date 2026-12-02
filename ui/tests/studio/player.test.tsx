import { act, fireEvent, screen, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { ApiError } from "../../src/ports/errors";
import { audio, dock, fakeFiles, historyNav, mockApi, renderStudio, voicesNav } from "../helpers";

async function withGeneration(options: Parameters<typeof renderStudio>[0] = {}) {
  const view = await renderStudio(options);
  await view.user.click(await screen.findByRole("button", { name: /Good morning, everyone/ }));
  return view;
}

const position = () => dock().getByRole("slider", { name: "Position in the speech" });

describe("player", () => {
  it("with no speech selected, shows the original voice and where the clone will appear", async () => {
    await renderStudio();
    await screen.findByRole("heading", { level: 1, name: /Narrator/ });
    expect(dock().getByText("The cloned speech of Narrator shows up here.")).toBeInTheDocument();
    expect(dock().getByRole("button", { name: "Play the clone" })).toBeDisabled();
  });

  it("plays and pauses the selected speech", async () => {
    const { user, api } = await withGeneration();
    expect(audio("clone").getAttribute("src")).toBe(api.generationAudioUrl("g1", 1));
    await user.click(dock().getByRole("button", { name: "Play the clone" }));
    expect(audio("clone").play).toHaveBeenCalled();
    await user.click(dock().getByRole("button", { name: "Pause the clone" }));
    expect(dock().getByRole("button", { name: "Play the clone" })).toBeInTheDocument();
  });

  it("plays one audio at a time", async () => {
    const { user } = await withGeneration();
    await user.click(dock().getByRole("button", { name: "Play the clone" }));
    await user.click(dock().getByRole("button", { name: "Play the original voice" }));
    expect(dock().getByRole("button", { name: "Play the clone" })).toBeInTheDocument();
    expect(dock().getByRole("button", { name: "Pause the original voice" })).toBeInTheDocument();
  });

  it("navigates the waveform", async () => {
    const { user } = await withGeneration();
    expect(position()).toHaveAttribute("aria-valuetext", "0:00 of 0:09");
    position().focus();
    await user.keyboard("{ArrowRight}");
    expect(audio("clone").currentTime).toBe(5);
    expect(position()).toHaveAttribute("aria-valuetext", "0:05 of 0:09");
  });

  it("follows the position while playing and goes back to the start at the end", async () => {
    await withGeneration();
    audio("clone").currentTime = 3;
    fireEvent.timeUpdate(audio("clone"));
    expect(position()).toHaveAttribute("aria-valuenow", "3");
    act(() => void audio("clone").dispatchEvent(new Event("ended")));
    expect(position()).toHaveAttribute("aria-valuenow", "0");
  });

  it("applies the speed to the preview and the duration", async () => {
    const { api } = await withGeneration();
    fireEvent.change(screen.getByRole("slider", { name: "Speed" }), { target: { value: "1.5" } });
    expect(screen.getByRole("slider", { name: "Speed" })).toHaveAttribute("aria-valuetext", "1.5×");
    await vi.waitFor(() => expect(audio("clone").getAttribute("src")).toBe(api.generationAudioUrl("g1", 1.5)));
    expect(position()).toHaveAttribute("aria-valuetext", "0:00 of 0:06");
  });

  it("goes back to normal speed with one click", async () => {
    const { user } = await withGeneration();
    fireEvent.change(screen.getByRole("slider", { name: "Speed" }), { target: { value: "0.8" } });
    await user.click(screen.getByRole("button", { name: "Back to normal speed" }));
    expect(screen.getByRole("slider", { name: "Speed" })).toHaveValue("1");
  });

  it.each([
    ["WAV", "wav"],
    ["MP3", "mp3"],
    ["FLAC", "flac"],
    ["OGG", "ogg"],
    ["M4A", "m4a"],
  ])("exports as %s at the current speed", async (label, format) => {
    const { user, api, files } = await withGeneration();
    const save = vi.spyOn(api, "exportGeneration");
    fireEvent.change(screen.getByRole("slider", { name: "Speed" }), { target: { value: "1.25" } });
    await user.click(dock().getByRole("button", { name: "Export" }));
    expect(dock().getByText("At 1.25× speed.")).toBeInTheDocument();
    await user.click(dock().getByRole("button", { name: new RegExp(`^${label}`) }));
    const request = files.save.mock.calls[0]![0];
    expect(request.extension).toBe(format);
    expect(request.suggestedName).toMatch(new RegExp(`^Good morning.*\\.${format}$`));
    expect(request.downloadUrl()).toBe(api.generationDownloadUrl("g1", format as "wav", 1.25));
    expect(await screen.findByText(new RegExp(`^Saved to /home/alex/Good morning.*${format}$`))).toBeInTheDocument();
    expect(save).toHaveBeenCalledWith("g1", expect.objectContaining({ format, speed: 1.25 }));
  });

  it("says nothing if the person gives up saving", async () => {
    const files = fakeFiles();
    files.save.mockResolvedValue({ kind: "cancelled" });
    const { user } = await withGeneration({ files });
    await user.click(dock().getByRole("button", { name: "Export" }));
    await user.click(dock().getByRole("button", { name: /^MP3/ }));
    expect(screen.queryByText(/Saved to/)).not.toBeInTheDocument();
  });

  it("shows the export error", async () => {
    const api = mockApi();
    api.exportGeneration = () => Promise.reject(new ApiError("export_failed", "Could not save the file."));
    const { user } = await withGeneration({ api });
    await user.click(dock().getByRole("button", { name: "Export" }));
    await user.click(dock().getByRole("button", { name: /^MP3/ }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Could not save the file.");
  });

  it("switching voice removes the speech of another voice from the screen", async () => {
    const { user } = await withGeneration();
    await user.click(voicesNav().getByRole("button", { name: /My Voice/ }));
    expect(dock().getByText("The cloned speech of My Voice shows up here.")).toBeInTheDocument();
  });

  it("selecting a speech selects its voice", async () => {
    const { user } = await withGeneration();
    await user.click(historyNav().getByRole("button", { name: /Once upon a time/ }));
    expect(screen.getByRole("heading", { level: 1, name: "Speak as Podcast Host" })).toBeInTheDocument();
  });
});

describe("history", () => {
  it("shows disk usage", async () => {
    await renderStudio();
    expect(await screen.findByText("Speech: 3 MB")).toBeInTheDocument();
    expect(screen.getByText("Voices: 4 MB")).toBeInTheDocument();
  });

  it("with no speech, says what will show up", async () => {
    await renderStudio({ api: mockApi({ empty: true }) });
    expect(await screen.findByText("The speech you generate shows up here.")).toBeInTheDocument();
  });

  it("deletes a speech after confirming", async () => {
    const { user, api } = await withGeneration();
    await user.click(dock().getByRole("button", { name: "Delete speech" }));
    await user.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Delete speech" }));
    expect(historyNav().queryByRole("button", { name: /Good morning/ })).not.toBeInTheDocument();
    expect(dock().queryByRole("slider")).not.toBeInTheDocument();
    expect((await api.listGenerations()).map((g) => g.id)).not.toContain("g1");
  });

  it("reuses the text of a speech", async () => {
    const { user } = await withGeneration();
    await user.click(dock().getByRole("button", { name: "Use this text" }));
    expect(screen.getByRole<HTMLTextAreaElement>("textbox", { name: "Text to speak" }).value).toContain("Good morning");
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });

  it("asks before discarding a different draft", async () => {
    const { user } = await withGeneration();
    const input = screen.getByRole("textbox", { name: "Text to speak" });
    await user.type(input, "meu rascunho");
    await user.click(dock().getByRole("button", { name: "Use this text" }));
    await user.click(screen.getByRole("button", { name: "Cancel" }));
    expect(input).toHaveValue("meu rascunho");
    await user.click(dock().getByRole("button", { name: "Use this text" }));
    await user.click(screen.getByRole("button", { name: "Replace text" }));
    expect((input as HTMLTextAreaElement).value).toContain("Good morning");
  });
});
