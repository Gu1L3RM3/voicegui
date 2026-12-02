import { CircleAlert, CircleCheck } from "lucide-react";
import { useI18n } from "../../i18n/useI18n";
import type { Diagnostics } from "../../ports/apiClient";
import { Button } from "../../ui/Button";
import { Dialog } from "../../ui/Dialog";
import { ErrorNotice } from "../../ui/ErrorNotice";
import "./diagnostics.css";

interface Props {
  diagnostics: Diagnostics;
  checking: boolean;
  error: string | null;
  closeLabel: string;
  onRecheck(): void;
  onClose(): void;
}

export function DiagnosticsDialog({ diagnostics, checking, error, closeLabel, onRecheck, onClose }: Props) {
  const { t } = useI18n();
  const failing = diagnostics.checks.filter((check) => !check.ok).length;
  const summary = failing === 0 ? t.diagnostics.allGood : t.diagnostics.attention(failing);
  // Problems come first.
  const checks = [...diagnostics.checks].sort((a, b) => Number(a.ok) - Number(b.ok));

  return (
    <Dialog title={t.diagnostics.title} onClose={onClose} wide>
      <p role="status">{summary}</p>
      {diagnostics.fake && (
        <p className="diagnostics-demo">{t.diagnostics.demo}</p>
      )}
      {error && <ErrorNotice message={error} />}
      <ul className="diagnostics-list">
        {checks.map((check) => (
          <li
            key={check.id}
            className={check.ok ? "diagnostics-item" : "diagnostics-item diagnostics-failed"}
            aria-label={t.diagnostics.itemState(check.label, check.ok)}
          >
            {check.ok ? <CircleCheck size={18} aria-hidden="true" /> : <CircleAlert size={18} aria-hidden="true" />}
            <div>
              <strong>{check.label}</strong>
              <span className="muted">{check.detail}</span>
              {!check.ok && check.fix && (
                <p className="diagnostics-fix">
                  {t.diagnostics.howToFix} <code>{check.fix}</code>
                </p>
              )}
            </div>
          </li>
        ))}
      </ul>
      <div className="dialog-actions">
        <Button variant="subtle" onClick={onRecheck} disabled={checking}>
          {checking ? t.diagnostics.checking : t.diagnostics.recheck}
        </Button>
        <Button variant="neutral" autoFocus onClick={onClose}>
          {closeLabel}
        </Button>
      </div>
    </Dialog>
  );
}
