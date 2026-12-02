import { messages } from "../../i18n/locale";
import { useI18n } from "../../i18n/useI18n";
import type { Diagnostics, Job } from "../../ports/apiClient";

export interface EngineStatusProps {
  diagnostics: Diagnostics;
  /** Job in progress: knows the phase before the next diagnostics refresh. */
  job: Job | null;
  onOpen(): void;
}

export type EngineMood = "loading" | "busy" | "ready" | "idle";

export function engineLabel(diagnostics: Diagnostics, job: Job | null, t = messages()): { text: string; mood: EngineMood } {
  if (job?.phase === "loading_model") return { text: t.engine.loading, mood: "loading" };
  if (job?.state === "running") return { text: t.engine.generating, mood: "busy" };
  switch (diagnostics.engine_state) {
    case "loading":
      return { text: t.engine.loading, mood: "loading" };
    case "busy":
      return { text: t.engine.busy, mood: "busy" };
    case "ready":
      return { text: t.engine.ready, mood: "ready" };
    case "unloaded":
      return { text: t.engine.idle, mood: "idle" };
  }
}

export function EngineStatus({ diagnostics, job, onOpen }: EngineStatusProps) {
  const { t } = useI18n();
  const { text, mood } = engineLabel(diagnostics, job, t);
  const failing = diagnostics.checks.filter((check) => !check.ok).length;
  const hint = mood === "idle" ? t.engine.idleHint : t.engine.openDiagnostics;
  return (
    <button type="button" className="engine" onClick={onOpen} title={hint}>
      <span className={`engine-dot motor-${failing ? "problem" : mood}`} aria-hidden="true" />
      <span className="engine-text">
        {text}
        {failing > 0 && <span className="engine-issues">{t.engine.toFix(failing)}</span>}
      </span>
    </button>
  );
}
