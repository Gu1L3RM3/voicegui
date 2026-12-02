import { Plus, Upload } from "lucide-react";
import { useI18n } from "../../i18n/useI18n";
import { Button } from "../../ui/Button";
import { MirrorMark } from "../../ui/MirrorMark";

export function EmptyStudio({ onNewVoice, onImport }: { onNewVoice(): void; onImport(): void }) {
  const { t } = useI18n();
  return (
    <div className="empty">
      <MirrorMark className="empty-mark" />
      <h1>{t.empty.title}</h1>
      <p>{t.empty.body}</p>
      <div className="empty-actions">
        <Button variant="original" size="lg" onClick={onNewVoice}>
          <Plus size={18} aria-hidden="true" />
          {t.empty.create}
        </Button>
        <Button size="lg" onClick={onImport}>
          <Upload size={18} aria-hidden="true" />
          {t.empty.import}
        </Button>
      </div>
    </div>
  );
}
