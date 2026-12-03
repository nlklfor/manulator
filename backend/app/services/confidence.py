"""Which words of a transcribed line the model was unsure about (#255).

Kraken gives each character a confidence between 0 and 1 ("char_confidences").
A character is uncertain when its confidence is below settings.uncertain_threshold
(0.5, a team decision, checked in #221). A word is uncertain when it has at least
one uncertain character.

There is no confidence for a whole line: an average hides one badly read word
among many good ones.
"""

import re

from app.config import settings

WORD = re.compile(r"\S+")  # a word = the characters between spaces (as in the frontend)


def uncertain_words(line: dict) -> list[dict] | None:
    """The uncertain words of a line, as {"start", "end", "confidence"}.

    start / end are positions in the line's text, confidence is the lowest character
    confidence of the word. Returns None when it is unknown: old transcriptions have
    no confidences, and a line a researcher changed has confidences for the model's
    text, not for the new one.
    """
    text = line.get("text") or ""
    confidences = line.get("char_confidences")
    if line.get("original_text") is not None:
        return None
    if not confidences or len(confidences) != len(text):
        return None

    words = []
    for word in WORD.finditer(text):
        lowest = min(confidences[word.start() : word.end()])
        if lowest < settings.uncertain_threshold:
            words.append(
                {"start": word.start(), "end": word.end(), "confidence": lowest}
            )
    return words


def for_frontend(lines: list[dict] | None) -> list[dict] | None:
    """The lines as the frontend gets them: with their uncertain words and without
    the old line confidence (older transcriptions still have it saved)."""
    if lines is None:
        return None
    return [
        {
            **{key: value for key, value in line.items() if key != "confidence"},
            "uncertain_words": uncertain_words(line),
        }
        for line in lines
    ]


def only_uncertain_fixes(result: dict, words: list[dict]) -> dict | None:
    """Keeps only the fixes of the correction model that touch an uncertain word.

    The model rewrites the whole line, but a word the reading model was sure about
    should stay as it is. `result` is one line of the correction model's answer
    ("original", "corrected", "corrections"). Returns None when no fix is left.
    """
    fixes = [
        fix
        for fix in result.get("corrections", [])
        if any(touches(fix, word) for word in words)
    ]
    if not fixes:
        return None
    return {
        **result,
        "corrected": apply_fixes(result["original"], fixes),
        "corrections": fixes,
    }


def touches(fix: dict, word: dict) -> bool:
    """True if the fix changes the word, or adds something right before or after it."""
    return word["start"] <= fix["end"] and fix["start"] <= word["end"]


def apply_fixes(text: str, fixes: list[dict]) -> str:
    """The text with the fixes made. The fixes are in the order of the text."""
    result = ""
    cursor = 0
    for fix in fixes:
        result += text[cursor : fix["start"]] + fix["corrected"]
        cursor = fix["end"]
    return result + text[cursor:]
