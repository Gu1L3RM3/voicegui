import { readStored, writeStored } from "../lib/usePersistentState";
import { en, pt, type Messages } from "./messages";

export type Locale = "en" | "pt";

export const LOCALES: readonly Locale[] = ["en", "pt"];
const STORAGE_KEY = "voicegui.locale";
const CATALOGS: Record<Locale, Messages> = { en, pt };
const INTL_TAGS: Record<Locale, string> = { en: "en-US", pt: "pt-BR" };

const isLocale = (value: unknown): value is Locale => value === "en" || value === "pt";

/** Saved choice first; otherwise Portuguese for a Portuguese system and English for everything else. */
export function detectLocale(languages: readonly string[] = globalThis.navigator?.languages ?? []): Locale {
  const stored = readStored(STORAGE_KEY);
  if (isLocale(stored)) return stored;
  for (const tag of languages) {
    const primary = tag.toLowerCase().split("-")[0];
    if (isLocale(primary)) return primary;
  }
  return "en";
}

let current: Locale = detectLocale();
const listeners = new Set<() => void>();

/**
 * The interface language lives outside React so that code without hooks (the API client,
 * formatters, error helpers) reads the same value the components do.
 */
export function getLocale(): Locale {
  return current;
}

export function setLocale(locale: Locale): void {
  if (locale === current) return;
  current = locale;
  writeStored(STORAGE_KEY, locale);
  if (typeof document !== "undefined") document.documentElement.lang = INTL_TAGS[locale];
  listeners.forEach((listener) => listener());
}

export function subscribeLocale(listener: () => void): () => void {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

export function messages(locale: Locale = current): Messages {
  return CATALOGS[locale];
}

export function intlTag(locale: Locale = current): string {
  return INTL_TAGS[locale];
}
