import type { TranscribedLine } from "@/features/upload-manuscript/types/upload";
import type { ProcessResultData } from "./api/process-manuscript";
import type { TranscriptionLine } from "./types";

// Characters below this confidence are marked as uncertain (to be checked in #221)
export const LOW_CONFIDENCE = 0.8;

// Saved lines -> displayed lines, in reading order (the order of the detected lines)
export function toTranscriptionLines(
  transcription: TranscribedLine[] | null | undefined,
): TranscriptionLine[] {
  if (!transcription) return [];
  return [...transcription]
    .sort((a, b) => a.index - b.index)
    .map((line) => {
      // A corrected line is not Kraken's text anymore, so it gets no confidence
      const corrected = line.original_text != null;
      return {
        n: line.index + 1,
        text: line.text,
        originalText: line.original_text ?? null,
        confidence: corrected || line.confidence == null ? null : Math.round(line.confidence * 100),
        lowConfWords: corrected ? [] : uncertainWords(line.text, line.char_confidences),
        boundary: line.boundary ?? [],
      };
    });
}

// Indexes of the words that contain a character below LOW_CONFIDENCE
export function uncertainWords(text: string, charConfidences: number[] | undefined): number[] {
  if (!charConfidences || charConfidences.length !== text.length) return [];
  return [...text.matchAll(/\S+/g)].flatMap((word, wordIndex) =>
    charConfidences.slice(word.index, word.index + word[0].length).some((c) => c < LOW_CONFIDENCE)
      ? [wordIndex]
      : [],
  );
}

export function mergeProcessResult(data: ProcessResultData): TranscribedLine[] {
  const positions = new Map((data["Detect Lines"]?.lines ?? []).map((l) => [l.index, l]));
  return (data.Transcribe?.lines ?? []).map((line) => ({
    ...positions.get(line.index),
    ...line,
  }));
}
