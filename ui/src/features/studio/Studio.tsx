import { useCallback, useRef, useState, type ChangeEvent, type SyntheticEvent } from "react";
import { useServices } from "../../app/services";
import { useI18n } from "../../i18n/useI18n";
import { fileName } from "../../lib/fileName";
import { MAX_SPEED, MIN_SPEED } from "../../lib/limits";
import { excerpt } from "../../lib/text";
import { usePersistentState } from "../../lib/usePersistentState";
import type { Diagnostics, Generation, Language, Voice } from "../../ports/apiClient";
import { toApiError } from "../../ports/errors";
import { Button } from "../../ui/Button";
import { ConfirmDialog } from "../../ui/ConfirmDialog";
import { ErrorNotice } from "../../ui/ErrorNotice";
import { Toast, useToast } from "../../ui/Toast";
import { Composer } from "../composer/Composer";
import { DiagnosticsDialog } from "../diagnostics/DiagnosticsDialog";
import { NewVoiceDialog } from "../newVoice/NewVoiceDialog";
import { useDiagnostics } from "../diagnostics/useDiagnostics";
import { PlayerDock } from "../player/PlayerDock";
import { Rail } from "../rail/Rail";
import { RenameVoiceDialog } from "../voices/RenameVoiceDialog";
import { VoiceHeader } from "../voices/VoiceHeader";
import { EmptyStudio } from "./EmptyStudio";
import { useFileDropGuard } from "./useFileDropGuard";
import { useLibrary } from "./useLibrary";
import { useSaving } from "./useSaving";
import { useSpeech } from "./useSpeech";
import "./studio.css";

type Pending =
  | { kind: "rename-voice"; voice: Voice }
  | { kind: "delete-voice"; voice: Voice }
  | { kind: "delete-generation"; generation: Generation }
  | { kind: "reuse-text"; generation: Generation };

const isString = (value: unknown) => typeof value === "string";
const isSpeed = (value: unknown) => typeof value === "number" && value >= MIN_SPEED && value <= MAX_SPEED;

const randomSeed = (other: number) => {
  const seed = Math.floor(Math.random() * 2 ** 31);
  return seed === other ? (seed + 1) % 2 ** 31 : seed;
};

/** One audio at a time: whatever starts playing silences the others. */
function silenceOthers(event: SyntheticEvent) {
  document.querySelectorAll("audio").forEach((other) => {
    if (other !== event.target) other.pause();
  });
}

export function Studio({ initialDiagnostics }: { initialDiagnostics: Diagnostics }) {
  const { api } = useServices();
  const { t, locale } = useI18n();
  const { library, languages, error: libraryError, reload } = useLibrary();
  const diagnostics = useDiagnostics(initialDiagnostics);
  const { message, notify } = useToast();
  const [error, setError] = useState<string | null>(null);
  const [voiceId, setVoiceId] = usePersistentState<string | null>("voicegui.voice", null, isString);
  const [draft, setDraft] = usePersistentState("voicegui.draft", "", isString);
  const [language, setLanguage] = usePersistentState<Language>("voicegui.language", locale, isString);
  const [speed, setSpeed] = usePersistentState("voicegui.speed", 1, isSpeed);
  const [generationId, setGenerationId] = useState<string | null>(null);
  const [fresh, setFresh] = useState<Generation | null>(null);
  const [autoPlay, setAutoPlay] = useState<{ id: string; token: number } | null>(null);
  const [pending, setPending] = useState<Pending | null>(null);
  const [creatingVoice, setCreatingVoice] = useState(false);
  const importInput = useRef<HTMLInputElement>(null);
  useFileDropGuard();

  const voices = library?.voices ?? [];
  const history = library?.generations ?? [];
  // A freshly generated speech shows up before the list is reloaded.
  const generations = fresh && !history.some((g) => g.id === fresh.id) ? [fresh, ...history] : history;
  const voice = voices.find((v) => v.id === voiceId) ?? voices[0] ?? null;
  const generation = generations.find((g) => g.id === generationId) ?? null;

  const { refresh } = diagnostics;
  const afterSpeech = useCallback(() => {
    void reload();
    void refresh();
  }, [reload, refresh]);
  const showResult = useCallback(
    (result: Generation) => {
      setFresh(result);
      setGenerationId(result.id);
      setVoiceId(result.voice_id);
      setAutoPlay((last) => ({ id: result.id, token: (last?.token ?? 0) + 1 }));
    },
    [setVoiceId],
  );
  const { speech, start, cancel, dismiss } = useSpeech(showResult, afterSpeech);
  const { save } = useSaving(notify, setError);

  const selectVoice = (id: string) => {
    setVoiceId(id);
    if (generation && generation.voice_id !== id) setGenerationId(null);
  };

  const selectGeneration = (chosen: Generation) => {
    setGenerationId(chosen.id);
    if (voices.some((v) => v.id === chosen.voice_id)) setVoiceId(chosen.voice_id);
  };

  const speak = () => {
    if (voice) void start({ voice_id: voice.id, text: draft.trim(), language });
  };

  const regenerate = (from: Generation) => {
    selectGeneration(from);
    void start({ voice_id: from.voice_id, text: from.text, language: from.language, seed: randomSeed(from.seed) });
  };

  const reuse = (from: Generation) => {
    setDraft(from.text);
    setLanguage(from.language);
  };

  const askReuse = (from: Generation) => {
    if (draft.trim() && draft.trim() !== from.text) setPending({ kind: "reuse-text", generation: from });
    else reuse(from);
  };

  const importVoice = async (event: ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0];
    event.target.value = "";
    if (!file) return;
    setError(null);
    try {
      const imported = await api.importVoice(file);
      await reload();
      selectVoice(imported.id);
      notify(t.studio.imported(imported.name));
    } catch (failure) {
      setError(toApiError(failure).message);
    }
  };

  const exportVoice = (target: Voice) =>
    void save({
      suggestedName: fileName(target.name, "voicegui"),
      extension: "voicegui",
      description: t.studio.packageDescription,
      writeTo: (destination) => api.saveVoicePackage(target.id, destination),
      downloadUrl: () => api.voicePackageUrl(target.id),
    });

  const openImport = () => importInput.current?.click();
  const closePending = () => setPending(null);
  const openNewVoice = () => setCreatingVoice(true);
  const job = speech.status === "working" ? speech.job : null;
  const dockVoice =
    speech.status === "working"
      ? (voices.find((v) => v.id === speech.request.voice_id) ?? null)
      : generation
        ? (voices.find((v) => v.id === generation.voice_id) ?? null)
        : voice;

  return (
    <>
      <div className="studio" onPlayCapture={silenceOthers}>
        <Rail
          voices={voices}
          generations={generations}
          storage={library?.storage ?? null}
          voiceId={voice?.id ?? null}
          generationId={generationId}
          engine={{ diagnostics: diagnostics.diagnostics, job, onOpen: diagnostics.show }}
          onSelectVoice={selectVoice}
          onSelectGeneration={selectGeneration}
          onNewVoice={openNewVoice}
          onImport={openImport}
        />

        <main className="stage">
          {libraryError && (
            <ErrorNotice message={libraryError}>
              <Button onClick={() => void reload()}>{t.common.retry}</Button>
            </ErrorNotice>
          )}
          {error && <ErrorNotice message={error} onDismiss={() => setError(null)} />}
          {!library && !libraryError && (
            <p className="muted" role="status">
              {t.studio.loadingVoices}
            </p>
          )}
          {library && !voice && <EmptyStudio onNewVoice={openNewVoice} onImport={openImport} />}
          {voice && (
            <>
              <VoiceHeader
                voice={voice}
                languages={languages}
                onRename={() => setPending({ kind: "rename-voice", voice })}
                onExport={() => exportVoice(voice)}
                onDelete={() => setPending({ kind: "delete-voice", voice })}
              />
              <Composer
                voice={voice}
                text={draft}
                onText={(text) => {
                  setDraft(text);
                  if (speech.status === "cancelled") dismiss();
                }}
                language={language}
                languages={languages}
                onLanguage={setLanguage}
                speed={speed}
                onSpeed={setSpeed}
                speech={speech}
                onSpeak={speak}
                onCancel={cancel}
                onRetry={() => speech.status === "failed" && void start(speech.request)}
                onDismiss={dismiss}
                onDiagnostics={diagnostics.show}
              />
            </>
          )}
        </main>

        {(voice || generation) && (
          <PlayerDock
            voice={dockVoice}
            generation={generation}
            speech={speech}
            speed={speed}
            autoPlay={autoPlay}
            onSave={(request) => void save(request)}
            onRegenerate={regenerate}
            onReuse={askReuse}
            onDelete={(target) => setPending({ kind: "delete-generation", generation: target })}
            onError={setError}
          />
        )}

        <input
          ref={importInput}
          type="file"
          accept=".voicegui"
          hidden
          aria-label={t.studio.importLabel}
          onChange={importVoice}
        />
      </div>

      <Toast message={message} />

      {diagnostics.open && (
        <DiagnosticsDialog
          diagnostics={diagnostics.diagnostics}
          checking={diagnostics.checking}
          error={diagnostics.error}
          closeLabel={diagnostics.firstRun ? t.studio.getStarted : t.common.close}
          onRecheck={() => void diagnostics.recheck()}
          onClose={diagnostics.close}
        />
      )}

      {creatingVoice && (
        <NewVoiceDialog
          languages={languages}
          onClose={() => setCreatingVoice(false)}
          onCreated={async (id) => {
            await reload();
            setVoiceId(id);
            setCreatingVoice(false);
            notify(t.studio.created);
          }}
        />
      )}

      {pending?.kind === "rename-voice" && (
        <RenameVoiceDialog
          current={pending.voice.name}
          onClose={closePending}
          onRename={async (name) => {
            await api.renameVoice(pending.voice.id, name);
            await reload();
          }}
        />
      )}
      {pending?.kind === "delete-voice" && (
        <ConfirmDialog
          title={t.studio.deleteVoiceTitle(pending.voice.name)}
          confirmLabel={t.voice.delete}
          onClose={closePending}
          onConfirm={async () => {
            await api.deleteVoice(pending.voice.id);
            await reload();
          }}
        >
          {t.studio.deleteVoiceBody}
        </ConfirmDialog>
      )}
      {pending?.kind === "delete-generation" && (
        <ConfirmDialog
          title={t.studio.deleteSpeechTitle}
          confirmLabel={t.studio.deleteSpeech}
          onClose={closePending}
          onConfirm={async () => {
            await api.deleteGeneration(pending.generation.id);
            setFresh(null);
            setGenerationId(null);
            await reload();
          }}
        >
          {t.studio.deleteSpeechBody(excerpt(pending.generation.text, 80))}
        </ConfirmDialog>
      )}
      {pending?.kind === "reuse-text" && (
        <ConfirmDialog
          title={t.studio.replaceTitle}
          confirmLabel={t.studio.replace}
          variant="neutral"
          onClose={closePending}
          onConfirm={() => reuse(pending.generation)}
        >
          {t.studio.replaceBody(excerpt(pending.generation.text, 80))}
        </ConfirmDialog>
      )}
    </>
  );
}
