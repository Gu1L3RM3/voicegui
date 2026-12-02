import { useCallback, useEffect, useRef, useState, type ReactNode } from "react";
import type { Diagnostics } from "../ports/apiClient";
import type { Connection, EngineConnector, EngineFailure } from "../ports/engineConnector";
import { Button } from "../ui/Button";
import { MirrorMark } from "../ui/MirrorMark";
import { useI18n } from "../i18n/useI18n";
import { ServicesProvider, type Services } from "./services";
import "./boot.css";

type State =
  | { phase: "starting" }
  | { phase: "ready"; services: Services; diagnostics: Diagnostics; session: number }
  | { phase: "failed"; reason: "startFailed" | "stopped"; failure: EngineFailure };

interface Props {
  connector: EngineConnector;
  createServices(connection: Connection): Services;
  children(initial: { diagnostics: Diagnostics }): ReactNode;
}

/** Finds the engine, shows what is happening, and only then mounts the studio. */
export function Boot({ connector, createServices, children }: Props) {
  const { t } = useI18n();
  const [state, setState] = useState<State>({ phase: "starting" });
  const attempt = useRef(0);
  const create = useRef(createServices);

  const start = useCallback(async (open: () => Promise<Connection>) => {
    const session = ++attempt.current;
    setState({ phase: "starting" });
    try {
      const services = create.current(await open());
      const diagnostics = await services.api.diagnostics();
      if (session === attempt.current) setState({ phase: "ready", services, diagnostics, session });
    } catch (error) {
      if (session === attempt.current) {
        setState({ phase: "failed", reason: "startFailed", failure: asFailure(error) });
      }
    }
  }, []);

  useEffect(() => {
    const stopListening = connector.onExit((failure) => {
      attempt.current++;
      setState({ phase: "failed", reason: "stopped", failure });
    });
    void start(() => connector.connect());
    return () => {
      attempt.current++;
      stopListening();
    };
  }, [connector, start]);

  if (state.phase === "ready") {
    return (
      <ServicesProvider key={state.session} services={state.services}>
        {children({ diagnostics: state.diagnostics })}
      </ServicesProvider>
    );
  }

  if (state.phase === "starting") {
    return (
      <main className="boot">
        <MirrorMark className="boot-mark" pulsing />
        <p className="boot-title" role="status">
          {t.boot.starting}
        </p>
        <p className="muted">{t.boot.local}</p>
      </main>
    );
  }

  const canRestart = Boolean(connector.restart);
  return (
    <main className="boot">
      <div className="boot-failure" role="alert">
        <h1>{t.boot[state.reason]}</h1>
        <p>{state.failure.message}</p>
      </div>
      {state.failure.logTail && (
        <figure className="boot-log">
          <figcaption>{t.boot.logTail}</figcaption>
          <pre tabIndex={0}>{state.failure.logTail}</pre>
        </figure>
      )}
      <Button
        variant="neutral"
        autoFocus
        onClick={() => void start(() => (connector.restart ? connector.restart() : connector.connect()))}
      >
        {canRestart ? t.boot.restart : t.common.retry}
      </Button>
    </main>
  );
}

function asFailure(error: unknown): EngineFailure {
  if (error && typeof error === "object" && "message" in error) {
    return { message: String(error.message), logTail: "logTail" in error ? String(error.logTail) : "" };
  }
  return { message: String(error), logTail: "" };
}
