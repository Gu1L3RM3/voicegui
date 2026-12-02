import { useEffect, useState, type Dispatch, type SetStateAction } from "react";

/** State that survives a reload. If storage fails, it becomes plain state. */
export function usePersistentState<T>(
  key: string,
  initial: T,
  isValid: (value: unknown) => boolean,
): [T, Dispatch<SetStateAction<T>>] {
  const [value, setValue] = useState<T>(() => {
    const stored = readStored(key);
    return stored !== undefined && isValid(stored) ? (stored as T) : initial;
  });
  useEffect(() => writeStored(key, value), [key, value]);
  return [value, setValue];
}

export function readStored(key: string): unknown {
  try {
    const raw = localStorage.getItem(key);
    return raw === null ? undefined : JSON.parse(raw);
  } catch {
    return undefined;
  }
}

export function writeStored(key: string, value: unknown): void {
  try {
    localStorage.setItem(key, JSON.stringify(value));
  } catch {
    // Storage full or blocked: the preference just does not persist.
  }
}
