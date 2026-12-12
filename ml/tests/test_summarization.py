import base64
import io

from fastapi.testclient import TestClient
from PIL import Image

from app.config import settings
from app.main import app
from services import summarization

client = TestClient(app)


def png(width=40, height=30) -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", (width, height), "white").save(buffer, "PNG")
    return buffer.getvalue()


def fake_model(monkeypatch, reviews):
    """Fake the model, so the tests need no API key. Each check answers the next of reviews:
    a Review, or an Exception to raise. Returns the list of calls (prompt, answer_type, image)."""
    calls = []
    summaries = iter(["  First summary.\n", "Second summary.", "Third summary."])
    reviews = iter(reviews)

    def fake_ask(prompt, answer_type=None, image=None):
        calls.append((prompt, answer_type, image))
        if answer_type is None:
            return next(summaries)
        review = next(reviews)
        if isinstance(review, Exception):
            raise review
        return review

    monkeypatch.setattr(summarization, "get_model", lambda choice: (fake_ask, "fake"))
    return calls


def approved():
    return summarization.Review(verdict="approved", problems="")


def needs_changes(problems):
    return summarization.Review(verdict="needs changes", problems=problems)


def test_summary_is_written_from_all_sources_and_checked(monkeypatch):
    calls = fake_model(monkeypatch, [approved()])

    response = client.post("/api/process-manuscripts/summarize", json={
        "text": "  We, the abbess of Säckingen, sell a field...  ",
        "original": "Nos abbatissa Seckingensis\nvendimus agrum",
        "details": {"Document type": "Charter", "Century": ""},
        "image": base64.b64encode(png(4000, 3000)).decode(),
        "image_type": "image/png",
    })

    assert response.status_code == 200
    assert response.json() == {"summary": "First summary."}
    [(writer_prompt, writer_type, image), (checker_prompt, checker_type, checker_image)] = calls
    assert writer_type is None  # the summary is asked as plain text
    for prompt in (writer_prompt, checker_prompt):
        assert "We, the abbess of Säckingen, sell a field..." in prompt
        assert "Nos abbatissa Seckingensis\nvendimus agrum" in prompt
        assert "- Document type: Charter" in prompt
        assert "Century" not in prompt  # empty details are left out
        assert "The image of the page is attached." in prompt
    assert "First summary." in checker_prompt
    assert checker_type is summarization.Review
    # The image is sent as a smaller JPEG, to the writer and the checker
    assert image.media_type == "image/jpeg" and checker_image == image
    assert max(Image.open(io.BytesIO(image.data)).size) == summarization.MAX_IMAGE_SIDE


def test_problems_found_by_the_check_are_corrected(monkeypatch):
    calls = fake_model(monkeypatch, [needs_changes("The date is 1291, not 1219."), approved()])

    response = client.post("/api/process-manuscripts/summarize", json={"text": "Given in 1291."})

    assert response.json() == {"summary": "Second summary."}
    assert len(calls) == 4  # write, check, correct, check
    revision_prompt = calls[2][0]
    assert "First summary." in revision_prompt
    assert "The date is 1291, not 1219." in revision_prompt
    assert "Second summary." in calls[3][0]  # the corrected summary is checked again


def test_checks_stop_after_the_set_number_of_rounds(monkeypatch):
    monkeypatch.setattr(settings, "summary_review_rounds", 2)
    calls = fake_model(monkeypatch, [needs_changes("A name is missing."), needs_changes("Still missing."),
                                     needs_changes("Still missing.")])

    response = client.post("/api/process-manuscripts/summarize", json={"text": "Some text"})

    assert response.json() == {"summary": "Third summary."}  # the last correction is kept
    # write, check, then twice correct and check: every correction is checked
    assert len(calls) == 6
    assert "Third summary." in calls[5][0]


def test_no_check_when_rounds_is_zero(monkeypatch):
    monkeypatch.setattr(settings, "summary_review_rounds", 0)
    calls = fake_model(monkeypatch, [])

    response = client.post("/api/process-manuscripts/summarize", json={"text": "Some text"})

    assert response.json() == {"summary": "First summary."}
    assert len(calls) == 1


def test_a_failed_check_keeps_the_summary(monkeypatch):
    fake_model(monkeypatch, [RuntimeError("Gemini answered HTTP 503")])

    response = client.post("/api/process-manuscripts/summarize", json={"text": "Some text"})

    assert response.status_code == 200
    assert response.json() == {"summary": "First summary."}


def test_an_unreadable_image_is_left_out(monkeypatch):
    calls = fake_model(monkeypatch, [approved()])

    response = client.post("/api/process-manuscripts/summarize", json={
        "text": "Some text", "image": base64.b64encode(b"not an image").decode()})

    assert response.status_code == 200
    assert calls[0][2] is None
    assert "image of the page" not in calls[0][0]


def test_the_checker_can_be_another_model(monkeypatch):
    monkeypatch.setattr(settings, "classifier_model", "writer-model")
    monkeypatch.setattr(settings, "summary_checker_model", "checker-model")
    used = []

    def fake_get_model(choice):
        def fake_ask(prompt, answer_type=None, image=None):
            used.append((choice, answer_type))
            return approved() if answer_type else "A summary."
        return fake_ask, choice
    monkeypatch.setattr(summarization, "get_model", fake_get_model)

    response = client.post("/api/process-manuscripts/summarize", json={"text": "Some text"})

    assert response.json() == {"summary": "A summary."}
    assert used == [("writer-model", None), ("checker-model", summarization.Review)]


def test_summarize_rejects_empty_text():
    response = client.post("/api/process-manuscripts/summarize", json={"text": "   "})

    assert response.status_code == 422


def test_summarize_rejects_another_step():
    response = client.post("/api/process-manuscripts/summarize", json={"text": "Some text", "plan": "Transcribe"})

    assert response.status_code == 400
    assert "Unknown step" in response.json()["detail"]


def test_summarize_rejects_an_image_that_is_not_base64():
    response = client.post("/api/process-manuscripts/summarize", json={"text": "Some text", "image": "%%%"})

    assert response.status_code == 422


def test_summarize_reports_unknown_model(monkeypatch):
    monkeypatch.setattr(settings, "classifier_model", "nosuch-model")

    response = client.post("/api/process-manuscripts/summarize", json={"text": "Some text"})

    assert response.status_code == 502
    assert "Unknown model" in response.json()["detail"]
