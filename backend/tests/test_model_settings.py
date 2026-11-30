import json

import httpx
import pytest
from cryptography.fernet import Fernet

from app.config import settings
from app.services import manuscript
from tests.conftest import MANUSCRIPT_ID

URL = "/api/model-settings"
CLASSIFY_URL = "/api/upload-manuscripts/classify"
PAGE = {"file": ("page.png", b"png bytes", "image/png")}
CLASSES = {
    "document_type": "Charter",
    "century": "14th century",
    "script": "Cursiva",
    "language": "Latin",
    "region": "unknown",
}


@pytest.fixture(autouse=True)
def secret(monkeypatch):
    monkeypatch.setattr(settings, "model_keys_secret", Fernet.generate_key().decode())


@pytest.fixture
def ml_requests(monkeypatch):
    # Answers like the ML service and keeps the requests sent to it
    class Requests(list):
        answers = {"status": 200}

    requests = Requests()
    answers = requests.answers
    real_client = httpx.AsyncClient

    def handle(request):
        requests.append(request)
        if answers["status"] != 200:
            return httpx.Response(answers["status"], json={"detail": "Rejected"})
        if request.url.path.endswith("/summarize"):
            return httpx.Response(200, json={"summary": "A sale."})
        return httpx.Response(200, json=CLASSES)

    def fake_client(*args, **kwargs):
        return real_client(*args, transport=httpx.MockTransport(handle), **kwargs)

    monkeypatch.setattr(manuscript.httpx, "AsyncClient", fake_client)
    return requests


def saved_row(fake):
    [row] = fake.tables["user_model_settings"]
    return row


def test_no_settings_means_server_models(client, fake_supabase):
    response = client.get(URL)

    assert response.status_code == 200
    assert response.json() == {
        "classifier_model": None,
        "summary_model": None,
        "anthropic_key_hint": None,
        "gemini_key_hint": None,
        "openai_key_hint": None,
    }


def test_save_models_and_key(client, fake_supabase):
    response = client.put(
        URL,
        json={
            "classifier_model": "claude-sonnet-5-5",
            "summary_model": "ollama:qwen3-vl",
            "anthropic_api_key": " sk-ant-secret-a1b2 ",
        },
    )

    assert response.status_code == 200
    assert response.json() == {
        "classifier_model": "claude-sonnet-5-5",
        "summary_model": "ollama:qwen3-vl",
        "anthropic_key_hint": "…a1b2",  # never the key itself
        "gemini_key_hint": None,
        "openai_key_hint": None,
    }
    row = saved_row(fake_supabase)
    assert row["user_id"] == "user-1"
    assert "sk-ant-secret" not in row["anthropic_api_key"]  # saved encrypted


def test_second_save_changes_only_what_was_sent(client, fake_supabase):
    client.put(URL, json={"classifier_model": "claude-haiku-5-5"})

    client.put(URL, json={"summary_model": "gemini:gemini-3.5-flash"})

    row = saved_row(fake_supabase)  # still one row per user
    assert row["classifier_model"] == "claude-haiku-5-5"
    assert row["summary_model"] == "gemini:gemini-3.5-flash"


def test_empty_values_go_back_to_the_server_model_and_remove_the_key(
    client, fake_supabase
):
    client.put(
        URL, json={"classifier_model": "claude-haiku-5-5", "gemini_api_key": "g-1"}
    )

    response = client.put(URL, json={"classifier_model": "", "gemini_api_key": ""})

    assert response.json()["classifier_model"] is None
    assert response.json()["gemini_key_hint"] is None


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"classifier_model": "gpt-5"},
        {"summary_model": "ollama:bad name"},
        {"anthropic_api_key": "x" * 301},
    ],
)
def test_save_rejects_invalid_settings(client, fake_supabase, body):
    assert client.put(URL, json=body).status_code == 422


def test_saving_a_key_needs_the_server_secret(client, fake_supabase, monkeypatch):
    monkeypatch.setattr(settings, "model_keys_secret", "")

    response = client.put(URL, json={"anthropic_api_key": "sk-ant-1"})

    assert response.status_code == 503


def test_classify_without_settings_uses_the_server_model(
    client, fake_supabase, ml_requests
):
    response = client.post(CLASSIFY_URL, files=PAGE)

    assert response.status_code == 200
    assert b'name="model"' not in ml_requests[0].content


def test_classify_sends_the_users_model_and_key(client, fake_supabase, ml_requests):
    client.put(
        URL,
        json={"classifier_model": "claude-opus-5-5", "anthropic_api_key": "sk-ant-9"},
    )

    response = client.post(CLASSIFY_URL, files=PAGE)

    assert response.status_code == 200
    body = ml_requests[0].content
    assert b"claude-opus-5-5" in body
    assert b"sk-ant-9" in body  # decrypted for the ML service only


def test_paid_model_without_key_asks_for_one(client, fake_supabase, ml_requests):
    client.put(URL, json={"classifier_model": "gemini:gemini-3.5-flash"})

    response = client.post(CLASSIFY_URL, files=PAGE)

    assert response.status_code == 400
    assert "Gemini API key" in response.json()["detail"]
    assert ml_requests == []  # nothing was sent


def test_rejected_key_is_reported(client, fake_supabase, ml_requests):
    client.put(
        URL, json={"classifier_model": "claude-haiku-5-5", "anthropic_api_key": "bad"}
    )
    ml_requests.answers["status"] = 401

    response = client.post(CLASSIFY_URL, files=PAGE)

    assert response.status_code == 400
    assert "Models page" in response.json()["detail"]


def test_summary_sends_the_users_ollama_model(client, fake_supabase, ml_requests):
    fake_supabase.tables["manuscript_files"][0]["translation"] = {
        "type": "full",
        "lines": [{"index": 0, "text": "We sell a field."}],
    }
    client.put(URL, json={"summary_model": "ollama:qwen3-vl"})

    response = client.post(f"/api/summarize-manuscripts/{MANUSCRIPT_ID}")

    assert response.status_code == 200
    assert json.loads(ml_requests[0].content) == {
        "text": "We sell a field.",
        "model": "ollama:qwen3-vl",  # no key: Ollama needs none
    }


def test_list_models_sends_the_users_keys_to_the_ml_service(
    client, fake_supabase, monkeypatch
):
    from app.services import model_settings

    catalog = {
        "default": "claude-haiku-5-5",
        "providers": [
            {
                "id": "claude",
                "name": "Claude",
                "status": "connected",
                "message": None,
                "models": [
                    {
                        "id": "claude-opus-5-5",
                        "label": "Claude Opus 5.5",
                        "vision": True,
                    }
                ],
            },
            {
                "id": "ollama",
                "name": "Ollama",
                "status": "offline",
                "message": "Not running",
                "models": [],
            },
        ],
    }
    sent = []

    def handle(request):
        sent.append(request)
        return httpx.Response(200, json=catalog)

    real_client = httpx.AsyncClient
    monkeypatch.setattr(
        model_settings.httpx,
        "AsyncClient",
        lambda *a, **k: real_client(*a, transport=httpx.MockTransport(handle), **k),
    )
    client.put(URL, json={"anthropic_api_key": "sk-ant-5"})

    response = client.get(f"{URL}/models")

    assert response.status_code == 200
    assert response.json() == catalog
    assert sent[0].method == "POST"  # the keys go in the body, not in the URL
    assert json.loads(sent[0].content) == {"anthropic_api_key": "sk-ant-5"}


def test_unreadable_settings_fall_back_to_the_server_model(
    client, fake_supabase, ml_requests, monkeypatch
):
    from postgrest import APIError

    from app.services import model_settings

    def broken_client():
        raise APIError({"message": "relation does not exist", "code": "42P01"})

    monkeypatch.setattr(model_settings, "get_admin_client", broken_client)

    response = client.post(CLASSIFY_URL, files=PAGE)

    assert response.status_code == 200
    assert b'name="model"' not in ml_requests[0].content


def test_classify_sends_the_users_openai_model_and_key(
    client, fake_supabase, ml_requests
):
    client.put(
        URL,
        json={"classifier_model": "openai:gpt-5.5", "openai_api_key": "sk-proj-7"},
    )

    response = client.post(CLASSIFY_URL, files=PAGE)

    assert response.status_code == 200
    assert b"openai:gpt-5.5" in ml_requests[0].content  # any OpenAI model name
    assert b"sk-proj-7" in ml_requests[0].content


def test_quota_used_up_is_reported(client, fake_supabase, ml_requests):
    client.put(
        URL,
        json={
            "classifier_model": "gemini:gemini-3.1-pro-preview",
            "gemini_api_key": "g-1",
        },
    )
    ml_requests.answers["status"] = 429

    response = client.post(CLASSIFY_URL, files=PAGE)

    assert response.status_code == 400
    assert "quota" in response.json()["detail"]
