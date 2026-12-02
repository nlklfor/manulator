from services import correction


def test_correction_keeps_the_line_confidence(monkeypatch):
    # fake model
    monkeypatch.setattr(correction, "load_correction_model", lambda model_id: (None, None))
    monkeypatch.setattr(correction, "correct_line", lambda text, model, tokenizer: text.replace("rn", "m"))
    lines = [
        {"index": 0, "text": "dornini", "confidence": 0.7},
        {"index": 1, "text": "nostri"},
    ]

    result = correction.run_correction({"lines": lines}, {"type": "lines"})

    assert result[0]["corrected"] == "domini"
    assert result[0]["confidence"] == 0.7
    assert result[1]["confidence"] is None
