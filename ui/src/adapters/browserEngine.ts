import { messages } from "../i18n/locale";
import type { Connection, EngineConnector, EngineFailure } from "../ports/engineConnector";

export type EngineEnv = { VITE_ENGINE_URL?: string; VITE_ENGINE_TOKEN?: string };

/** Outside Tauri: ?token= (and ?engine=) in the URL, or the `npm run dev` variables. */
export class BrowserEngineConnector implements EngineConnector {
  constructor(
    private readonly location: URL,
    private readonly env: EngineEnv,
  ) {}

  connect(): Promise<Connection> {
    const token = this.location.searchParams.get("token");
    if (token) {
      const baseUrl = this.location.searchParams.get("engine") || this.location.origin;
      return Promise.resolve({ baseUrl, token });
    }
    const { VITE_ENGINE_URL, VITE_ENGINE_TOKEN } = this.env;
    if (VITE_ENGINE_URL && VITE_ENGINE_TOKEN) {
      return Promise.resolve({ baseUrl: VITE_ENGINE_URL, token: VITE_ENGINE_TOKEN });
    }
    const failure: EngineFailure = {
      message: messages().errors.engineNotFound,
      logTail: "",
    };
    return Promise.reject(failure);
  }

  /** In the browser nothing reports that the engine died: calls just start failing. */
  readonly onExit: EngineConnector["onExit"] = () => () => {};
}
