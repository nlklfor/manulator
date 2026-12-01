// How sure the recognition model (Kraken) was. The model gives a value from 0 to 1 for
// every character it reads; we show it per word, because the user corrects words.

// Below this value a word counts as uncertain: it is underlined and its line appears
// under "Needs review". 0.8 until the check task (#218) sets it from data.
export const UNCERTAIN_THRESHOLD = 0.8;
// Below this value a word is very uncertain (red tint and wavy underline)
export const VERY_UNCERTAIN_THRESHOLD = 0.5;

export type ConfidenceLevel = "sure" | "unsure" | "very-unsure";

export function confidenceLevel(value: number): ConfidenceLevel {
  if (value < VERY_UNCERTAIN_THRESHOLD) return "very-unsure";
  if (value < UNCERTAIN_THRESHOLD) return "unsure";
  return "sure";
}

export function wordConfidences(text: string, charConfidences: number[]): number[] {
  return [...text.matchAll(/\S+/g)].map((word) =>
    Math.min(...charConfidences.slice(word.index, word.index + word[0].length)),
  );
}
