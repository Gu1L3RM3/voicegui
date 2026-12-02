import { useCallback, useState } from "react";
import { useServices } from "../../app/services";
import { messages } from "../../i18n/locale";
import type { SaveRequest } from "../../ports/fileSaver";
import { toApiError } from "../../ports/errors";

/** Saves files through the FileSaver port and tells what happened. */
export function useSaving(notify: (message: string) => void, onError: (message: string) => void) {
  const { files } = useServices();
  const [saving, setSaving] = useState(false);

  const save = useCallback(
    async (request: SaveRequest) => {
      setSaving(true);
      try {
        const outcome = await files.save(request);
        if (outcome.kind === "saved") notify(messages().saving.saved(outcome.path));
        if (outcome.kind === "downloading") notify(messages().saving.downloading(outcome.fileName));
      } catch (failure) {
        onError(toApiError(failure).message);
      } finally {
        setSaving(false);
      }
    },
    [files, notify, onError],
  );

  return { save, saving };
}
