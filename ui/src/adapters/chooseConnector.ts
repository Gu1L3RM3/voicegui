import type { EngineConnector } from "../ports/engineConnector";
import { BrowserEngineConnector, type EngineEnv } from "./browserEngine";
import { TauriEngineConnector } from "./tauriEngine";

export const insideTauri = (host: object) => "__TAURI_INTERNALS__" in host;

export function chooseConnector(host: object, location: URL, env: EngineEnv): EngineConnector {
  return insideTauri(host) ? new TauriEngineConnector() : new BrowserEngineConnector(location, env);
}
