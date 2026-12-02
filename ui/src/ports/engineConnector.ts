export interface Connection {
  baseUrl: string;
  token: string;
}

export interface EngineFailure {
  message: string;
  logTail: string;
}

/** How the interface finds the engine (contracts/README.md, "UI: finding the engine"). */
export interface EngineConnector {
  /** Rejects with EngineFailure. */
  connect(): Promise<Connection>;
  /** Absent when the interface cannot restart the engine (browser mode). */
  restart?(): Promise<Connection>;
  /** Reports if the engine dies; returns the function that cancels the subscription. */
  onExit(listener: (failure: EngineFailure) => void): () => void;
}
