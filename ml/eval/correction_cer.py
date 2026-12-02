"""Test the correction model: does it reduce the mistakes in Kraken's text? (#236)

Corrects 100 Latin lines where we know the correct text (ml/test_set/correction_lines.csv)
and compares the share of wrong characters (CER) before and after.

How to run (from ml/):
    uv run python -m eval.correction_cer
"""

import csv
from pathlib import Path

from app.config import settings
from services.correction import correct_line, load_correction_model, string_edit_distance

LINES_FILE = Path(__file__).resolve().parents[1] / "test_set" / "correction_lines.csv"


def mistakes(text: str, correct: str) -> int:
    """How many characters must be changed to turn text into the correct text."""
    return len(string_edit_distance(text, correct))


def main():
    model, tokenizer = load_correction_model(settings.correction_model)
    with LINES_FILE.open(encoding="utf-8") as file:
        lines = list(csv.DictReader(file))

    before = after = length = 0
    for line in lines:
        corrected = correct_line(line["kraken"], model, tokenizer)
        before += mistakes(line["kraken"], line["text_full"])
        after += mistakes(corrected, line["text_full"])
        length += len(line["text_full"])

    print(f"CER before correction: {before / length * 100:.1f} %")
    print(f"CER after correction:  {after / length * 100:.1f} %")


if __name__ == "__main__":
    main()
