import { fireEvent, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { DualWaveform, type CloneTrack } from "../../src/ui/DualWaveform";

const peaks = Array.from({ length: 400 }, (_, i) => (i % 10) / 10);
const clone = () => screen.getByTestId("wave-clone");
const view = (track: CloneTrack, onSeek = vi.fn()) => {
  render(<DualWaveform original={{ peaks, progress: 0 }} clone={track} onSeek={onSeek} />);
  return onSeek;
};

describe("dual waveform", () => {
  it("with no speech yet, shows only the original and says where the clone will appear", () => {
    view({ kind: "empty", hint: "The cloned speech shows up here." });
    expect(screen.getByText("The cloned speech shows up here.")).toBeInTheDocument();
    expect(screen.queryByRole("slider")).not.toBeInTheDocument();
    expect(screen.getByTestId("wave-original")).toHaveAttribute("data-prontas", "140");
  });

  it("fills the clone half as the parts get ready", () => {
    view({ kind: "generating", peaks: Array(80).fill(0.5), progress: { done: 2, total: 4 } });
    const bar = screen.getByRole("progressbar", { name: "Generating speech" });
    expect(bar).toHaveAttribute("aria-valuenow", "2");
    expect(bar).toHaveAttribute("aria-valuemax", "4");
    expect(clone()).toHaveAttribute("data-prontas", "70");
  });

  it("before the parts are known, progress is indeterminate", () => {
    view({ kind: "generating", peaks: [], progress: { done: 0, total: 0 } });
    expect(screen.getByRole("progressbar")).not.toHaveAttribute("aria-valuenow");
    expect(clone()).toHaveAttribute("data-prontas", "0");
  });

  it("navigates the speech with the keyboard", async () => {
    const user = userEvent.setup();
    const onSeek = view({ kind: "ready", peaks, duration: 40, position: 10 });
    const slider = screen.getByRole("slider", { name: "Position in the speech" });
    expect(slider).toHaveAttribute("aria-valuetext", "0:10 of 0:40");
    slider.focus();
    await user.keyboard("{ArrowRight}");
    expect(onSeek).toHaveBeenLastCalledWith(15);
    await user.keyboard("{ArrowLeft}");
    expect(onSeek).toHaveBeenLastCalledWith(5);
    await user.keyboard("{End}");
    expect(onSeek).toHaveBeenLastCalledWith(40);
    await user.keyboard("{Home}");
    expect(onSeek).toHaveBeenLastCalledWith(0);
  });

  it("navigates by clicking the waveform", () => {
    const onSeek = view({ kind: "ready", peaks, duration: 40, position: 0 });
    const slider = screen.getByRole("slider");
    slider.getBoundingClientRect = () => ({ left: 100, width: 400 }) as DOMRect;
    fireEvent.pointerDown(slider, { clientX: 200, button: 0, pointerId: 1 });
    expect(onSeek).toHaveBeenCalledWith(10);
  });
});
