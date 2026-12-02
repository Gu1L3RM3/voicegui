import { messages } from "../../i18n/locale";
import type { Job } from "../../ports/apiClient";

/** What the generation is doing right now, in words. */
export function speechStatus(job: Job | null, cancelling = false, t = messages()): string {
  if (cancelling) return t.status.cancelling;
  switch (job?.phase) {
    case "loading_model":
      return t.status.loadingModel;
    case "generating": {
      const { done, total } = job.progress;
      return t.status.chunk(Math.min(done + 1, total), total);
    }
    case "assembling":
      return t.status.assembling;
    default:
      return t.status.preparing;
  }
}
