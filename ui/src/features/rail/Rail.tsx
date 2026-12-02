import { Plus, Upload } from "lucide-react";
import { useI18n } from "../../i18n/useI18n";
import { formatBytes, formatSeconds, formatWhen } from "../../lib/format";
import { resamplePeaks } from "../../lib/peaks";
import { excerpt } from "../../lib/text";
import type { Generation, Storage, Voice } from "../../ports/apiClient";
import { Button } from "../../ui/Button";
import { IconButton } from "../../ui/IconButton";
import { MirrorMark } from "../../ui/MirrorMark";
import { WaveBars } from "../../ui/WaveBars";
import { EngineStatus, type EngineStatusProps } from "./EngineStatus";
import { LocaleSwitch } from "./LocaleSwitch";
import "./rail.css";

interface Props {
  voices: Voice[];
  generations: Generation[];
  storage: Storage | null;
  voiceId: string | null;
  generationId: string | null;
  engine: EngineStatusProps;
  onSelectVoice(id: string): void;
  onSelectGeneration(generation: Generation): void;
  onNewVoice(): void;
  onImport(): void;
}

/** Who speaks (top) and what has been said (bottom). */
export function Rail(props: Props) {
  const { t } = useI18n();
  return (
    <aside className="rail">
      <p className="rail-brand">
        <MirrorMark />
        VoiceGui
      </p>

      <nav className="rail-voices" aria-label={t.rail.voices}>
        <div className="rail-title">
          <h2>{t.rail.voices}</h2>
          <IconButton label={t.rail.importVoice} icon={<Upload size={16} />} onClick={props.onImport} />
        </div>
        <Button variant="original" className="rail-new" onClick={props.onNewVoice}>
          <Plus size={16} aria-hidden="true" />
          {t.rail.newVoice}
        </Button>
        <ul>
          {props.voices.map((voice) => (
            <li key={voice.id}>
              <button
                type="button"
                className="item item-voice"
                aria-current={voice.id === props.voiceId ? "true" : undefined}
                onClick={() => props.onSelectVoice(voice.id)}
              >
                <WaveBars values={resamplePeaks(voice.peaks, 14)} tone="original" direction="up" />
                <span className="item-name">{voice.name}</span>
                <span className="item-meta">{formatSeconds(voice.duration_s)}</span>
              </button>
            </li>
          ))}
        </ul>
      </nav>

      <nav className="rail-history" aria-label={t.rail.history}>
        <div className="rail-title">
          <h2>{t.rail.history}</h2>
        </div>
        {props.generations.length === 0 ? (
          <p className="rail-empty">{t.rail.emptyHistory}</p>
        ) : (
          <ul>
            {props.generations.map((generation) => (
              <li key={generation.id}>
                <button
                  type="button"
                  className="item item-speech"
                  aria-current={generation.id === props.generationId ? "true" : undefined}
                  onClick={() => props.onSelectGeneration(generation)}
                >
                  <span className="item-text">{excerpt(generation.text, 90)}</span>
                  <span className="item-meta">
                    <span>{generation.voice_name}</span>
                    <span>{formatWhen(generation.created_at)}</span>
                  </span>
                </button>
              </li>
            ))}
          </ul>
        )}
      </nav>

      <footer className="rail-footer">
        {props.storage && (
          <p className="rail-disk" title={t.rail.storedAt(props.storage.path)}>
            <span>{t.rail.speechSize(formatBytes(props.storage.generations_bytes))}</span>
            <span>{t.rail.voicesSize(formatBytes(props.storage.voices_bytes))}</span>
          </p>
        )}
        <EngineStatus {...props.engine} />
        <LocaleSwitch />
      </footer>
    </aside>
  );
}
