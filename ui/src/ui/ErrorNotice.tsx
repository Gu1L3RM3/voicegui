import { CircleAlert, X } from "lucide-react";
import type { ReactNode } from "react";
import { useI18n } from "../i18n/useI18n";
import { IconButton } from "./IconButton";

interface Props {
  message: string;
  /** What the person can do now. */
  children?: ReactNode;
  onDismiss?(): void;
}

export function ErrorNotice({ message, children, onDismiss }: Props) {
  const { t } = useI18n();
  return (
    <div className="notice notice-error" role="alert">
      <CircleAlert size={18} aria-hidden="true" />
      <p>{message}</p>
      {children && <div className="notice-actions">{children}</div>}
      {onDismiss && <IconButton label={t.common.dismiss} icon={<X size={16} />} onClick={onDismiss} />}
    </div>
  );
}
