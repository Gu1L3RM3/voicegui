/** Same count as the engine: text without surrounding spaces, measured in code points. */
export function textLength(text: string): number {
  return [...text.trim()].length;
}

export function excerpt(text: string, max: number): string {
  const chars = [...text.replace(/\s+/g, " ").trim()];
  return chars.length <= max ? chars.join("") : `${chars.slice(0, max - 1).join("").trimEnd()}…`;
}
