from fastapi.testclient import TestClient

from app.config import settings
from app.main import app
from services import translation
from services.llm import QuotaUsedUp

client = TestClient(app)

PLAN = {
    "manuscript_id": "m1",
    "plan": "Translate",
    "type": "full",
    "target_language": "English",
    "lines": [{"index": 1, "text": "regnum dei"}, {"index": 0, "text": "In nomine"}],
}


def fake_gemini(monkeypatch, answer):
    """Fake Gemini, so the tests need no API key. Returns the prompts it was asked."""
    prompts = []

    def fake_ask(prompt, answer_type=None, image=None):
        prompts.append(prompt)
        if isinstance(answer, Exception):
            raise answer
        return answer

    monkeypatch.setattr(settings, "gemini_api_key", "test-key")
    monkeypatch.setattr(translation, "get_model", lambda choice: (fake_ask, "fake"))
    return prompts


def test_full_text_is_translated_with_gemini(monkeypatch):
    prompts = fake_gemini(monkeypatch, "  In the name of the kingdom of God \n")

    response = client.post("/api/process-manuscripts/translate", json=PLAN)

    assert response.status_code == 200
    assert response.json()["success"] is True
    assert response.json()["translated_lines"] == [
        {"index": 0, "text": "In the name of the kingdom of God"}
    ]
    # the lines are sent in order, as one text
    assert prompts[0].endswith("In nomine regnum dei")


def test_used_up_quota_gives_a_message(monkeypatch):
    fake_gemini(monkeypatch, QuotaUsedUp("too many requests"))

    response = client.post("/api/process-manuscripts/translate", json=PLAN)

    assert response.status_code == 200
    assert response.json()["success"] is False
    assert response.json()["translated_lines"] == []
    assert "limit for today is used up" in response.json()["message"]
