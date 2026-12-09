import type { LibraryEntry } from "@/features/upload-manuscript/types/upload";

export interface TextExport {
  kind: "transcription" | "translation" | "summary";
  label: string;
  fileName: string;
  text: string;
}

function fileStem(name: string): string {
  return (
    name
      .replace(/\.(jpe?g|png|tiff?|webp|pdf|jp2)$/i, "")
      .replace(/[<>:"/\\|?*]/g, "-")
      .replace(/\p{Cc}/gu, "")
      .trim()
      .slice(0, 120)
      .replace(/[. ]+$/g, "") || "manuscript"
  );
}

function orderedText(lines: { index: number; text: string }[]): string {
  return [...lines]
    .sort((a, b) => a.index - b.index)
    .map((line) => line.text)
    .join("\n");
}

// Export the saved text, including accepted corrections, in reading order.
// Pending suggestions and edits that have not been saved are not included.
export function getTextExports(entry: LibraryEntry): TextExport[] {
  const stem = fileStem(entry.fileName);
  const available: { kind: TextExport["kind"]; label: string; text: string }[] = [
    {
      kind: "transcription",
      label: "Transcription",
      text: orderedText(entry.transcription ?? []),
    },
    {
      kind: "translation",
      label: "Translation",
      text: orderedText(entry.translation?.lines ?? []),
    },
    { kind: "summary", label: "Summary", text: entry.summary ?? "" },
  ];

  return available
    .filter(({ text }) => text.trim().length > 0)
    .map(({ kind, label, text }) => ({
      kind,
      label,
      fileName: `${stem}-${kind}.txt`,
      text: text.endsWith("\n") ? text : `${text}\n`,
    }));
}

export function downloadTextExport(file: TextExport): void {
  downloadBlob(file.fileName, new Blob([file.text], { type: "text/plain;charset=utf-8" }));
}

export function pdfFileName(title: string): string {
  return `${fileStem(title)}.pdf`;
}

export function downloadBlob(fileName: string, blob: Blob): void {
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = fileName;
  document.body.appendChild(link);
  try {
    link.click();
  } finally {
    link.remove();
    // Let the browser start reading the blob before releasing it.
    window.setTimeout(() => URL.revokeObjectURL(url), 1000);
  }
}
