"""Is Kraken's confidence reliable? Do the words marked uncertain really contain its mistakes? (#221)

Kraken gives each character it reads a confidence between 0 and 1. The app marks a word as
uncertain when one of its characters is below 0.5 (backend/app/services/confidence.py), and
underlines it so the user checks it first. This script tests that on the frozen test set from #124
(ml/test_set/test_lines.csv, 9,493 lines whose correct text we know):

1. Kraken reads every line, the same way as in the app (read_line in services/transcription.py).
   The line images are downloaded from Hugging Face the first time (about 3.3 GB, kept in the
   Hugging Face cache). The readings are saved, so a second run only does the counting.
2. Kraken's text is lined up with the correct text (string_edit_distance), so we know which
   characters Kraken got wrong.
3. For several thresholds it counts how much of the text is marked uncertain and how many of
   Kraken's mistakes are inside the uncertain words.
4. A reliability diagram shows, for each confidence group, how often Kraken was really right.

How to run (from ml/):
    uv run python -m eval.confidence_check               # all 9,493 lines
    uv run python -m eval.confidence_check --lines 300   # a quick try on the first 300 lines

Results are saved in results/confidence_check/ (not in Git).
"""

import argparse
import csv
import io
import json
import re
import unicodedata
from collections import defaultdict
from pathlib import Path

import pyarrow.parquet as pq
from huggingface_hub import hf_hub_download
from kraken.lib import models
from PIL import Image

from services.correction import string_edit_distance
from services.hf_models import best_device
from services.transcription import download_model, read_line

ML_DIR = Path(__file__).resolve().parents[1]
LINES_FILE = ML_DIR / "test_set" / "test_lines.csv"
RESULTS_DIR = ML_DIR / "results" / "confidence_check"
READINGS_FILE = RESULTS_DIR / "readings.jsonl"  # one line per test line: Kraken's text and confidences

THRESHOLDS = [0.3, 0.5, 0.7, 0.9]  # 0.5 is the one the app uses
APP_THRESHOLD = 0.5
WORD = re.compile(r"\S+")  # same as the backend: a word is a group of characters between spaces

# Where the line images are on Hugging Face. The test set ids look like
# "tridis:test-00000-of-00003.parquet:17" (dataset, file, row in the file).
SOURCES = {
    "tridis": ("magistermilitum/Tridis", "data/", "image"),
    "catmus": ("CATMuS/medieval", "test/", "im"),
}


# ---------- 1. Read the lines with Kraken ----------


def load_test_lines(limit: int | None) -> list[dict]:
    with LINES_FILE.open(encoding="utf-8") as file:
        lines = list(csv.DictReader(file))
    return lines[:limit] if limit else lines


def line_images(lines: list[dict]):
    """Yields (line, image) for each test line, one Hugging Face file at a time."""
    by_file = defaultdict(list)
    for line in lines:
        dataset, file_name, row = line["id"].split(":")
        by_file[(dataset, file_name)].append((int(row), line))

    for (dataset, file_name), rows in by_file.items():
        repo, folder, column = SOURCES[dataset]
        path = hf_hub_download(repo, folder + file_name, repo_type="dataset")
        images = pq.read_table(path, columns=[column]).column(column)
        for row, line in rows:
            image = images[row].as_py()
            if isinstance(image, dict):  # CATMuS keeps the image as {"bytes": ..., "path": ...}
                image = image["bytes"]
            yield line, Image.open(io.BytesIO(image))


def read_all(lines: list[dict]) -> dict[str, dict]:
    """Kraken's text and confidences for each line, read now or loaded from an earlier run."""
    readings = {}
    if READINGS_FILE.exists():
        with READINGS_FILE.open(encoding="utf-8") as file:
            for row in file:
                reading = json.loads(row)
                readings[reading["id"]] = reading

    missing = [line for line in lines if line["id"] not in readings]
    if missing:
        print(f"Reading {len(missing)} lines with Kraken ({len(readings)} already read)")
        model = models.load_any(str(download_model()), device=best_device(needed_gb=1))
        RESULTS_DIR.mkdir(parents=True, exist_ok=True)
        with READINGS_FILE.open("a", encoding="utf-8") as file:
            for count, (line, image) in enumerate(line_images(missing), start=1):
                text, confidences = read_line(model, image)
                reading = {"id": line["id"], "text": text, "confidences": confidences}
                readings[line["id"]] = reading
                file.write(json.dumps(reading, ensure_ascii=False) + "\n")
                if count % 250 == 0:
                    print(f"  {count} / {len(missing)}")
    return readings


# ---------- 2. Which characters did Kraken get wrong? ----------


def mistakes_per_character(text: str, correct: str) -> list[int]:
    """How many mistakes belong to each character of Kraken's text.

    A wrong or extra character is a mistake on that character. A missing character has no
    place in Kraken's text, so it counts for the character next to it.
    The total is the number of mistakes used for the CER.
    """
    counts = [0] * len(text)
    for change in string_edit_distance(text, correct):
        if not text:
            break  # Kraken read nothing: no character to give the mistakes to
        position = min(change["start"], len(text) - 1)
        if change["type"] == "insertion" and text[position] == " " and position > 0:
            position -= 1  # a missing letter at the end of a word belongs to that word
        counts[position] += 1
    return counts


def word_of_each_character(text: str) -> list[int]:
    """The number of the word each character belongs to. A space belongs to the word before it."""
    words = [-1] * len(text)
    for number, word in enumerate(WORD.finditer(text)):
        for position in range(word.start(), word.end()):
            words[position] = number
    last = 0
    for position, word in enumerate(words):
        if word == -1:
            words[position] = last
        else:
            last = word
    return words


# ---------- 3. Count ----------


def check(lines: list[dict], readings: dict[str, dict]) -> dict:
    totals = {"lines": 0, "characters": 0, "correct_length": 0, "mistakes": 0, "unread_mistakes": 0,
              "left_out": 0}
    per_threshold = {
        threshold: {"words": 0, "uncertain_words": 0, "characters_in_uncertain": 0,
                    "mistakes_in_uncertain": 0, "wrong_words": 0, "wrong_uncertain_words": 0}
        for threshold in THRESHOLDS
    }
    # reliability: for each group of 0.1, how many characters and how many were right
    groups = [{"characters": 0, "right": 0} for _ in range(10)]
    per_dataset = defaultdict(lambda: {"words": 0, "uncertain_words": 0, "mistakes": 0,
                                       "mistakes_in_uncertain": 0})

    for line in lines:
        reading = readings[line["id"]]
        text, confidences = reading["text"], reading["confidences"]
        # ç as one character, as Kraken writes it (some correct texts store it as c + ̧ )
        correct = unicodedata.normalize("NFC", line["text_full"].strip())
        mistakes = mistakes_per_character(text, correct)
        totals["lines"] += 1
        totals["characters"] += len(text)
        totals["correct_length"] += len(correct)
        line_mistakes = len(string_edit_distance(text, correct))
        totals["mistakes"] += line_mistakes
        if not text:
            totals["unread_mistakes"] += line_mistakes
            continue

        # reliability per character: wrong means substituted or extra (a missing character is not
        # a mistake of the character next to it, so mistakes_per_character is not used here)
        wrong_here = [False] * len(text)
        for change in string_edit_distance(text, correct):
            if change["type"] == "insertion":
                totals["left_out"] += 1  # a letter Kraken left out: it has no confidence
            else:
                wrong_here[change["start"]] = True
        for confidence, wrong in zip(confidences, wrong_here):
            group = groups[min(int(confidence * 10), 9)]
            group["characters"] += 1
            group["right"] += not wrong

        # words, as the app sees them
        word_numbers = word_of_each_character(text)
        word_count = max(word_numbers) + 1 if word_numbers else 0
        lowest = [1.0] * word_count  # lowest confidence of a character in each word
        word_mistakes = [0] * word_count
        word_length = [0] * word_count
        for position, word in enumerate(word_numbers):
            word_mistakes[word] += mistakes[position]
            word_length[word] += 1
            if text[position] != " ":
                lowest[word] = min(lowest[word], confidences[position])

        for threshold, counts in per_threshold.items():
            for word in range(word_count):
                uncertain = lowest[word] < threshold
                counts["words"] += 1
                counts["uncertain_words"] += uncertain
                counts["characters_in_uncertain"] += word_length[word] if uncertain else 0
                counts["mistakes_in_uncertain"] += word_mistakes[word] if uncertain else 0
                counts["wrong_words"] += word_mistakes[word] > 0
                counts["wrong_uncertain_words"] += uncertain and word_mistakes[word] > 0

        dataset = per_dataset[line["dataset"]]
        for word in range(word_count):
            uncertain = lowest[word] < APP_THRESHOLD
            dataset["words"] += 1
            dataset["uncertain_words"] += uncertain
            dataset["mistakes"] += word_mistakes[word]
            dataset["mistakes_in_uncertain"] += word_mistakes[word] if uncertain else 0

    return {"totals": totals, "per_threshold": per_threshold, "groups": groups,
            "per_dataset": dict(per_dataset)}


# ---------- 4. Report ----------


def percent(part: float, whole: float) -> str:
    return f"{part / whole * 100:.1f}%" if whole else "-"


def report(result: dict) -> str:
    totals = result["totals"]
    out = [
        f"Lines: {totals['lines']}",
        (
            f"CER: {percent(totals['mistakes'], totals['correct_length'])}"
            f" (lines Kraken could not read at all: {percent(totals['unread_mistakes'], totals['mistakes'])}"
            " of the mistakes)"
        ),
        (
            "Mistakes that are letters Kraken left out (they have no confidence): "
            f"{percent(totals['left_out'], totals['mistakes'] - totals['unread_mistakes'])}"
        ),
        "",
        (
            "| Threshold | Words marked uncertain | Text to check (characters) | Mistakes inside uncertain words"
            " | Wrong words that are marked | Marked words that are really wrong |"
        ),
        "|---|---|---|---|---|---|",
    ]
    for threshold, c in result["per_threshold"].items():
        mark = " (app)" if threshold == APP_THRESHOLD else ""
        out.append(
            f"| below {threshold}{mark} | {percent(c['uncertain_words'], c['words'])}"
            f" | {percent(c['characters_in_uncertain'], totals['characters'])}"
            f" | {percent(c['mistakes_in_uncertain'], totals['mistakes'] - totals['unread_mistakes'])}"
            f" | {percent(c['wrong_uncertain_words'], c['wrong_words'])}"
            f" | {percent(c['wrong_uncertain_words'], c['uncertain_words'])} |"
        )
    app = result["per_threshold"][APP_THRESHOLD]
    sure_words = app["words"] - app["uncertain_words"]
    sure_wrong = app["wrong_words"] - app["wrong_uncertain_words"]
    out += ["", f"Words not marked (0.5) that are still wrong: {percent(sure_wrong, sure_words)}", ""]

    out += ["Per dataset (0.5):", "", "| Dataset | Words marked | Mistakes inside uncertain words |",
            "|---|---|---|"]
    for name, d in sorted(result["per_dataset"].items()):
        out.append(f"| {name} | {percent(d['uncertain_words'], d['words'])}"
                   f" | {percent(d['mistakes_in_uncertain'], d['mistakes'])} |")

    out += ["", "Reliability (each character):", "", "| Confidence | Characters | Really right |",
            "|---|---|---|"]
    for number, group in enumerate(result["groups"]):
        out.append(f"| {number / 10:.1f}–{(number + 1) / 10:.1f} | {group['characters']}"
                   f" | {percent(group['right'], group['characters'])} |")
    return "\n".join(out)


def reliability_svg(groups: list[dict]) -> str:
    """A bar chart: for each confidence group, how often Kraken was really right.
    The dashed line is a perfectly reliable model (90% confidence = right 90% of the time)."""
    width, height, left, bottom = 520, 360, 60, 50
    plot_w, plot_h = width - left - 20, height - bottom - 30
    bar_w = plot_w / 10
    parts = [
        (
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
            'font-family="sans-serif" font-size="12">'
        ),
        f'<rect width="{width}" height="{height}" fill="white"/>',
        (
            f'<text x="{width / 2}" y="18" text-anchor="middle" font-size="14">'
            "Kraken: confidence vs. really right (each character)</text>"
        ),
    ]
    top = 30
    for step in range(0, 11, 2):  # y axis: 0% to 100%
        y = top + plot_h - plot_h * step / 10
        parts.append(f'<line x1="{left}" x2="{left + plot_w}" y1="{y}" y2="{y}" stroke="#e5e5e5"/>')
        parts.append(f'<text x="{left - 6}" y="{y + 4}" text-anchor="end">{step * 10}%</text>')
    for number, group in enumerate(groups):
        x = left + number * bar_w
        if group["characters"]:
            share = group["right"] / group["characters"]
            bar_h = plot_h * share
            parts.append(f'<rect x="{x + 3}" y="{top + plot_h - bar_h}" width="{bar_w - 6}" '
                         f'height="{bar_h}" fill="#4a6fa5"/>')
        parts.append(f'<text x="{x + bar_w / 2}" y="{top + plot_h + 16}" text-anchor="middle">'
                     f"{number / 10:.1f}</text>")
    parts.append(f'<line x1="{left}" y1="{top + plot_h}" x2="{left + plot_w}" y2="{top}" '
                 'stroke="#c0392b" stroke-dasharray="5,4"/>')
    parts.append(f'<text x="{left + plot_w / 2}" y="{height - 8}" text-anchor="middle">'
                 "Kraken's confidence (groups of 0.1)</text>")
    parts.append(f'<text x="14" y="{top + plot_h / 2}" text-anchor="middle" '
                 f'transform="rotate(-90 14 {top + plot_h / 2})">Share really right</text>')
    parts.append("</svg>")
    return "\n".join(parts)


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--lines", type=int, help="only the first N test lines (for a quick try)")
    args = parser.parse_args()

    lines = load_test_lines(args.lines)
    readings = read_all(lines)
    result = check(lines, readings)

    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    text = report(result)
    (RESULTS_DIR / "report.md").write_text(text + "\n", encoding="utf-8")
    (RESULTS_DIR / "reliability.svg").write_text(reliability_svg(result["groups"]), encoding="utf-8")
    print(text)
    print(f"\nSaved in {RESULTS_DIR}")


if __name__ == "__main__":
    main()
