import { useEffect, useRef } from "react";

/**
 * Repeats `task` with `intervalMs` between the end of one call and the start of the next,
 * so there are never two in flight. `isCurrent()` says whether the result still matters.
 */
export function usePolling(
  task: (isCurrent: () => boolean) => Promise<unknown>,
  intervalMs: number,
  active: boolean,
): void {
  const latest = useRef(task);
  useEffect(() => {
    latest.current = task;
  });

  useEffect(() => {
    if (!active) return;
    let current = true;
    let timer: ReturnType<typeof setTimeout>;
    const isCurrent = () => current;
    const schedule = () => {
      timer = setTimeout(async () => {
        try {
          await latest.current(isCurrent);
        } catch {
          // The task handles its own errors; here we only make sure of the next attempt.
        }
        if (current) schedule();
      }, intervalMs);
    };
    schedule();
    return () => {
      current = false;
      clearTimeout(timer);
    };
  }, [active, intervalMs]);
}
