import { screen, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { FAILING_CHECKS } from "../../src/adapters/mock/mockData";
import { mockApi, renderStudio } from "../helpers";

const panel = () => screen.queryByRole("dialog", { name: "Is this computer ready?" });

describe("diagnostics", () => {
  it("shows up the first time and does not come back if nothing changed", async () => {
    const first = await renderStudio({ firstRun: true });
    expect(panel()).toBeInTheDocument();
    expect(panel()).toHaveTextContent("All good");
    await first.user.click(screen.getByRole("button", { name: "Get started" }));
    expect(panel()).not.toBeInTheDocument();
    first.unmount();
    await renderStudio({ firstRun: true });
    expect(panel()).not.toBeInTheDocument();
  });

  it("shows up when something fails, with what to do", async () => {
    const { user } = await renderStudio({ api: mockApi({ checks: FAILING_CHECKS }) });
    const dialog = within(panel()!);
    expect(dialog.getByText("2 items need attention.")).toBeInTheDocument();
    const model = within(dialog.getByRole("listitem", { name: "Voice model: has a problem" }));
    expect(model.getByText("Qwen/Qwen3-TTS-12Hz-0.6B-Base was not found.")).toBeInTheDocument();
    expect(model.getByText("Run the installation again (make setup).")).toBeInTheDocument();
    await user.keyboard("{Escape}");
    expect(panel()).not.toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /2 items to fix/ }));
    expect(panel()).toBeInTheDocument();
  });

  it("checks again", async () => {
    const api = mockApi({ checks: FAILING_CHECKS });
    const { user } = await renderStudio({ api });
    const fresh = await mockApi().diagnostics();
    vi.spyOn(api, "diagnostics").mockResolvedValue(fresh);
    await user.click(screen.getByRole("button", { name: "Check again" }));
    expect(await screen.findByText("All good. You can create voices and generate speech.")).toBeInTheDocument();
  });

  it("shows the model state", async () => {
    await renderStudio();
    expect(screen.getByRole("button", { name: /Model at rest/ })).toBeInTheDocument();
  });

  it("says when the engine is in demo mode", async () => {
    await renderStudio({ firstRun: true });
    expect(panel()).toHaveTextContent("The engine is in demo mode");
  });
});
