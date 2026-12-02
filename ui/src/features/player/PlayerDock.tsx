import { CornerUpLeft, Download, Pause, Play, RotateCcw, Trash2 } from "lucide-react";
import { useEffect, useState } from "react";
import { useServices } from "../../app/services";
import { useI18n } from "../../i18n/useI18n";
import { formatSpeed, formatTime } from "../../lib/format";
import { useDebounced } from "../../lib/useDebounced";
import { excerpt } from "../../lib/text";
import type { Generation, Voice } from "../../ports/apiClient";
import type { SaveRequest } from "../../ports/fileSaver";
import { Button } from "../../ui/Button";
import { DualWaveform, type CloneTrack } from "../../ui/DualWaveform";
import { IconButton } from "../../ui/IconButton";
import { Menu } from "../../ui/Menu";
import { speechStatus } from "../composer/speechStatus";
import type { Speech } from "../studio/useSpeech";
import { exportRequest, EXPORT_FORMATS } from "./exportRequest";
import { useAudio } from "./useAudio";
import "./player.css";

interface Props {
  /** The voice on top: the one of the speech shown, or the selected one. `null` if it was deleted. */
  voice: Voice | null;
  generation: Generation | null;
  speech: Speech;
  speed: number;
  /** Each new `token` plays speech `id`. */
  autoPlay: { id: string; token: number } | null;
  onSave(request: SaveRequest): void;
  onRegenerate(generation: Generation): void;
  onReuse(generation: Generation): void;
  onDelete(generation: Generation): void;
  onError(message: string): void;
}

export function PlayerDock({ voice, generation, speech, speed, autoPlay, ...actions }: Props) {
  const { api } = useServices();
  const { t } = useI18n();
  const working = speech.status === "working";
  const shown = working ? null : generation;
  const previewSpeed = useDebounced(speed, 250);
  const unplayable = () => actions.onError(t.player.unplayable);

  const original = useAudio({
    src: voice ? api.voiceAudioUrl(voice.id) : null,
    trackId: voice?.id ?? null,
    onError: unplayable,
  });
  const clone = useAudio({
    src: shown ? api.generationAudioUrl(shown.id, previewSpeed) : null,
    trackId: shown?.id ?? null,
    rate: previewSpeed,
    onError: unplayable,
  });

  const [played, setPlayed] = useState(0);
  const { play } = clone;
  useEffect(() => {
    if (autoPlay && autoPlay.token !== played && autoPlay.id === shown?.id) {
      setPlayed(autoPlay.token);
      play();
    }
  }, [autoPlay, played, shown?.id, play]);

  const duration = shown ? shown.duration_s / speed : 0;
  const position = clone.position / speed;
  const track: CloneTrack = working
    ? {
        kind: "generating",
        peaks: speech.job?.peaks ?? [],
        progress: speech.job?.progress ?? { done: 0, total: 0 },
      }
    : shown
      ? { kind: "ready", peaks: shown.peaks, duration, position }
      : {
          kind: "empty",
          hint: voice ? t.player.emptyFor(voice.name) : t.player.empty,
        };

  const speakerName = shown?.voice_name ?? voice?.name;

  return (
    <section className="dock" aria-label={t.player.label}>
      <audio data-track="original" {...original.props} />
      <audio data-track="clone" {...clone.props} />

      <div className="dock-top">
        <p className="dock-caption">
          {working ? (
            <span className="dock-progress">{speechStatus(speech.job, speech.cancelling, t)}</span>
          ) : shown ? (
            <>
              <q title={shown.text}>{excerpt(shown.text, 120)}</q>
              <span className="muted">
                {voice ? t.player.inVoice(speakerName ?? "") : t.player.inDeletedVoice(speakerName ?? "")}
              </span>
            </>
          ) : (
            <span className="muted">{t.player.legend}</span>
          )}
        </p>
        {shown && (
          <div className="dock-actions">
            <IconButton label={t.player.reuse} icon={<CornerUpLeft size={17} />} onClick={() => actions.onReuse(shown)} />
            <IconButton
              label={t.player.regenerate}
              icon={<RotateCcw size={17} />}
              disabled={!voice}
              onClick={() => actions.onRegenerate(shown)}
            />
            <IconButton label={t.player.delete} icon={<Trash2 size={17} />} onClick={() => actions.onDelete(shown)} />
            <Menu
              label={t.player.export}
              opens="up"
              triggerClassName="button button-clone"
              trigger={
                <>
                  <Download size={16} aria-hidden="true" />
                  {t.player.export}
                </>
              }
              note={speed === 1 ? t.player.normalSpeed : t.player.atSpeed(formatSpeed(speed))}
              items={EXPORT_FORMATS.map((format) => ({
                label: format.label,
                hint: t.export[format.format],
                onSelect: () => actions.onSave(exportRequest(api, shown, format, speed)),
              }))}
            />
          </div>
        )}
      </div>

      <div className="dock-wave">
        <div className="dock-buttons">
          <Button
            variant="original"
            className="dock-play"
            disabled={!voice}
            aria-label={original.playing ? t.player.pauseOriginal : t.player.playOriginal}
            title={original.playing ? t.player.pauseOriginal : t.player.playOriginal}
            onClick={original.toggle}
          >
            {original.playing ? <Pause size={16} /> : <Play size={16} />}
          </Button>
          <Button
            variant="clone"
            className="dock-play"
            disabled={!shown}
            aria-label={clone.playing ? t.player.pauseClone : t.player.playClone}
            title={clone.playing ? t.player.pauseClone : t.player.playClone}
            onClick={clone.toggle}
          >
            {clone.playing ? <Pause size={16} /> : <Play size={16} />}
          </Button>
        </div>

        <DualWaveform
          original={{
            peaks: voice?.peaks ?? null,
            progress: voice && original.position > 0 ? original.position / voice.duration_s : 0,
          }}
          clone={track}
          onSeek={(seconds) => clone.seek(seconds * speed)}
        />

        <div className="dock-times">
          <p className="dock-time dock-time-original">
            <span>{t.player.original}</span>
            {voice && (
              <span>
                {original.position > 0 ? `${formatTime(original.position)} / ` : ""}
                {formatTime(voice.duration_s)}
              </span>
            )}
          </p>
          <p className="dock-time dock-time-clone">
            <span>{t.player.clone}</span>
            {shown && (
              <span>
                {formatTime(position)} / {formatTime(duration)}
              </span>
            )}
          </p>
        </div>
      </div>
    </section>
  );
}
