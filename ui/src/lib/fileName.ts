const MAX_STEM = 48;

export function fileName(title: string, extension: string): string {
  const stem = [...title.replace(/[\\/:*?"<>|\u0000-\u001f]/g, " ")]
    .join("")
    .replace(/\s+/g, " ")
    .replace(/^[.\s]+/, "")
    .slice(0, MAX_STEM)
    .replace(/[.\s]+$/, "");
  return `${stem || "voicegui"}.${extension}`;
}
