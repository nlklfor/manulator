"""Finds the words in a line that Kraken was not sure about.

Kraken gives each character a number between 0 and 1 ("char_confidences").
The number says how sure Kraken was about that character.
A character is uncertain when its number is below 0.5 (the setting
uncertain_threshold in config.py). For suggestions a stricter 0.3 is used
(suggestion_threshold).
A word is uncertain when at least one of its characters is uncertain.

We do not use one number for the whole line. An average hides a badly read word
when the other words in the line are read well.
"""

import re

from app.config import settings

WORD = re.compile(r"\S+")  # a word is a group of characters between spaces


def uncertain_words(
    line: dict, threshold: float = settings.uncertain_threshold
) -> list[dict] | None:
    """Returns the uncertain words of one line.

    A word is uncertain when one of its characters is below threshold:
    0.5 for the yellow words, 0.3 for the words that get a suggestion.

    Each word is {"start", "end", "confidence"}:
    - start and end say where the word is in the text of the line
    - confidence is the lowest number of a character in the word

    Returns [] when no word is uncertain.
    Returns None when we cannot tell:
    - the line has no numbers (it was transcribed before we saved them)
    - a researcher changed the line (the numbers belong to the old text)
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
        if lowest < threshold:
            words.append(
                {"start": word.start(), "end": word.end(), "confidence": lowest}
            )
    return words


def for_frontend(lines: list[dict] | None) -> list[dict] | None:
    """Prepares the lines for the frontend.

    Adds the uncertain words to each line. Removes the old number for the whole
    line, because older lines in the database still have it.
    """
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
    """Keeps only the changes of the correction model that are in uncertain words.

    The correction model corrects the whole line. But if Kraken was sure about a
    word, we keep Kraken's word and throw away the model's change.

    result is the answer of the correction model for one line
    ("original", "corrected", "corrections").
    Returns None when no change is left.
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
    """True if the change is in the word or right next to it.

    "Right next to it" is for the space after the word, for example when the
    model joins two words.
    """
    return word["start"] <= fix["end"] and fix["start"] <= word["end"]


def apply_fixes(text: str, fixes: list[dict]) -> str:
    """Makes the changes in the text and returns the new text.

    The changes must be in the same order as in the text.
    """
    result = ""
    cursor = 0
    for fix in fixes:
        result += text[cursor : fix["start"]] + fix["corrected"]
        cursor = fix["end"]
    return result + text[cursor:]
