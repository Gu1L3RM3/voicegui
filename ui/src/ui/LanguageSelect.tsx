import type { Language, LanguageOption } from "../ports/apiClient";

interface Props {
  label: string;
  value: Language;
  options: LanguageOption[];
  onChange(language: Language): void;
}

export function LanguageSelect({ label, value, options, onChange }: Props) {
  return (
    <label className="field field-inline">
      <span>{label}</span>
      <select value={value} onChange={(event) => onChange(event.target.value as Language)}>
        {options.map((option) => (
          <option key={option.code} value={option.code}>
            {option.label}
          </option>
        ))}
      </select>
    </label>
  );
}
