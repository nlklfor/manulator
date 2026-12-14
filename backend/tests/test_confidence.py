from app.services.confidence import (
    apply_fixes,
    for_frontend,
    uncertain_words,
)


def test_a_word_is_uncertain_if_one_character_is_below_the_threshold():
    line = {
        "text": "In nomine",
        "char_confidences": [0.9, 0.9, 0.9] + [0.9, 0.49] + [0.9] * 4,
    }

    assert uncertain_words(line) == [{"start": 3, "end": 9, "confidence": 0.49}]


def test_exactly_the_threshold_is_not_uncertain():
    assert uncertain_words({"text": "In", "char_confidences": [0.5, 0.9]}) == []


def test_uncertain_words_are_unknown_without_matching_confidences():
    assert uncertain_words({"text": "In"}) is None  # no numbers
    assert uncertain_words({"text": "In", "char_confidences": [0.1]}) is None
    changed = {"text": "In", "original_text": "Im", "char_confidences": [0.1, 0.1]}
    assert uncertain_words(changed) is None  # the numbers belong to the old text


def test_for_frontend_drops_the_line_confidence():
    lines = [
        {"index": 0, "text": "In", "confidence": 0.2, "char_confidences": [0.1, 0.3]}
    ]

    assert for_frontend(lines) == [
        {
            "index": 0,
            "text": "In",
            "char_confidences": [0.1, 0.3],
            "uncertain_words": [{"start": 0, "end": 2, "confidence": 0.1}],
        }
    ]
    assert for_frontend(None) is None


def test_apply_fixes_handles_insertions_and_deletions():
    fixes = [
        {"type": "insertion", "original": "", "corrected": "I", "start": 0, "end": 0},
        {"type": "deletion", "original": "x", "corrected": "", "start": 2, "end": 3},
    ]

    assert apply_fixes("n ximo", fixes) == "In imo"


def test_a_stricter_threshold_finds_fewer_words():
    line = {"text": "In nomine", "char_confidences": [0.2, 0.9, 0.9] + [0.4] * 6}

    assert uncertain_words(line) == [
        {"start": 0, "end": 2, "confidence": 0.2},
        {"start": 3, "end": 9, "confidence": 0.4},
    ]
    assert uncertain_words(line, 0.3) == [{"start": 0, "end": 2, "confidence": 0.2}]
