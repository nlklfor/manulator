from typing import Literal

from pydantic import BaseModel


# The models a user picked on the Models page. None = the server's model (ml/.env).
# The API keys are never sent back: only their last 4 characters, to show which one
# is saved.
class ModelSettingsResponse(BaseModel):
    classifier_model: str | None = None  # e.g. "claude-haiku-5-5", "ollama:qwen3-vl"
    summary_model: str | None = None
    anthropic_key_hint: str | None = None  # e.g. "…a1b2", None when no key is saved
    gemini_key_hint: str | None = None
    openai_key_hint: str | None = None


# Body of PUT: send only what should change. A model "" goes back to the server's model,
# a key "" removes the saved key.
class ModelSettingsUpdate(BaseModel):
    classifier_model: str | None = None
    summary_model: str | None = None
    anthropic_api_key: str | None = None
    gemini_api_key: str | None = None
    openai_api_key: str | None = None


# The models a user can pick, as the ML service lists them: asked from each provider
# with the user's key, so new models show up by themselves
class CatalogModel(BaseModel):
    id: str  # what is saved and sent, e.g. "claude-opus-5-5", "openai:gpt-5"
    label: str  # e.g. "Claude Opus 5.5"
    vision: bool | None = (
        None  # reads images (needed to classify pages); None = not known
    )


class Provider(BaseModel):
    id: Literal["claude", "gemini", "openai", "ollama"]
    name: str
    # connected / no_key (suggested models, need a key) / rejected / error;
    # Ollama: running / offline
    status: Literal["connected", "no_key", "rejected", "error", "running", "offline"]
    message: str | None = None
    models: list[CatalogModel]


class ModelCatalog(BaseModel):
    default: str  # the server's model, used when the user picks none
    providers: list[Provider]
