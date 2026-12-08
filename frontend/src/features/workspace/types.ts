import type { UncertainWord } from "@/features/upload-manuscript/types/upload";
import type { WordSpot } from "./word-spots";

// One uncertain word: its line and where it starts in the line's text
export interface WordRef {
  lineN: number;
  start: number;
}

// One transcribed line of a manuscript page.
export interface TranscriptionLine {
  n: number;
  text: string; // current text (the original, or the user's correction)
  originalText: string | null; // the model's reading if the line was corrected, otherwise null
  charConfidences: number[] | null; // 0–1 per character of text; null = unknown
  uncertainWords: UncertainWord[] | null;
  wordSpots: WordSpot[]; // where the uncertain words are on the scan
  boundary: [number, number][];
}
