import { act, fireEvent, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ApiError } from "../../src/ports/errors";
import { audio, dock, historyNav, mockApi, renderStudio, voicesNav } from "../helpers";

const textbox = () => screen.findByRole("textbox", { name: "Text to speak" });
const speak = () => screen.getByRole("button", { name: /^Speak/ });
const type = (element: HTMLElement, value: string) => fireEvent.change(element, { target: { value } });
const tick = (ms = 500) => act(() => vi.advanceTimersByTimeAsync(ms));

afterEach(() => void vi.useRealTimers());

/** Studio already loaded, with the clock controlled by the test. */
async function studio(api = mockApi()) {
  const view = await renderStudio({ api });
  const input = await textbox();
  vi.useFakeTimers();
  return { ...view, input };
}

async function runJob() {
  for (let i = 0; i < 40 && screen.queryByRole("button", { name: "Cancel generation" }); i++) await tick();
}

describe("speak", () => {
  it("counts the characters and enables Speak only with valid text", async () => {
    await renderStudio();
    const input = await textbox();
    expect(speak()).toBeDisabled();
    type(input, "Hello, you");
    expect(screen.getByText("10 of 10,000")).toBeInTheDocument();
    expect(speak()).toBeEnabled();
    type(input, "a".repeat(10_001));
    expect(speak()).toBeDisabled();
    expect(screen.getByText(/Over the limit by 1 character/)).toBeInTheDocument();
  });

  it("keeps the draft between sessions", async () => {
    const first = await renderStudio();
    type(await textbox(), "still writing");
    first.unmount();
    await renderStudio();
    expect(await textbox()).toHaveValue("still writing");
  });

  it("generates with Ctrl+Enter, shows real progress, plays and keeps it in the history", async () => {
    const { api, input } = await studio();
    const create = vi.spyOn(api, "createGeneration");
    type(input, `${"A long sentence that fills a whole part on its own. ".repeat(4)}The end.`);
    fireEvent.keyDown(input, { key: "Enter", ctrlKey: true });
    await tick(0);
    expect(create).toHaveBeenCalledWith({
      voice_id: "a1narrator",
      language: "en",
      text: expect.stringContaining("The end."),
    });
    expect(screen.queryByRole("button", { name: /^Speak/ })).not.toBeInTheDocument();
    expect(screen.getAllByText("Preparing the speech…").length).toBeGreaterThan(0);

    await tick(1000);
    expect(screen.getAllByText("Loading the voice model…").length).toBeGreaterThan(0);
    await tick(3000);
    expect(screen.getAllByText("Generating part 2 of 2").length).toBeGreaterThan(0);
    expect(screen.getByRole("progressbar")).toHaveAttribute("aria-valuenow", "1");
    expect(screen.getByTestId("wave-clone")).toHaveAttribute("data-prontas", "70");

    await runJob();
    expect(speak()).toBeEnabled();
    expect(screen.queryByRole("progressbar")).not.toBeInTheDocument();
    const [newest] = await api.listGenerations();
    expect(historyNav().getByRole("button", { name: /A long sentence/ })).toHaveAttribute("aria-current", "true");
    expect(audio("clone").getAttribute("src")).toBe(api.generationAudioUrl(newest!.id, 1));
    expect(audio("clone").play).toHaveBeenCalled();
  });

  it("does not start a second generation with the same shortcut", async () => {
    const { api, input } = await studio();
    const create = vi.spyOn(api, "createGeneration");
    type(input, "Oi.");
    fireEvent.keyDown(input, { key: "Enter", ctrlKey: true });
    fireEvent.keyDown(input, { key: "Enter", ctrlKey: true });
    await tick(0);
    fireEvent.keyDown(input, { key: "Enter", metaKey: true });
    expect(create).toHaveBeenCalledTimes(1);
  });

  it("cancels the generation", async () => {
    const { api, input } = await studio();
    const cancel = vi.spyOn(api, "cancelJob");
    type(input, "Oi.");
    fireEvent.click(speak());
    await tick(600);
    fireEvent.click(screen.getByRole("button", { name: "Cancel generation" }));
    await tick(600);
    expect(cancel).toHaveBeenCalled();
    expect(screen.getByText("Generation cancelled.")).toBeInTheDocument();
    expect(speak()).toBeEnabled();
  });

  it("cancels even if the request had not come back yet", async () => {
    const { api, input } = await studio(mockApi({ latencyMs: 100 }));
    const cancel = vi.spyOn(api, "cancelJob");
    await tick(2000);
    type(input, "Oi.");
    fireEvent.click(speak());
    fireEvent.click(screen.getByRole("button", { name: "Cancel generation" }));
    await tick(1000);
    expect(cancel).toHaveBeenCalledTimes(1);
    expect(screen.getByText("Generation cancelled.")).toBeInTheDocument();
  });

  it("shows the engine error when generation fails and offers the diagnostics", async () => {
    const { api, input } = await studio();
    vi.spyOn(api, "getJob").mockImplementation(async (id) => ({
      id,
      state: "failed",
      phase: null,
      progress: { done: 0, total: 1 },
      peaks: [],
      generation_id: null,
      created_at: new Date().toISOString(),
      error: { code: "out_of_memory", message: "The graphics card ran out of memory." },
    }));
    type(input, "Oi.");
    fireEvent.click(speak());
    await tick(600);
    expect(screen.getByRole("alert")).toHaveTextContent("The graphics card ran out of memory.");
    expect(screen.getByRole("button", { name: "See diagnostics" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Try again" })).toBeInTheDocument();
    expect(input).toHaveValue("Oi.");
  });

  it("shows the error when the request is refused", async () => {
    const { api, input } = await studio();
    vi.spyOn(api, "createGeneration").mockRejectedValue(
      new ApiError("engine_busy", "Speech is already being generated. Wait or cancel it."),
    );
    type(input, "Oi.");
    fireEvent.click(speak());
    await tick(0);
    expect(screen.getByRole("alert")).toHaveTextContent("Speech is already being generated.");
  });

  it("tolerates passing polling failures and gives up if the engine is gone", async () => {
    const { api, input } = await studio();
    const poll = vi.spyOn(api, "getJob").mockRejectedValueOnce(new ApiError("unreachable", "The engine did not answer."));
    type(input, "Oi.");
    fireEvent.click(speak());
    await tick(1200);
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
    poll.mockRejectedValue(new ApiError("unreachable", "The engine did not answer."));
    await tick(5000);
    expect(screen.getByRole("alert")).toHaveTextContent("The engine did not answer.");
  });

  it("stops polling when the screen goes away", async () => {
    const view = await studio();
    const poll = vi.spyOn(view.api, "getJob");
    type(view.input, "Oi.");
    fireEvent.click(speak());
    await tick(600);
    view.unmount();
    const calls = poll.mock.calls.length;
    await tick(5000);
    expect(poll).toHaveBeenCalledTimes(calls);
  });

  it("uses the chosen language", async () => {
    const { api, input } = await studio();
    const create = vi.spyOn(api, "createGeneration");
    fireEvent.change(screen.getByRole("combobox", { name: "Language" }), { target: { value: "es" } });
    type(input, "Hola.");
    fireEvent.click(speak());
    expect(create).toHaveBeenCalledWith(expect.objectContaining({ language: "es" }));
  });

  it("generates the same speech again with another seed", async () => {
    const { api } = await studio();
    const create = vi.spyOn(api, "createGeneration");
    fireEvent.click(historyNav().getByRole("button", { name: /Don't forget/ }));
    fireEvent.click(dock().getByRole("button", { name: "Generate again" }));
    await tick(0);
    const request = create.mock.calls[0]![0];
    expect(request).toMatchObject({ voice_id: "a1narrator", text: expect.stringContaining("Don't forget") });
    expect(request.seed).toEqual(expect.any(Number));
    expect(request.seed).not.toBe(4021 + 95);
  });

  it("does not offer to generate again if the voice was deleted", async () => {
    const api = mockApi();
    await api.deleteVoice("b2host");
    await studio(api);
    fireEvent.click(historyNav().getByRole("button", { name: /Once upon a time/ }));
    expect(dock().getByRole("button", { name: "Generate again" })).toBeDisabled();
    expect(voicesNav().queryByRole("button", { name: /Podcast Host/ })).not.toBeInTheDocument();
  });
});
