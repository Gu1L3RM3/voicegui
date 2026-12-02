import { Languages } from "lucide-react";
import { LOCALES } from "../../i18n/locale";
import { useI18n } from "../../i18n/useI18n";

/** Switches the interface between English and Portuguese. */
export function LocaleSwitch() {
  const { t, locale, setLocale } = useI18n();
  return (
    <div className="locale-switch" role="group" aria-label={t.locale.label} title={t.locale.label}>
      <Languages size={15} aria-hidden="true" />
      {LOCALES.map((option) => (
        <button
          key={option}
          type="button"
          lang={option}
          aria-pressed={option === locale}
          aria-label={t.locale.names[option]}
          onClick={() => setLocale(option)}
        >
          {option.toUpperCase()}
        </button>
      ))}
    </div>
  );
}
