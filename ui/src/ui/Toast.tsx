import { Check } from "lucide-react";
import { useCallback, useEffect, useState } from "react";

const VISIBLE_MS = 6000;

export function useToast() {
  const [toast, setToast] = useState<{ message: string; id: number } | null>(null);
  const notify = useCallback((message: string) => setToast((last) => ({ message, id: (last?.id ?? 0) + 1 })), []);
  useEffect(() => {
    if (!toast) return;
    const timer = setTimeout(() => setToast(null), VISIBLE_MS);
    return () => clearTimeout(timer);
  }, [toast]);
  return { message: toast?.message ?? null, notify };
}

/** The region always exists, so the screen reader announces what enters it. */
export function Toast({ message }: { message: string | null }) {
  return (
    <div className="toast-region" aria-live="polite">
      {message && (
        <p className="toast">
          <Check size={16} aria-hidden="true" />
          {message}
        </p>
      )}
    </div>
  );
}
