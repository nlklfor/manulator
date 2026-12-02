// How sure the recognition model (Kraken) was. The model gives a value from 0 to 1 for
// every character it reads; we show it per word, because the user corrects words.

// Below this value a word counts as uncertain: its line appears under "Needs review",
// the correction model checks it, and "Highlight uncertain words" marks it.
export const UNCERTAIN_THRESHOLD = 0.5;

export function isUncertain(value: number): boolean {
  return value < UNCERTAIN_THRESHOLD;
}

export function wordConfidences(text: string, charConfidences: number[]): number[] {
  return [...text.matchAll(/\S+/g)].map((word) =>
    Math.min(...charConfidences.slice(word.index, word.index + word[0].length)),
  );
}
