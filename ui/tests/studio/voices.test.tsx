import { fireEvent, screen, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { ApiError } from "../../src/ports/errors";
import { audio, mockApi, renderStudio, voicesNav } from "../helpers";

const heading = (name: string) => screen.findByRole("heading", { level: 1, name: `Speak as ${name}` });

async function openVoiceMenu(user: Awaited<ReturnType<typeof renderStudio>>["user"], item: string) {
  await user.click(screen.getByRole("button", { name: "Voice options" }));
  await user.click(screen.getByRole("button", { name: item }));
}

describe("voices", () => {
  it("lists the voices, selects the first and remembers the choice", async () => {
    const view = await renderStudio();
    await heading("Narrator");
    expect(voicesNav().getByRole("button", { name: /Narrator/ })).toHaveAttribute("aria-current", "true");
    await view.user.click(voicesNav().getByRole("button", { name: /Podcast Host/ }));
    await heading("Podcast Host");
    view.unmount();
    await renderStudio({ api: view.api });
    await heading("Podcast Host");
  });

  it("with no voices, invites to create or import", async () => {
    await renderStudio({ api: mockApi({ empty: true }) });
    expect(await screen.findByRole("heading", { name: "Create your first voice" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Create a voice" })).toBeEnabled();
    expect(screen.getByRole("button", { name: "Import a .voicegui file" })).toBeEnabled();
    expect(screen.queryByRole("textbox")).not.toBeInTheDocument();
  });

  it("plays the reference of the selected voice", async () => {
    const { user, api } = await renderStudio();
    await heading("Narrator");
    await user.click(screen.getByRole("button", { name: "Play the original voice" }));
    const [voice] = await api.listVoices();
    expect(audio("original").getAttribute("src")).toBe(api.voiceAudioUrl(voice!.id));
    expect(audio("original").play).toHaveBeenCalled();
    expect(screen.getByRole("button", { name: "Pause the original voice" })).toBeInTheDocument();
  });

  it("renames the voice", async () => {
    const { user } = await renderStudio();
    await heading("Narrator");
    await openVoiceMenu(user, "Rename");
    const dialog = within(screen.getByRole("dialog", { name: "Rename voice" }));
    const input = dialog.getByRole("textbox", { name: "Voice name" });
    expect(input).toHaveValue("Narrator");
    await user.clear(input);
    expect(dialog.getByRole("button", { name: "Save name" })).toBeDisabled();
    await user.type(input, "Narrator narradora{Enter}");
    await heading("Narrator narradora");
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(voicesNav().getByRole("button", { name: /Narrator narradora/ })).toBeInTheDocument();
  });

  it("deletes only after confirming, inside the app", async () => {
    const confirm = vi.spyOn(window, "confirm");
    const { user, api } = await renderStudio();
    await heading("Narrator");
    const remove = vi.spyOn(api, "deleteVoice");
    await openVoiceMenu(user, "Delete voice");
    expect(screen.getByRole("dialog")).toHaveTextContent("Speech already generated stays in the history.");
    await user.click(screen.getByRole("button", { name: "Cancel" }));
    expect(remove).not.toHaveBeenCalled();
    await openVoiceMenu(user, "Delete voice");
    await user.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Delete voice" }));
    await heading("Podcast Host");
    expect(voicesNav().queryByRole("button", { name: /Narrator/ })).not.toBeInTheDocument();
    expect(confirm).not.toHaveBeenCalled();
  });

  it("exports the voice as .voicegui to the chosen place", async () => {
    const { user, api, files } = await renderStudio();
    await heading("Narrator");
    const save = vi.spyOn(api, "saveVoicePackage");
    await openVoiceMenu(user, "Export voice (.voicegui)");
    expect(files.save).toHaveBeenCalledWith(
      expect.objectContaining({ suggestedName: "Narrator.voicegui", extension: "voicegui" }),
    );
    expect(await screen.findByText("Saved to /home/alex/Narrator.voicegui")).toBeInTheDocument();
    expect(save).toHaveBeenCalledWith("a1narrator", "/home/alex/Narrator.voicegui");
  });

  it("imports a package and selects the voice", async () => {
    const { user } = await renderStudio();
    await heading("Narrator");
    await user.upload(screen.getByLabelText("Voice file to import"), new File(["z"], "Guest Speaker.voicegui"));
    await heading("Guest Speaker");
  });

  it("shows the engine message when the import fails", async () => {
    const api = mockApi();
    api.importVoice = () =>
      Promise.reject(new ApiError("invalid_package", "This file is not a valid VoiceGui voice package."));
    await renderStudio({ api });
    await heading("Narrator");
    fireEvent.change(screen.getByLabelText("Voice file to import"), {
      target: { files: [new File(["z"], "x.voicegui")] },
    });
    expect(await screen.findByRole("alert")).toHaveTextContent("not a valid VoiceGui voice package");
  });

  it("if the list does not load, explains and lets you try again", async () => {
    const api = mockApi();
    vi.spyOn(api, "listVoices").mockRejectedValueOnce(new ApiError("internal", "Something failed inside VoiceGui."));
    const { user } = await renderStudio({ api });
    expect(await screen.findByRole("alert")).toHaveTextContent("Something failed inside VoiceGui.");
    await user.click(screen.getByRole("button", { name: "Try again" }));
    await heading("Narrator");
  });

  it("does not let a file dropped outside the right area open over the app", async () => {
    await renderStudio();
    const event = new Event("drop", { bubbles: true, cancelable: true });
    document.body.dispatchEvent(event);
    expect(event.defaultPrevented).toBe(true);
  });
});
