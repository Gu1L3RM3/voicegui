import { useCallback, useRef, useState } from "react";
import { useServices } from "../../app/services";
import { messages } from "../../i18n/locale";
import type { Generation, Job, NewGeneration } from "../../ports/apiClient";
import { toApiError, type ApiErrorCode } from "../../ports/errors";
import { usePolling } from "../../lib/usePolling";

export const JOB_POLL_MS = 500;
const MAX_POLL_FAILURES = 6;

export type Speech =
  | { status: "idle" }
  | { status: "working"; request: NewGeneration; job: Job | null; cancelling: boolean }
  | { status: "failed"; request: NewGeneration; error: { code: ApiErrorCode; message: string } }
  | { status: "cancelled" };

interface Run {
  request: NewGeneration;
  jobId: string | null;
  cancelWanted: boolean;
  finished: boolean;
  failures: number;
}

/** One generation from start to finish: requests, follows, cancels and delivers the result. */
export function useSpeech(onDone: (generation: Generation) => void, onSettled: () => void) {
  const { api } = useServices();
  const [speech, setSpeech] = useState<Speech>({ status: "idle" });
  const run = useRef<Run | null>(null);

  const finish = useCallback(
    (current: Run, next: Speech) => {
      current.finished = true;
      setSpeech(next);
      onSettled();
    },
    [onSettled],
  );

  const fail = useCallback(
    (current: Run, failure: unknown) => {
      const { code, message } = toApiError(failure);
      finish(current, { status: "failed", request: current.request, error: { code, message } });
    },
    [finish],
  );

  const apply = useCallback(
    async (current: Run, job: Job) => {
      if (current.finished || run.current !== current) return;
      if (job.state === "done") {
        current.finished = true;
        try {
          const generation = await api.getGeneration(job.generation_id!);
          onDone(generation);
          finish(current, { status: "idle" });
        } catch (failure) {
          fail(current, failure);
        }
      } else if (job.state === "failed") {
        const error = job.error ?? { code: "internal" as const, message: messages().errors.generationFailed };
        finish(current, { status: "failed", request: current.request, error });
      } else if (job.state === "cancelled") {
        finish(current, { status: "cancelled" });
      } else {
        setSpeech({ status: "working", request: current.request, job, cancelling: current.cancelWanted });
      }
    },
    [api, fail, finish, onDone],
  );

  const cancelJob = useCallback(
    async (current: Run) => {
      try {
        await apply(current, await api.cancelJob(current.jobId!));
      } catch (failure) {
        fail(current, failure);
      }
    },
    [api, apply, fail],
  );

  const start = useCallback(
    async (request: NewGeneration) => {
      if (run.current && !run.current.finished) return;
      const current: Run = { request, jobId: null, cancelWanted: false, finished: false, failures: 0 };
      run.current = current;
      setSpeech({ status: "working", request, job: null, cancelling: false });
      try {
        const job = await api.createGeneration(request);
        current.jobId = job.id;
        if (current.cancelWanted) await cancelJob(current);
        else await apply(current, job);
      } catch (failure) {
        fail(current, failure);
      }
    },
    [api, apply, cancelJob, fail],
  );

  const cancel = useCallback(() => {
    const current = run.current;
    if (!current || current.finished || current.cancelWanted) return;
    current.cancelWanted = true;
    setSpeech((state) => (state.status === "working" ? { ...state, cancelling: true } : state));
    if (current.jobId) void cancelJob(current);
  }, [cancelJob]);

  const dismiss = useCallback(() => {
    setSpeech((state) => (state.status === "working" ? state : { status: "idle" }));
  }, []);

  usePolling(
    async (isCurrent) => {
      const current = run.current;
      if (!current?.jobId || current.finished) return;
      try {
        const job = await api.getJob(current.jobId);
        current.failures = 0;
        if (isCurrent()) await apply(current, job);
      } catch (failure) {
        const gone = toApiError(failure).code === "job_not_found";
        if (isCurrent() && !current.finished && (gone || ++current.failures >= MAX_POLL_FAILURES)) {
          fail(current, failure);
        }
      }
    },
    JOB_POLL_MS,
    speech.status === "working",
  );

  return { speech, start, cancel, dismiss };
}
