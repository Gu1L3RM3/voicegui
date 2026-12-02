import { useRef, useState, type ReactNode } from "react";
import { useI18n } from "../i18n/useI18n";
import { toApiError } from "../ports/errors";
import { Button, type ButtonVariant } from "./Button";
import { Dialog } from "./Dialog";
import { ErrorNotice } from "./ErrorNotice";

interface Props {
  title: string;
  confirmLabel: string;
  variant?: ButtonVariant;
  children: ReactNode;
  onConfirm(): Promise<unknown> | void;
  onClose(): void;
}

export function ConfirmDialog({ title, confirmLabel, variant = "danger", children, onConfirm, onClose }: Props) {
  const { t } = useI18n();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const running = useRef(false);

  const confirm = async () => {
    if (running.current) return;
    running.current = true;
    setBusy(true);
    setError(null);
    try {
      await onConfirm();
      onClose();
    } catch (failure) {
      setError(toApiError(failure).message);
      running.current = false;
      setBusy(false);
    }
  };

  return (
    <Dialog title={title} onClose={() => !running.current && onClose()}>
      <p>{children}</p>
      {error && <ErrorNotice message={error} />}
      <div className="dialog-actions">
        <Button variant="subtle" autoFocus onClick={onClose} disabled={busy}>
          {t.common.cancel}
        </Button>
        <Button variant={variant} onClick={() => void confirm()} disabled={busy}>
          {confirmLabel}
        </Button>
      </div>
    </Dialog>
  );
}
