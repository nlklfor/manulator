"""The models a user can pick on the Models page, asked from each provider with the user's key.

Claude, Gemini and OpenAI each list their current models, so new models show up without a
code change. Without a key, a short list of suggested models is shown (they need a key to run).
Ollama lists the models it serves right now. Lists are kept for 10 minutes per key.
"""

import hashlib
import json
import re
import threading
import time
import urllib.error
import urllib.request
from typing import Literal

import anthropic
from pydantic import BaseModel

from app.config import settings
from services.llm import CLAUDE_MODELS, GEMINI_MODELS, OPENAI_MODELS, ollama_models

CACHE_SECONDS = 600
cache: dict[str, tuple[float, "Provider"]] = {}
cache_lock = threading.Lock()


class CatalogModel(BaseModel):
    id: str  # what the app sends, e.g. "claude-opus-5-5", "openai:gpt-5"
    label: str  # e.g. "Claude Opus 5.5"
    vision: bool | None = None  # reads images (needed to classify pages); None = not known


class Provider(BaseModel):
    id: Literal["claude", "gemini", "openai", "ollama"]
    name: str
    # connected: listed with the user's key; no_key: suggestions, need a key; rejected: the key
    # was not accepted; error: the list could not be loaded; running / offline: Ollama
    status: Literal["connected", "no_key", "rejected", "error", "running", "offline"]
    message: str | None = None
    models: list[CatalogModel]


class Catalog(BaseModel):
    default: str  # the server's model (CLASSIFIER_MODEL in ml/.env), used when the user picks none
    providers: list[Provider]


class CatalogRequest(BaseModel):
    # The user's own keys; a provider without a key shows its suggested models
    anthropic_api_key: str | None = None
    gemini_api_key: str | None = None
    openai_api_key: str | None = None


def model_catalog(request: CatalogRequest) -> Catalog:
    return Catalog(default=settings.classifier_model, providers=[
        cached("claude", request.anthropic_api_key, list_claude),
        cached("gemini", request.gemini_api_key, list_gemini),
        cached("openai", request.openai_api_key, list_openai),
        list_ollama(),
    ])


SUGGESTED = {
    "claude": ("Claude", CLAUDE_MODELS),
    "gemini": ("Gemini", GEMINI_MODELS),
    "openai": ("OpenAI", OPENAI_MODELS),
}


def cached(provider: str, api_key: str | None, list_models) -> Provider:
    name, suggested = SUGGESTED[provider]
    if not api_key:
        return Provider(id=provider, name=name, status="no_key", models=[
            CatalogModel(id=model, label=re.sub(r"^\w+:", "", model)) for model in suggested])
    key = provider + ":" + hashlib.sha256(api_key.encode()).hexdigest()  # never the key itself
    with cache_lock:
        hit = cache.get(key)
    if hit and time.monotonic() - hit[0] < CACHE_SECONDS:
        return hit[1]
    try:
        result = Provider(id=provider, name=name, status="connected", models=list_models(api_key))
    except KeyRejected:
        result = Provider(id=provider, name=name, status="rejected", models=[],
                          message=f"{name} did not accept the API key.")
    except Exception as error:  # e.g. the provider is down: show the error, try again next time
        return Provider(id=provider, name=name, status="error", models=[],
                        message=f"Could not load the {name} models: {str(error)[:200]}")
    with cache_lock:
        cache[key] = (time.monotonic(), result)
    return result


class KeyRejected(Exception):
    pass


def list_claude(api_key: str) -> list[CatalogModel]:
    """All Claude models, newest first (the Models API, with the user's key)."""
    try:
        models = list(anthropic.Anthropic(api_key=api_key).models.list())
    except (anthropic.AuthenticationError, anthropic.PermissionDeniedError) as error:
        raise KeyRejected from error
    return [CatalogModel(id=model.id, label=model.display_name, vision=reads_images(model)) for model in models]


def reads_images(model) -> bool | None:
    """capabilities.image_input.supported: an object in this SDK version, a dict in others."""
    capabilities = getattr(model, "capabilities", None)
    image_input = (capabilities.get("image_input") if isinstance(capabilities, dict)
                   else getattr(capabilities, "image_input", None))
    supported = (image_input.get("supported") if isinstance(image_input, dict)
                 else getattr(image_input, "supported", None))
    return supported if isinstance(supported, bool) else None


def get_json(url: str, headers: dict) -> dict:
    request = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=15) as response:
            return json.load(response)
    except urllib.error.HTTPError as error:
        body = error.read()[:300].decode(errors="replace")
        if error.code in (401, 403) or "API_KEY_INVALID" in body:
            raise KeyRejected from None
        raise RuntimeError(f"HTTP {error.code}: {body}") from None


# Gemini also lists models for robots, images, speech and embeddings: keep the ones that answer in text
GEMINI_SKIP = re.compile(r"robotics|banana|image|embedding|tts|live|audio|aqa|transcribe|computer-use|customtools")


def gemini_order(model: dict) -> tuple:
    """gemini-4-* before gemini-3.5-*; names without a version (e.g. gemini-flash-latest) last."""
    name = model["name"].removeprefix("models/")
    version = re.match(r"gemini-(\d+(?:\.\d+)?)", name)
    return (-float(version.group(1)) if version else 0.0, name)


def list_gemini(api_key: str) -> list[CatalogModel]:
    """The Gemini models that can answer questions (generateContent), newest version first."""
    data = get_json("https://generativelanguage.googleapis.com/v1beta/models?pageSize=1000",
                    {"x-goog-api-key": api_key})
    models = [model for model in data.get("models", [])
              if "generateContent" in model.get("supportedGenerationMethods", [])
              and model["name"].startswith("models/gemini")
              and not GEMINI_SKIP.search(model["name"])]
    models.sort(key=gemini_order)
    return [CatalogModel(id="gemini:" + model["name"].removeprefix("models/"),
                         label=model.get("displayName") or model["name"].removeprefix("models/"),
                         vision=True)  # Gemini models read images
            for model in models]


# OpenAI lists every model of the account (also speech, images, embeddings): keep the chat models
OPENAI_CHAT = re.compile(r"^(gpt-\d|o\d)")
OPENAI_SKIP = re.compile(r"audio|realtime|tts|transcribe|search|image|embedding|instruct|moderation")


def list_openai(api_key: str) -> list[CatalogModel]:
    """The OpenAI chat models of the account, newest first."""
    data = get_json("https://api.openai.com/v1/models", {"Authorization": f"Bearer {api_key}"})
    models = [model for model in data.get("data", [])
              if OPENAI_CHAT.match(model["id"]) and not OPENAI_SKIP.search(model["id"])]
    models.sort(key=lambda model: model.get("created", 0), reverse=True)
    return [CatalogModel(id="openai:" + model["id"], label=model["id"],
                         vision=True if re.match(r"^(gpt-4o|gpt-4\.1|gpt-5|o3|o4)", model["id"]) else None)
            for model in models]


def list_ollama() -> Provider:
    try:
        names = ollama_models()
    except RuntimeError as error:
        return Provider(id="ollama", name="Ollama", status="offline", message=str(error), models=[])
    return Provider(id="ollama", name="Ollama", status="running", models=[
        CatalogModel(id=name, label=name.removeprefix("ollama:")) for name in names])
