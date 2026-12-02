import { Ellipsis, PackageOpen, Pencil, Trash2 } from "lucide-react";
import { useI18n } from "../../i18n/useI18n";
import { formatSeconds } from "../../lib/format";
import type { LanguageOption, Voice } from "../../ports/apiClient";
import { Menu } from "../../ui/Menu";
import "./voices.css";

interface Props {
  voice: Voice;
  languages: LanguageOption[];
  onRename(): void;
  onExport(): void;
  onDelete(): void;
}

export function VoiceHeader({ voice, languages, onRename, onExport, onDelete }: Props) {
  const { t, locale } = useI18n();
  const label = languages.find((option) => option.code === voice.language)?.label;
  // Language names are capitalized in English and lowercase mid-sentence in Portuguese.
  const language = locale === "pt" ? label?.toLowerCase() : label;
  return (
    <header className="voice-header">
      <div>
        <h1>{t.voice.speakAs(voice.name)}</h1>
        <p className="muted" title={voice.transcript}>
          {t.voice.reference(formatSeconds(voice.duration_s), language, voice.source_filename)}
        </p>
      </div>
      <Menu
        label={t.voice.options}
        trigger={<Ellipsis size={20} aria-hidden="true" />}
        items={[
          { label: t.voice.rename, icon: <Pencil size={15} aria-hidden="true" />, onSelect: onRename },
          { label: t.voice.export, icon: <PackageOpen size={15} aria-hidden="true" />, onSelect: onExport },
          { label: t.voice.delete, icon: <Trash2 size={15} aria-hidden="true" />, onSelect: onDelete, danger: true },
        ]}
      />
    </header>
  );
}
