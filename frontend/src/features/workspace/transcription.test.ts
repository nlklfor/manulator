import { describe, expect, it } from "vitest";
import { toTranscriptionLines, uncertainWords } from "./transcription";

describe("toTranscriptionLines", () => {
  it("shows Kraken's confidence as a percentage and underlines uncertain words", () => {
    const [line] = toTranscriptionLines([
      {
        index: 0,
        text: "In nomine",
        confidence: 0.874,
        char_confidences: [0.9, 0.9, 0.9, 0.9, 0.5, 0.9, 0.9, 0.9, 0.9],
      },
    ]);

    expect(line.confidence).toBe(87);
    expect(line.lowConfWords).toEqual([1]);
  });

  it("shows no confidence for a line the user corrected", () => {
    const [line] = toTranscriptionLines([
      {
        index: 0,
        text: "domini",
        original_text: "dornini",
        confidence: 0.6,
        char_confidences: [0.5, 0.5, 0.5, 0.5, 0.5, 0.5, 0.5],
      },
    ]);

    expect(line.confidence).toBeNull();
    expect(line.lowConfWords).toEqual([]);
  });

  it("loads an old transcription without confidences", () => {
    const [line] = toTranscriptionLines([{ index: 0, text: "In nomine" }]);

    expect(line.confidence).toBeNull();
    expect(line.lowConfWords).toEqual([]);
  });
});

describe("uncertainWords", () => {
  it("finds every word with a character below the threshold", () => {
    expect(uncertainWords("a bc d", [0.5, 0.9, 0.9, 0.7, 0.9, 0.9])).toEqual([0, 1]);
  });

  it("ignores confidences that do not match the text", () => {
    expect(uncertainWords("abc", [0.1])).toEqual([]);
  });
});
