import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { describe, expect, it, vi } from "vitest";
import { ApiError } from "../../src/ports/errors";
import { ConfirmDialog } from "../../src/ui/ConfirmDialog";
import { Dialog } from "../../src/ui/Dialog";
import { Menu } from "../../src/ui/Menu";

function Opener() {
  const [open, setOpen] = useState(false);
  return (
    <>
      <button onClick={() => setOpen(true)}>open</button>
      {open && (
        <Dialog title="Rename voice" onClose={() => setOpen(false)}>
          <input aria-label="Name" />
          <button>Save</button>
        </Dialog>
      )}
    </>
  );
}

describe("Dialog", () => {
  it("moves focus inside, traps Tab, closes on Esc and gives focus back", async () => {
    const user = userEvent.setup();
    render(<Opener />);
    const opener = screen.getByRole("button", { name: "open" });
    await user.click(opener);
    expect(screen.getByRole("dialog", { name: "Rename voice" })).toHaveAttribute("aria-modal", "true");
    const input = screen.getByRole("textbox", { name: "Name" });
    expect(input).toHaveFocus();
    await user.tab();
    await user.tab();
    expect(input).toHaveFocus();
    await user.tab({ shift: true });
    expect(screen.getByRole("button", { name: "Save" })).toHaveFocus();
    await user.keyboard("{Escape}");
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(opener).toHaveFocus();
  });

  it("closes on Esc even if a native select gives focus back to the page", async () => {
    const user = userEvent.setup();
    render(<Opener />);
    await user.click(screen.getByRole("button", { name: "open" }));
    (document.activeElement as HTMLElement).blur();
    await user.keyboard("{Escape}");
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });
});

describe("ConfirmDialog", () => {
  const setup = (onConfirm: () => Promise<void>) => {
    const onClose = vi.fn();
    render(
      <ConfirmDialog title="Delete the voice Narrator?" confirmLabel="Delete voice" onConfirm={onConfirm} onClose={onClose}>
        Generated speech stays in the history.
      </ConfirmDialog>,
    );
    return { onClose, user: userEvent.setup() };
  };

  it("starts with focus on Cancel, so Enter deletes nothing", async () => {
    const confirm = vi.fn(async () => {});
    const { onClose, user } = setup(confirm);
    expect(screen.getByRole("button", { name: "Cancel" })).toHaveFocus();
    await user.keyboard("{Enter}");
    expect(confirm).not.toHaveBeenCalled();
    expect(onClose).toHaveBeenCalled();
  });

  it("confirms only once and closes", async () => {
    let release = () => {};
    const confirm = vi.fn(() => new Promise<void>((resolve) => (release = resolve)));
    const { onClose, user } = setup(confirm);
    const button = screen.getByRole("button", { name: "Delete voice" });
    await user.click(button);
    expect(button).toBeDisabled();
    expect(onClose).not.toHaveBeenCalled();
    release();
    await vi.waitFor(() => expect(onClose).toHaveBeenCalled());
    expect(confirm).toHaveBeenCalledTimes(1);
  });

  it("shows the engine message and stays open if it fails", async () => {
    const { onClose, user } = setup(() => Promise.reject(new ApiError("voice_not_found", "This voice no longer exists.")));
    await user.click(screen.getByRole("button", { name: "Delete voice" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("This voice no longer exists.");
    expect(onClose).not.toHaveBeenCalled();
  });
});

describe("Menu", () => {
  const pick = vi.fn();
  const view = () =>
    render(
      <>
        <Menu label="More options" trigger="…" items={[{ label: "Rename", onSelect: pick }]} />
        <p>fora</p>
      </>,
    );

  it("opens, picks an item and closes", async () => {
    const user = userEvent.setup();
    view();
    const trigger = screen.getByRole("button", { name: "More options" });
    expect(trigger).toHaveAttribute("aria-expanded", "false");
    await user.click(trigger);
    expect(screen.getByRole("button", { name: "Rename" })).toHaveFocus();
    await user.click(screen.getByRole("button", { name: "Rename" }));
    expect(pick).toHaveBeenCalled();
    expect(screen.queryByRole("button", { name: "Rename" })).not.toBeInTheDocument();
  });

  it("closes on Esc giving focus back, and on an outside click", async () => {
    const user = userEvent.setup();
    view();
    const trigger = screen.getByRole("button", { name: "More options" });
    await user.click(trigger);
    await user.keyboard("{Escape}");
    expect(trigger).toHaveFocus();
    expect(screen.queryByRole("button", { name: "Rename" })).not.toBeInTheDocument();
    await user.click(trigger);
    await user.click(screen.getByText("fora"));
    expect(screen.queryByRole("button", { name: "Rename" })).not.toBeInTheDocument();
  });
});
