import { Square } from "lucide-react";
import type { KeyboardEvent } from "react";
import { useI18n } from "../../i18n/useI18n";
import { formatCount, formatSpeed } from "../../lib/format";
import { MAX_SPEED, MAX_TEXT_CHARS, MIN_SPEED, SPEED_STEP } from "../../lib/limits";
import { textLength } from "../../lib/text";
import type { Language, LanguageOption, Voice } from "../../ports/apiClient";
import { Button } from "../../ui/Button";
import { ErrorNotice } from "../../ui/ErrorNotice";
import { LanguageSelect } from "../../ui/LanguageSelect";
import type { Speech } from "../studio/useSpeech";
import { speechStatus } from "./speechStatus";
import "./composer.css";

interface Props {
  voice: Voice;
  text: string;
  onText(text: string): void;
  language: Language;
  languages: LanguageOption[];
  onLanguage(language: Language): void;
  speed: number;
  onSpeed(speed: number): void;
  speech: Speech;
  onSpeak(): void;
  onCancel(): void;
  onRetry(): void;
  onDismiss(): void;
  onDiagnostics(): void;
}

/** The lead role: the text the voice will say. */
export function Composer(props: Props) {
  const { t } = useI18n();
  const { speech, text, speed } = props;
  const length = textLength(text);
  const over = length - MAX_TEXT_CHARS;
  const working = speech.status === "working";
  const canSpeak = length > 0 && over <= 0 && !working;

  const onKeyDown = (event: KeyboardEvent) => {
    if (event.key !== "Enter" || !(event.ctrlKey || event.metaKey)) return;
    event.preventDefault();
    if (canSpeak) props.onSpeak();
  };

  return (
    <section className="composer" aria-label={t.composer.label} onKeyDown={onKeyDown}>
      <textarea
        className="composer-text"
        aria-label={t.composer.textLabel}
        aria-describedby="composer-count"
        aria-invalid={over > 0}
        placeholder={t.composer.placeholder(props.voice.name)}
        value={text}
        spellCheck
        lang={props.language}
        onChange={(event) => props.onText(event.target.value)}
      />
      <p id="composer-count" className={over > 0 ? "composer-count composer-over" : "composer-count"}>
        {over > 0 && (
          <span role="status">{t.composer.over(formatCount(over), over === 1)}</span>
        )}
        <span>{t.composer.count(formatCount(length), formatCount(MAX_TEXT_CHARS))}</span>
      </p>

      {speech.status === "failed" && (
        <ErrorNotice message={speech.error.message} onDismiss={props.onDismiss}>
          <Button onClick={props.onRetry}>{t.common.retry}</Button>
          <Button variant="subtle" onClick={props.onDiagnostics}>
            {t.composer.diagnostics}
          </Button>
        </ErrorNotice>
      )}

      <div className="composer-controls">
        <LanguageSelect label={t.composer.language} value={props.language} options={props.languages} onChange={props.onLanguage} />
        <div className="speed">
          <label htmlFor="speed">{t.composer.speed}</label>
          <input
            id="speed"
            type="range"
            min={MIN_SPEED}
            max={MAX_SPEED}
            step={SPEED_STEP}
            value={speed}
            aria-valuetext={formatSpeed(speed)}
            onChange={(event) => props.onSpeed(Number(event.target.value))}
          />
          <button
            type="button"
            className="speed-value"
            aria-label={t.composer.normalSpeed}
            title={t.composer.normalSpeed}
            disabled={speed === 1}
            onClick={() => props.onSpeed(1)}
          >
            {formatSpeed(speed)}
          </button>
        </div>

        <div className="composer-action">
          {working ? (
            <>
              <p className="composer-progress" role="status">
                {speechStatus(speech.job, speech.cancelling, t)}
              </p>
              <Button size="lg" onClick={props.onCancel} disabled={speech.cancelling}>
                <Square size={14} aria-hidden="true" />
                {t.composer.cancel}
              </Button>
            </>
          ) : (
            <>
              <p className="composer-progress" role="status">
                {speech.status === "cancelled" ? t.composer.cancelled : ""}
              </p>
              <Button
                variant="clone"
                size="lg"
                className="speak-button"
                disabled={!canSpeak}
                aria-keyshortcuts="Control+Enter"
                onClick={props.onSpeak}
              >
                {t.composer.speak}
                <kbd aria-hidden="true">Ctrl Enter</kbd>
              </Button>
            </>
          )}
        </div>
      </div>
    </section>
  );
}
