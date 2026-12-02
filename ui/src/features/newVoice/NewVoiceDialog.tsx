import { Mic, Upload } from "lucide-react";
import { useEffect, useRef, useState, type ChangeEvent } from "react";
import { useServices } from "../../app/services";
import { useI18n } from "../../i18n/useI18n";
import { formatSeconds } from "../../lib/format";
import { MAX_NAME_CHARS, MAX_REFERENCE_S, MIN_REFERENCE_S } from "../../lib/limits";
import { fitSegment, moveEnd, moveStart } from "../../lib/segment";
import type { InputDevice, Language, LanguageOption, RecordingStatus, Source } from "../../ports/apiClient";
import { toApiError } from "../../ports/errors";
import { Button } from "../../ui/Button";
import { Dialog } from "../../ui/Dialog";
import { ErrorNotice } from "../../ui/ErrorNotice";
import { LanguageSelect } from "../../ui/LanguageSelect";
import { WaveBars } from "../../ui/WaveBars";
import "./newVoice.css";

const ACCEPT = ".wav,.mp3,.m4a,.aac,.ogg,.opus,.flac,.webm,.aif,.aiff,.wma,.mp4,.mkv";

interface Props {
  languages: LanguageOption[];
  onClose(): void;
  onCreated(id: string): void;
}

export function NewVoiceDialog({ languages, onClose, onCreated }: Props) {
  const { api } = useServices();
  const { t, locale } = useI18n();
  const [step, setStep] = useState<"audio" | "segment" | "text" | "save">("audio");
  const [source, setSource] = useState<Source | null>(null);
  const [segment, setSegment] = useState({ start_s: 0, end_s: MIN_REFERENCE_S });
  const [language, setLanguage] = useState<Language>(locale);
  const [transcript, setTranscript] = useState("");
  const [name, setName] = useState("");
  const [consent, setConsent] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [devices, setDevices] = useState<InputDevice[]>([]);
  const [deviceId, setDeviceId] = useState("");
  const [recording, setRecording] = useState<RecordingStatus | null>(null);
  const sourceRef = useRef<Source | null>(null);
  const recordingRef = useRef(false);

  useEffect(() => {
    void api.recordingDevices().then((found) => {
      setDevices(found);
      setDeviceId(found.find((device) => device.is_default)?.id ?? found[0]?.id ?? "");
    }, () => {});
  }, [api]);

  useEffect(() => {
    if (!recording?.recording) return;
    const timer = window.setInterval(() => void api.recordingStatus().then(setRecording, () => {}), 250);
    return () => window.clearInterval(timer);
  }, [api, recording?.recording]);

  useEffect(() => () => {
    if (sourceRef.current) void api.deleteSource(sourceRef.current.id).catch(() => {});
    if (recordingRef.current) void api.cancelRecording().catch(() => {});
  }, [api]);

  const fail = (failure: unknown) => setError(toApiError(failure).message);
  const useSource = (next: Source) => {
    if (sourceRef.current) void api.deleteSource(sourceRef.current.id).catch(() => {});
    sourceRef.current = next;
    setSource(next);
    setSegment(fitSegment(next.suggested, next.duration_s));
    setStep("segment");
  };
  const upload = async (event: ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0];
    event.target.value = "";
    if (!file) return;
    setBusy(true);
    setError(null);
    try {
      useSource(await api.uploadSource(file));
    } catch (failure) {
      fail(failure);
    } finally {
      setBusy(false);
    }
  };
  const toggleRecording = async () => {
    setBusy(true);
    setError(null);
    try {
      if (recording) {
        useSource(await api.stopRecording());
        recordingRef.current = false;
        setRecording(null);
      } else {
        const status = await api.startRecording(deviceId || null);
        recordingRef.current = status.recording;
        setRecording(status);
      }
    } catch (failure) {
      const reason = toApiError(failure);
      setError(reason.message);
      if (reason.code === "audio_too_short" || reason.code === "not_recording") {
        recordingRef.current = false;
        setRecording(null);
      }
    } finally {
      setBusy(false);
    }
  };
  const acceptSegment = async () => {
    if (!source) return;
    setBusy(true);
    setError(null);
    try {
      setTranscript(await api.transcribe(source.id, segment, language));
      setStep("text");
    } catch (failure) {
      fail(failure);
    } finally {
      setBusy(false);
    }
  };
  const save = async () => {
    if (!source) return;
    setBusy(true);
    setError(null);
    try {
      const voice = await api.createVoice({ source_id: source.id, segment, transcript, language, name, consent });
      await api.deleteSource(source.id).catch(() => {});
      sourceRef.current = null;
      onCreated(voice.id);
    } catch (failure) {
      fail(failure);
      setBusy(false);
    }
  };

  return (
    <Dialog title={t.newVoice.title} onClose={() => !busy && onClose()} wide>
      <ol className="new-voice-steps" aria-label={t.newVoice.steps}>
        {[["audio", t.newVoice.stepAudio], ["segment", t.newVoice.stepSegment], ["text", t.newVoice.stepText], ["save", t.newVoice.stepSave]].map(([id, label], index) => (
          <li key={id} aria-current={step === id ? "step" : undefined}><span>{index + 1}</span>{label}</li>
        ))}
      </ol>
      {error && <ErrorNotice message={error} />}

      {step === "audio" && (
        <div className="new-voice-step">
          <p>{t.newVoice.intro}</p>
          <label className="button button-original button-lg new-voice-file">
            <Upload size={18} aria-hidden="true" /> {busy ? t.newVoice.reading : t.newVoice.chooseFile}
            <input type="file" accept={ACCEPT} aria-label={t.newVoice.chooseFileLabel} disabled={busy} onChange={upload} />
          </label>
          <div className="new-voice-divider"><span>{t.newVoice.orRecord}</span></div>
          <label className="field">
            <span>{t.newVoice.microphone}</span>
            <select value={deviceId} disabled={recording?.recording} onChange={(event) => setDeviceId(event.target.value)}>
              {devices.map((device) => <option key={device.id} value={device.id}>{device.name}</option>)}
            </select>
          </label>
          <blockquote>{t.newVoice.readAloud}</blockquote>
          {recording && (
            <div className="recording" role="status">
              <span className="recording-dot" /> {recording.recording ? t.newVoice.recording : t.newVoice.recorded} {t.newVoice.of(formatSeconds(recording.elapsed_s), formatSeconds(recording.max_seconds))}
              <meter min={-60} max={0} value={recording.peak_dbfs} aria-label={t.newVoice.level} />
              {recording.warning === "silent" && <strong>{t.newVoice.silent}</strong>}
              {recording.warning === "clipping" && <strong>{t.newVoice.clipping}</strong>}
            </div>
          )}
          <div className="dialog-actions">
            <Button variant="subtle" onClick={onClose}>{t.common.cancel}</Button>
            <Button variant={recording?.recording ? "danger" : "original"} onClick={() => void toggleRecording()} disabled={busy || devices.length === 0}>
              <Mic size={17} aria-hidden="true" /> {recording?.recording ? t.newVoice.stopRecording : recording ? t.newVoice.useRecording : t.newVoice.startRecording}
            </Button>
          </div>
        </div>
      )}

      {step === "segment" && source && (
        <div className="new-voice-step">
          <div className="new-voice-source"><strong>{source.filename}</strong><span>{formatSeconds(source.duration_s)}</span></div>
          <WaveBars values={source.peaks} tone="original" direction="up" />
          <audio controls src={api.sourceAudioUrl(source.id)} />
          <div className="new-voice-trim">
            <label>{t.newVoice.start} <input type="range" min={0} max={Math.max(0, source.duration_s - MIN_REFERENCE_S)} step="0.1" value={segment.start_s} onChange={(event) => setSegment(moveStart(segment, Number(event.target.value), source.duration_s))} /></label>
            <label>{t.newVoice.end} <input type="range" min={MIN_REFERENCE_S} max={source.duration_s} step="0.1" value={segment.end_s} onChange={(event) => setSegment(moveEnd(segment, Number(event.target.value), source.duration_s))} /></label>
          </div>
          <p className="muted">{t.newVoice.segmentLength(formatSeconds(segment.end_s - segment.start_s), MIN_REFERENCE_S, MAX_REFERENCE_S)}</p>
          <div className="dialog-actions"><Button variant="subtle" onClick={() => setStep("audio")}>{t.common.back}</Button><Button variant="original" onClick={() => void acceptSegment()} disabled={busy}>{busy ? t.newVoice.transcribing : t.newVoice.useSegment}</Button></div>
        </div>
      )}

      {step === "text" && (
        <div className="new-voice-step">
          <LanguageSelect label={t.composer.language} value={language} options={languages} onChange={setLanguage} />
          <label className="field"><span>{t.newVoice.transcript}</span><textarea aria-label={t.newVoice.transcript} rows={6} value={transcript} onChange={(event) => setTranscript(event.target.value)} /></label>
          <p className="muted">{t.newVoice.transcriptHint}</p>
          <div className="dialog-actions"><Button variant="subtle" onClick={() => setStep("segment")}>{t.common.back}</Button><Button variant="original" onClick={() => setStep("save")} disabled={!transcript.trim()}>{t.newVoice.continue}</Button></div>
        </div>
      )}

      {step === "save" && (
        <div className="new-voice-step">
          <label className="field"><span>{t.voice.name}</span><input autoFocus aria-label={t.voice.name} maxLength={MAX_NAME_CHARS} value={name} onChange={(event) => setName(event.target.value)} /></label>
          <label className="new-voice-consent"><input type="checkbox" checked={consent} onChange={(event) => setConsent(event.target.checked)} /><span>{t.newVoice.consent}</span></label>
          <div className="dialog-actions"><Button variant="subtle" onClick={() => setStep("text")}>{t.common.back}</Button><Button variant="original" onClick={() => void save()} disabled={busy || !name.trim() || !consent}>{busy ? t.newVoice.saving : t.newVoice.save}</Button></div>
        </div>
      )}
    </Dialog>
  );
}
