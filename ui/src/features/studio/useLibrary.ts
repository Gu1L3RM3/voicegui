import { useCallback, useEffect, useRef, useState } from "react";
import { useServices } from "../../app/services";
import type { Generation, LanguageOption, Storage, Voice } from "../../ports/apiClient";
import { useI18n } from "../../i18n/useI18n";
import { toApiError } from "../../ports/errors";

export interface Library {
  voices: Voice[];
  generations: Generation[];
  storage: Storage | null;
}

const FALLBACK_LANGUAGES: LanguageOption[] = [
  { code: "en", label: "English" },
  { code: "pt", label: "Português" },
];

/** Voices, speech and disk usage, always reloaded from the engine after a change. */
export function useLibrary() {
  const { api } = useServices();
  const { locale } = useI18n();
  const [library, setLibrary] = useState<Library | null>(null);
  const [languages, setLanguages] = useState(FALLBACK_LANGUAGES);
  const [error, setError] = useState<string | null>(null);
  const latest = useRef(0);

  const reload = useCallback(async () => {
    const request = ++latest.current;
    try {
      const [voices, generations, storage] = await Promise.all([
        api.listVoices(),
        api.listGenerations(),
        api.storage(),
      ]);
      if (request !== latest.current) return;
      setLibrary({ voices, generations, storage });
      setError(null);
    } catch (failure) {
      if (request === latest.current) setError(toApiError(failure).message);
    }
  }, [api]);

  useEffect(() => {
    void reload();
  }, [reload]);

  // Language names come from the engine, translated: read them again when the interface language changes.
  useEffect(() => {
    let current = true;
    api.languages().then(
      (options) => current && setLanguages(options),
      () => {},
    );
    return () => {
      current = false;
    };
  }, [api, locale]);

  return { library, languages, error, reload };
}
