import { useSyncExternalStore } from "react";
import { getLocale, messages, setLocale, subscribeLocale, type Locale } from "./locale";

/** The interface language and its messages; re-renders when the language changes. */
export function useI18n(): { t: ReturnType<typeof messages>; locale: Locale; setLocale(locale: Locale): void } {
  const locale = useSyncExternalStore(subscribeLocale, getLocale, getLocale);
  return { t: messages(locale), locale, setLocale };
}
