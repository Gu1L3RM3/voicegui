import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { vi } from "vitest";
import { MockApiClient, type MockOptions } from "../src/adapters/mock/mockApiClient";
import { ServicesProvider } from "../src/app/services";
import { Studio } from "../src/features/studio/Studio";
import type { FileSaver, SaveRequest } from "../src/ports/fileSaver";

export function fakeFiles() {
  return {
    save: vi.fn<FileSaver["save"]>(async (request: SaveRequest) => ({
      kind: "saved" as const,
      path: await request.writeTo(`/home/alex/${request.suggestedName}`),
    })),
  };
}

export const mockApi = (options: MockOptions = {}) => new MockApiClient({ latencyMs: 0, ...options });

/** Mounts the studio with the fake engine. The diagnostics were already seen, unless asked otherwise. */
export async function renderStudio({ api = mockApi(), files = fakeFiles(), firstRun = false } = {}) {
  if (!firstRun && localStorage.getItem("voicegui.diagnostics") === null) {
    localStorage.setItem("voicegui.diagnostics", JSON.stringify(""));
  }
  const diagnostics = await api.diagnostics();
  const view = render(
    <ServicesProvider services={{ api, files }}>
      <Studio initialDiagnostics={diagnostics} />
    </ServicesProvider>,
  );
  return { api, files, user: userEvent.setup(), ...view };
}

export const voicesNav = () => within(screen.getByRole("navigation", { name: "Voices" }));
export const historyNav = () => within(screen.getByRole("navigation", { name: "History" }));
export const dock = () => within(screen.getByRole("region", { name: "Player" }));
export const audio = (name: "original" | "clone") =>
  document.querySelector<HTMLAudioElement>(`audio[data-track="${name}"]`)!;
