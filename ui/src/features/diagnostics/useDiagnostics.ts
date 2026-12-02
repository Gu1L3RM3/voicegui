import { useCallback, useEffect, useState } from "react";
import { useServices } from "../../app/services";
import type { Diagnostics } from "../../ports/apiClient";
import { useI18n } from "../../i18n/useI18n";
import { toApiError } from "../../ports/errors";
import { readStored, writeStored } from "../../lib/usePersistentState";
import { usePolling } from "../../lib/usePolling";

const REFRESH_MS = 15_000;
const SEEN_KEY = "voicegui.diagnostics";

const signature = (diagnostics: Diagnostics) =>
  diagnostics.checks
    .filter((check) => !check.ok)
    .map((check) => check.id)
    .sort()
    .join(",");

export function useDiagnostics(initial: Diagnostics) {
  const { api } = useServices();
  const { locale } = useI18n();
  const [diagnostics, setDiagnostics] = useState(initial);
  const [checking, setChecking] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [firstRun] = useState(() => readStored(SEEN_KEY) === undefined);
  // Opens by itself the first time, and later only when a new problem shows up.
  const [open, setOpen] = useState(() => {
    const seen = readStored(SEEN_KEY);
    return seen === undefined || (signature(initial) !== "" && signature(initial) !== seen);
  });

  const refresh = useCallback(async () => {
    try {
      setDiagnostics(await api.diagnostics());
      setError(null);
    } catch (failure) {
      setError(toApiError(failure).message);
    }
  }, [api]);

  const recheck = useCallback(async () => {
    setChecking(true);
    await refresh();
    setChecking(false);
  }, [refresh]);

  const close = useCallback(() => {
    writeStored(SEEN_KEY, signature(diagnostics));
    setOpen(false);
  }, [diagnostics]);

  usePolling(refresh, REFRESH_MS, true);

  // The labels come from the engine, translated: read them again when the interface language changes.
  const [shownLocale, setShownLocale] = useState(locale);
  useEffect(() => {
    if (locale === shownLocale) return;
    setShownLocale(locale);
    void refresh();
  }, [locale, shownLocale, refresh]);

  return {
    diagnostics,
    checking,
    error,
    firstRun,
    open,
    show: useCallback(() => setOpen(true), []),
    close,
    refresh,
    recheck,
  };
}
