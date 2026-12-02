import { act, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { MockApiClient } from "../../src/adapters/mock/mockApiClient";
import { Boot } from "../../src/app/Boot";
import { useServices } from "../../src/app/services";
import type { Connection, EngineConnector, EngineFailure } from "../../src/ports/engineConnector";
import { ApiError } from "../../src/ports/errors";

const connection: Connection = { baseUrl: "http://127.0.0.1:1", token: "t" };

function fakeConnector(over: Partial<EngineConnector> = {}) {
  let exit: (failure: EngineFailure) => void = () => {};
  const unsubscribe = vi.fn();
  const connector: EngineConnector = {
    connect: vi.fn(async () => connection),
    onExit: (listener) => {
      exit = listener;
      return unsubscribe;
    },
    ...over,
  };
  return { connector, unsubscribe, crash: (failure: EngineFailure) => act(() => exit(failure)) };
}

function Probe() {
  const { api } = useServices();
  return <p>studio {api.constructor.name}</p>;
}

const createServices = () => ({
  api: new MockApiClient({ latencyMs: 0 }),
  files: { save: async () => ({ kind: "cancelled" as const }) },
});

const boot = (connector: EngineConnector, create = createServices) =>
  render(
    <Boot connector={connector} createServices={create}>
      {() => <Probe />}
    </Boot>,
  );

describe("boot", () => {
  it("shows it is starting and then opens the studio with the connection", async () => {
    const create = vi.fn(createServices);
    boot(fakeConnector().connector, create);
    expect(screen.getByRole("status")).toHaveTextContent("Starting the voice engine…");
    expect(await screen.findByText("studio MockApiClient")).toBeInTheDocument();
    expect(create).toHaveBeenCalledWith(connection);
  });

  it("shows the start failure with the end of the log and restarts", async () => {
    const restart = vi.fn(async () => connection);
    const { connector } = fakeConnector({
      connect: () => Promise.reject({ message: "The engine took too long.", logTail: "last log line" }),
      restart,
    });
    boot(connector);
    expect(await screen.findByRole("alert")).toHaveTextContent("The engine took too long.");
    expect(screen.getByText("last log line")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Restart the engine" }));
    expect(restart).toHaveBeenCalledTimes(1);
    expect(await screen.findByText("studio MockApiClient")).toBeInTheDocument();
  });

  it("with no way to restart, offers to try again", async () => {
    const connect = vi
      .fn<() => Promise<Connection>>()
      .mockRejectedValueOnce({ message: "Sem token.", logTail: "" })
      .mockResolvedValue(connection);
    boot(fakeConnector({ connect }).connector);
    await userEvent.click(await screen.findByRole("button", { name: "Try again" }));
    expect(screen.queryByRole("button", { name: "Restart the engine" })).not.toBeInTheDocument();
    expect(await screen.findByText("studio MockApiClient")).toBeInTheDocument();
  });

  it("treats an engine that does not answer as a start failure", async () => {
    const api = new MockApiClient({ latencyMs: 0 });
    api.diagnostics = () => Promise.reject(new ApiError("unreachable", "The voice engine did not answer."));
    boot(fakeConnector().connector, () => ({ ...createServices(), api }));
    expect(await screen.findByRole("alert")).toHaveTextContent("The voice engine did not answer.");
  });

  it("reports when the engine stops mid-use and comes back after a restart", async () => {
    const { connector, crash, unsubscribe } = fakeConnector({ restart: vi.fn(async () => connection) });
    const view = boot(connector);
    await screen.findByText("studio MockApiClient");
    crash({ message: "The process exited with code 1.", logTail: "boom" });
    expect(screen.getByRole("heading", { name: "The voice engine stopped" })).toBeInTheDocument();
    expect(screen.getByText("boom")).toBeInTheDocument();
    expect(screen.queryByText("studio MockApiClient")).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Restart the engine" }));
    expect(await screen.findByText("studio MockApiClient")).toBeInTheDocument();
    view.unmount();
    expect(unsubscribe).toHaveBeenCalled();
  });

  it("ignores a connection that arrives after the engine stopped", async () => {
    let resolve: (c: Connection) => void = () => {};
    const { connector, crash } = fakeConnector({ connect: () => new Promise((r) => (resolve = r)) });
    boot(connector);
    crash({ message: "Caiu.", logTail: "" });
    await act(async () => resolve(connection));
    expect(screen.getByRole("alert")).toHaveTextContent("Caiu.");
  });
});
