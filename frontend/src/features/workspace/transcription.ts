import type { TranscribedLine } from "@/features/upload-manuscript/types/upload";
import type { ProcessResultData } from "./api/process-manuscript";
import { confidenceLevel, wordConfidences } from "./confidence";
import type { TranscriptionLine } from "./types";

// Saved lines -> displayed lines, in reading order (the order of the detected lines)
export function toTranscriptionLines(
  transcription: TranscribedLine[] | null | undefined,
): TranscriptionLine[] {
  if (!transcription) return [];
  return [...transcription]
    .sort((a, b) => a.index - b.index)
    .map((line) => {
      const isCorrected = line.original_text != null;
      const words =
        !isCorrected && line.char_confidences?.length === line.text.length
          ? wordConfidences(line.text, line.char_confidences)
          : null;
      return {
        n: line.index + 1,
        text: line.text,
        originalText: line.original_text ?? null,
        confidence:
          !isCorrected && typeof line.confidence === "number"
            ? Math.round(line.confidence * 100)
            : null,
        wordConfidences: words,
        lowConfWords: (words ?? []).flatMap((value, i) =>
          confidenceLevel(value) === "sure" ? [] : [i],
        ),
        boundary: line.boundary ?? [],
      };
    });
}

export function mergeProcessResult(data: ProcessResultData): TranscribedLine[] {
  const positions = new Map((data["Detect Lines"]?.lines ?? []).map((l) => [l.index, l]));
  return (data.Transcribe?.lines ?? []).map((line) => ({
    ...positions.get(line.index),
    ...line,
  }));
}
