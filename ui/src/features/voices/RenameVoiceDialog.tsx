import { useState, type FormEvent } from "react";
import { useI18n } from "../../i18n/useI18n";
import { MAX_NAME_CHARS } from "../../lib/limits";
import { toApiError } from "../../ports/errors";
import { Button } from "../../ui/Button";
import { Dialog } from "../../ui/Dialog";
import { ErrorNotice } from "../../ui/ErrorNotice";

interface Props {
  current: string;
  onRename(name: string): Promise<unknown>;
  onClose(): void;
}

export function RenameVoiceDialog({ current, onRename, onClose }: Props) {
  const { t } = useI18n();
  const [name, setName] = useState(current);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (busy || !name.trim()) return;
    setBusy(true);
    try {
      await onRename(name.trim());
      onClose();
    } catch (failure) {
      setError(toApiError(failure).message);
      setBusy(false);
    }
  };

  return (
    <Dialog title={t.voice.renameTitle} onClose={onClose}>
      <form className="dialog-form" onSubmit={submit}>
        <label className="field">
          <span>{t.voice.name}</span>
          <input
            autoFocus
            value={name}
            maxLength={MAX_NAME_CHARS}
            onFocus={(event) => event.target.select()}
            onChange={(event) => setName(event.target.value)}
          />
        </label>
        {error && <ErrorNotice message={error} />}
        <div className="dialog-actions">
          <Button variant="subtle" onClick={onClose}>
            {t.common.cancel}
          </Button>
          <Button type="submit" variant="original" disabled={busy || !name.trim()}>
            {t.voice.saveName}
          </Button>
        </div>
      </form>
    </Dialog>
  );
}
