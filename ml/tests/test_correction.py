from services import correction


def test_correction_fixes_each_line(monkeypatch):
    # fake model
    monkeypatch.setattr(correction, "load_correction_model", lambda model_id: (None, None))
    monkeypatch.setattr(correction, "correct_line", lambda text, model, tokenizer: text.replace("rn", "m"))
    lines = [
        {"index": 0, "text": "dornini"},
        {"index": 1, "text": "nostri"},
    ]

    result = correction.run_correction({"lines": lines}, {"type": "lines"})

    assert result[0]["corrected"] == "domini"
    assert len(result[0]["corrections"]) == 2  # "rn" -> "m": two character changes
    assert result[1]["corrected"] == "nostri"
    assert result[1]["corrections"] == []
    # No line confidence any more (#255): the backend works with uncertain words
    assert "confidence" not in result[0]
