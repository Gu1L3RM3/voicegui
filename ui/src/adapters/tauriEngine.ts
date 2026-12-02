import { invoke } from "@tauri-apps/api/core";
import { listen } from "@tauri-apps/api/event";
import type { Connection, EngineConnector, EngineFailure } from "../ports/engineConnector";

/** The slice of the Tauri API we use. */
export interface TauriBridge {
  invoke(command: string): Promise<unknown>;
  listen(event: string, handler: (event: { payload: unknown }) => void): Promise<() => void>;
}

const realBridge: TauriBridge = {
  invoke: (command) => invoke(command),
  listen: (event, handler) => listen(event, handler),
};

export class TauriEngineConnector implements EngineConnector {
  constructor(private readonly tauri: TauriBridge = realBridge) {}

  connect = () => this.ask("engine_info");
  restart = () => this.ask("restart_engine");

  onExit(listener: (failure: EngineFailure) => void): () => void {
    let active = true;
    const subscription = this.tauri.listen("engine-exited", (event) => {
      if (active) listener(toFailure(event.payload));
    });
    subscription.catch(() => {});
    return () => {
      active = false;
      subscription.then((unlisten) => unlisten()).catch(() => {});
    };
  }

  private async ask(command: string): Promise<Connection> {
    try {
      const info = (await this.tauri.invoke(command)) as { base_url: string; token: string };
      return { baseUrl: info.base_url, token: info.token };
    } catch (error) {
      throw toFailure(error);
    }
  }
}

function toFailure(value: unknown): EngineFailure {
  if (value && typeof value === "object" && "message" in value) {
    const tail = "log_tail" in value ? String(value.log_tail) : "";
    return { message: String(value.message), logTail: tail };
  }
  return { message: String(value), logTail: "" };
}
