import { screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { mockApi, renderStudio, voicesNav } from "../helpers";

describe("new voice", () => {
  it("creates a voice from a file in four steps", async () => {
    const { user } = await renderStudio();
    await user.click(await screen.findByRole("button", { name: "New voice" }));
    const dialog = within(screen.getByRole("dialog", { name: "Create a voice" }));

    await user.upload(dialog.getByLabelText("Choose audio file"), new File(["audio"], "bia.mp3"));
    expect(await dialog.findByText("bia.mp3")).toBeInTheDocument();
    await user.click(dialog.getByRole("button", { name: "Use this segment" }));
    expect(await dialog.findByRole("textbox", { name: "Transcript" })).not.toHaveValue("");
    await user.click(dialog.getByRole("button", { name: "Continue" }));
    await user.type(dialog.getByRole("textbox", { name: "Voice name" }), "Bea");
    await user.click(dialog.getByRole("checkbox", { name: /I am authorized/i }));
    await user.click(dialog.getByRole("button", { name: "Save voice" }));

    expect(await screen.findByRole("heading", { name: "Speak as Bea" })).toBeInTheDocument();
    expect(voicesNav().getByRole("button", { name: /Bea/ })).toHaveAttribute("aria-current", "true");
  });

  it("records through the engine and turns the recording into a source", async () => {
    let now = 1_700_000_000_000;
    const { user } = await renderStudio({ api: mockApi({ now: () => now }) });
    await user.click(await screen.findByRole("button", { name: "New voice" }));
    const dialog = within(screen.getByRole("dialog", { name: "Create a voice" }));
    await user.click(await dialog.findByRole("button", { name: "Start recording" }));
    now += 5_000;
    await user.click(dialog.getByRole("button", { name: "Stop recording" }));
    expect(await dialog.findByText("recording.wav")).toBeInTheDocument();
  });
});
