import type { TranscribedLine } from "@/features/upload-manuscript/types/upload";
import type { ProcessResultData } from "./api/process-manuscript";
import type { TranscriptionLine } from "./types";
import { findWordSpots } from "./word-spots";

// Saved lines -> displayed lines, in reading order (the order of the detected lines)
export function toTranscriptionLines(
  transcription: TranscribedLine[] | null | undefined,
): TranscriptionLine[] {
  if (!transcription) return [];
  return [...transcription]
    .sort((a, b) => a.index - b.index)
    .map((line) => {
      const isCorrected = line.original_text != null;
      const uncertainWords = isCorrected ? null : (line.uncertain_words ?? null);
      return {
        n: line.index + 1,
        text: line.text,
        originalText: line.original_text ?? null,
        charConfidences:
          !isCorrected && line.char_confidences?.length === line.text.length
            ? line.char_confidences
            : null,
        uncertainWords,
        wordSpots: findWordSpots(line, uncertainWords ?? []),
        boundary: line.boundary ?? [],
      };
    });
}

export function hasUncertainWords(line: TranscriptionLine): boolean {
  return line.uncertainWords !== null && line.uncertainWords.length > 0;
}

export function isConfidenceMissing(lines: TranscriptionLine[]): boolean {
  return lines.some(
    (l) => l.uncertainWords === null && l.originalText === null && l.text.trim() !== "",
  );
}

export function mergeProcessResult(data: ProcessResultData): TranscribedLine[] {
  const positions = new Map((data["Detect Lines"]?.lines ?? []).map((l) => [l.index, l]));
  return (data.Transcribe?.lines ?? []).map((line) => ({
    ...positions.get(line.index),
    ...line,
  }));
}
