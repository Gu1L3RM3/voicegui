import { describe, expect, it, vi } from "vitest";
import { BrowserEngineConnector } from "../../src/adapters/browserEngine";
import { chooseConnector } from "../../src/adapters/chooseConnector";
import { TauriEngineConnector, type TauriBridge } from "../../src/adapters/tauriEngine";

const info = { base_url: "http://127.0.0.1:4321", token: "tk" };

function bridge(over: Partial<TauriBridge> = {}) {
  const handlers: ((event: { payload: unknown }) => void)[] = [];
  const unlisten = vi.fn();
  const fake: TauriBridge = {
    invoke: vi.fn(async () => info),
    listen: vi.fn(async (_name, handler) => {
      handlers.push(handler);
      return unlisten;
    }),
    ...over,
  };
  return { fake, handlers, unlisten };
}

describe("engine inside Tauri", () => {
  it("asks for the address with engine_info", async () => {
    const { fake } = bridge();
    await expect(new TauriEngineConnector(fake).connect()).resolves.toEqual({ baseUrl: info.base_url, token: "tk" });
    expect(fake.invoke).toHaveBeenCalledWith("engine_info");
  });

  it("restarts with restart_engine", async () => {
    const { fake } = bridge();
    await new TauriEngineConnector(fake).restart();
    expect(fake.invoke).toHaveBeenCalledWith("restart_engine");
  });

  it("translates the start failure, with the end of the log", async () => {
    const { fake } = bridge({ invoke: () => Promise.reject({ message: "Did not start.", log_tail: "Traceback" }) });
    await expect(new TauriEngineConnector(fake).connect()).rejects.toEqual({
      message: "Did not start.",
      logTail: "Traceback",
    });
  });

  it("accepts a plain-text failure", async () => {
    const { fake } = bridge({ invoke: () => Promise.reject("comando desconhecido") });
    await expect(new TauriEngineConnector(fake).connect()).rejects.toEqual({
      message: "comando desconhecido",
      logTail: "",
    });
  });

  it("reports when the engine dies and cancels the subscription", async () => {
    const { fake, handlers, unlisten } = bridge();
    const listener = vi.fn();
    const stop = new TauriEngineConnector(fake).onExit(listener);
    await Promise.resolve();
    expect(fake.listen).toHaveBeenCalledWith("engine-exited", expect.any(Function));
    handlers[0]!({ payload: { message: "Caiu.", log_tail: "fim" } });
    expect(listener).toHaveBeenCalledWith({ message: "Caiu.", logTail: "fim" });
    stop();
    await Promise.resolve();
    expect(unlisten).toHaveBeenCalled();
    handlers[0]!({ payload: { message: "again", log_tail: "" } });
    expect(listener).toHaveBeenCalledTimes(1);
  });
});

describe("engine in the browser", () => {
  const at = (url: string, env: Record<string, string> = {}) =>
    new BrowserEngineConnector(new URL(url), env).connect();

  it("uses ?token= and its own origin", async () => {
    await expect(at("http://127.0.0.1:9000/?token=abc")).resolves.toEqual({
      baseUrl: "http://127.0.0.1:9000",
      token: "abc",
    });
  });

  it("accepts ?engine= pointing to another origin", async () => {
    await expect(at("http://localhost:1420/?token=abc&engine=http://127.0.0.1:7000")).resolves.toEqual({
      baseUrl: "http://127.0.0.1:7000",
      token: "abc",
    });
  });

  it("uses the Vite variables in development", async () => {
    const env = { VITE_ENGINE_URL: "http://127.0.0.1:8000", VITE_ENGINE_TOKEN: "dev" };
    await expect(at("http://localhost:1420/", env)).resolves.toEqual({ baseUrl: env.VITE_ENGINE_URL, token: "dev" });
  });

  it("explains how to open it when there is no token", async () => {
    await expect(at("http://localhost:1420/")).rejects.toMatchObject({ message: expect.stringContaining("token") });
  });

  it("offers neither restart nor crash notice", () => {
    const connector = new BrowserEngineConnector(new URL("http://x/"), {});
    expect("restart" in connector).toBe(false);
    expect(connector.onExit(() => {})).toBeTypeOf("function");
  });
});

describe("connector choice", () => {
  it("uses Tauri when the page runs inside it", () => {
    const url = new URL("http://tauri.localhost/?token=x");
    expect(chooseConnector({ __TAURI_INTERNALS__: {} }, url, {})).toBeInstanceOf(TauriEngineConnector);
    expect(chooseConnector({}, url, {})).toBeInstanceOf(BrowserEngineConnector);
  });
});
