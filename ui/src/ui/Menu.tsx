import { useEffect, useRef, useState, type KeyboardEvent, type ReactNode } from "react";
import "./overlay.css";

export interface MenuItem {
  label: string;
  onSelect(): void;
  icon?: ReactNode;
  hint?: string;
  danger?: boolean;
}

interface Props {
  label: string;
  trigger: ReactNode;
  items: MenuItem[];
  triggerClassName?: string;
  note?: ReactNode;
  opens?: "down" | "up";
  disabled?: boolean;
}

/** A button that reveals a short list of actions. */
export function Menu({ label, trigger, items, triggerClassName = "icon-button", note, opens = "down", disabled }: Props) {
  const [open, setOpen] = useState(false);
  const root = useRef<HTMLDivElement>(null);
  const button = useRef<HTMLButtonElement>(null);
  const options = () => [...root.current!.querySelectorAll<HTMLButtonElement>(".menu-item")];

  useEffect(() => {
    if (!open) return;
    options()[0]?.focus();
    const outside = (event: Event) => {
      if (!root.current?.contains(event.target as Node)) setOpen(false);
    };
    document.addEventListener("pointerdown", outside);
    return () => document.removeEventListener("pointerdown", outside);
  }, [open]);

  const close = () => {
    setOpen(false);
    button.current?.focus();
  };

  const onKeyDown = (event: KeyboardEvent) => {
    if (!open) return;
    if (event.key === "Escape") {
      event.stopPropagation();
      close();
    } else if (event.key === "ArrowDown" || event.key === "ArrowUp") {
      event.preventDefault();
      const list = options();
      const step = event.key === "ArrowDown" ? 1 : -1;
      const at = list.indexOf(document.activeElement as HTMLButtonElement);
      list[(at + step + list.length) % list.length]?.focus();
    } else if (event.key === "Tab") {
      setOpen(false);
    }
  };

  return (
    <div className="menu" ref={root} onKeyDown={onKeyDown}>
      <button
        ref={button}
        type="button"
        className={triggerClassName}
        aria-label={label}
        title={label}
        aria-haspopup="true"
        aria-expanded={open}
        disabled={disabled}
        onClick={() => setOpen((value) => !value)}
      >
        {trigger}
      </button>
      {open && (
        <div className={`menu-list menu-${opens}`} role="group" aria-label={label}>
          {note && <p className="menu-note">{note}</p>}
          {items.map((item) => (
            <button
              key={item.label}
              type="button"
              className={item.danger ? "menu-item menu-item-danger" : "menu-item"}
              onClick={() => {
                // Focus returns to the trigger before the action, so a dialog knows where to give it back.
                close();
                item.onSelect();
              }}
            >
              {item.icon}
              <span>{item.label}</span>
              {item.hint && <span className="menu-hint">{item.hint}</span>}
            </button>
          ))}
        </div>
      )}
    </div>
  );
}
