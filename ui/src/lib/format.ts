import { getLocale, intlTag, messages, type Locale } from "../i18n/locale";

const decimal = (locale: Locale, min: number, max: number) =>
  new Intl.NumberFormat(intlTag(locale), { minimumFractionDigits: min, maximumFractionDigits: max });

export function formatTime(seconds: number): string {
  const total = Number.isFinite(seconds) ? Math.max(0, Math.floor(seconds)) : 0;
  return `${Math.floor(total / 60)}:${String(total % 60).padStart(2, "0")}`;
}

export function formatSeconds(seconds: number, locale: Locale = getLocale()): string {
  return `${decimal(locale, 1, 1).format(seconds)} s`;
}

export function formatSpeed(value: number, locale: Locale = getLocale()): string {
  return `${decimal(locale, 1, 2).format(value)}×`;
}

export function formatCount(value: number, locale: Locale = getLocale()): string {
  return decimal(locale, 0, 0).format(value);
}

export function formatBytes(bytes: number, locale: Locale = getLocale()): string {
  if (bytes <= 0) return "0 KB";
  const integer = decimal(locale, 0, 0);
  const kb = bytes / 1024;
  if (kb < 1024) return `${integer.format(Math.max(1, Math.round(kb)))} KB`;
  const mb = kb / 1024;
  if (mb < 1024) return `${integer.format(mb)} MB`;
  return `${decimal(locale, 0, 1).format(mb / 1024)} GB`;
}

export function formatWhen(iso: string, now: Date = new Date(), locale: Locale = getLocale()): string {
  const t = messages(locale).time;
  const date = new Date(iso);
  const minutes = Math.floor((now.getTime() - date.getTime()) / 60_000);
  if (minutes < 1) return t.now;
  if (minutes < 60) return t.minutesAgo(minutes);
  const startOfDay = (d: Date) => new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime();
  const days = Math.round((startOfDay(now) - startOfDay(date)) / 86_400_000);
  if (days === 0) return t.hoursAgo(Math.floor(minutes / 60));
  if (days === 1) return t.yesterday;
  const sameYear = date.getFullYear() === now.getFullYear();
  return new Intl.DateTimeFormat(intlTag(locale), {
    day: "numeric",
    month: "short",
    year: sameYear ? undefined : "numeric",
  }).format(date);
}
