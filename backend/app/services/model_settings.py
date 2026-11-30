import logging
import re
from dataclasses import dataclass
from datetime import UTC, datetime

import httpx
from cryptography.fernet import Fernet, InvalidToken
from fastapi import HTTPException
from postgrest import APIError

from app.config import settings
from app.schemas.model_settings import (
    ModelCatalog,
    ModelSettingsResponse,
    ModelSettingsUpdate,
)
from app.services.database import get_admin_client

logger = logging.getLogger(__name__)

TABLE = "user_model_settings"
# The steps a user can pick a model for
TASKS = ("classifier_model", "summary_model")
# Which saved key a paid model needs, by the start of its name
KEY_FOR_PROVIDER = {
    "claude-": ("anthropic_api_key", "Claude"),
    "gemini:": ("gemini_api_key", "Gemini"),
    "openai:": ("openai_api_key", "OpenAI"),
}
KEY_FIELDS = ("anthropic_api_key", "gemini_api_key", "openai_api_key")
MODEL_NAME = re.compile(
    r"^(claude-[a-z0-9.-]+|(gemini|openai):[A-Za-z0-9._-]+|ollama:[A-Za-z0-9._:/-]+)$"
)


# The model to send to the ML service, and the API key for it.
# model None = the server's model (with the server's key).
@dataclass
class ModelChoice:
    model: str | None = None
    api_key: str | None = None

    # The fields to add to a request to the ML service
    def as_fields(self) -> dict[str, str]:
        fields = {"model": self.model, "api_key": self.api_key}
        return {name: value for name, value in fields.items() if value}


def cipher() -> Fernet:
    if not settings.model_keys_secret:
        raise HTTPException(
            503, "Saving API keys is not set up on the server (MODEL_KEYS_SECRET)."
        )
    return Fernet(settings.model_keys_secret)


def load_row(user_id: str) -> dict:
    try:
        rows = (
            get_admin_client()
            .table(TABLE)
            .select("*")
            .eq("user_id", user_id)
            .execute()
            .data
        )
    except APIError as error:
        logger.warning("Reading the model settings failed: %s", error)
        raise HTTPException(502, "Could not read your model settings.") from error
    return rows[0] if rows else {}


# The last 4 characters of a saved key, so the page can show which one is saved
def key_hint(encrypted: str | None) -> str | None:
    if not encrypted:
        return None
    try:
        return "…" + cipher().decrypt(encrypted.encode()).decode()[-4:]
    except (HTTPException, InvalidToken):
        return "…????"  # saved, but the server can no longer read it


def get_model_settings(user_id: str) -> ModelSettingsResponse:
    row = load_row(user_id)
    return ModelSettingsResponse(
        classifier_model=row.get("classifier_model"),
        summary_model=row.get("summary_model"),
        anthropic_key_hint=key_hint(row.get("anthropic_api_key")),
        gemini_key_hint=key_hint(row.get("gemini_api_key")),
        openai_key_hint=key_hint(row.get("openai_api_key")),
    )


def save_model_settings(
    user_id: str, update: ModelSettingsUpdate
) -> ModelSettingsResponse:
    changes = {}
    for task in TASKS:
        value = getattr(update, task)
        if value is not None:
            value = value.strip()
            if value and not (len(value) <= 100 and MODEL_NAME.match(value)):
                raise HTTPException(422, f"Unknown model: {value}")
            changes[task] = value or None
    for field in KEY_FIELDS:
        value = getattr(update, field)
        if value is not None:
            value = value.strip()
            if len(value) > 300:
                raise HTTPException(422, "The API key is too long.")
            # Saved encrypted: the database never holds the key itself
            changes[field] = (
                cipher().encrypt(value.encode()).decode() if value else None
            )
    if not changes:
        raise HTTPException(422, "Send at least one setting to change.")
    changes["updated_at"] = datetime.now(UTC).isoformat()

    db = get_admin_client()
    try:
        if load_row(user_id):
            db.table(TABLE).update(changes).eq("user_id", user_id).execute()
        else:
            db.table(TABLE).insert({"user_id": user_id, **changes}).execute()
    except APIError as error:
        logger.warning("Saving the model settings failed: %s", error)
        raise HTTPException(502, "Could not save your model settings.") from error
    return get_model_settings(user_id)


# The model the user picked for a step (TASKS), with their API key if it needs one
def model_for(user_id: str, task: str) -> ModelChoice:
    try:
        row = load_row(user_id)
    except HTTPException:
        # e.g. the table is not created yet: classifying and summarizing still work,
        # with the server's model
        logger.warning("Using the server's model: the model settings could not be read")
        return ModelChoice()
    model = row.get(task)
    if not model:
        return ModelChoice()  # the server's model
    for prefix, (field, provider) in KEY_FOR_PROVIDER.items():
        if model.startswith(prefix):
            if not row.get(field):
                raise HTTPException(
                    400,
                    f"Add your {provider} API key on the Models page to use {model}.",
                )
            try:
                api_key = cipher().decrypt(row[field].encode()).decode()
            except InvalidToken as error:
                raise HTTPException(
                    400,
                    f"Your saved {provider} API key can no longer be read. "
                    "Enter it again on the Models page.",
                ) from error
            return ModelChoice(model, api_key)
    return ModelChoice(model)  # e.g. Ollama: no key


# Problems the user can fix on the Models page: the ML service answers 401 when the
# provider did not accept the key, 429 when the provider refuses more requests (quota
# used up, e.g. a Pro model that a free plan does not include)
def raise_if_key_rejected(response: httpx.Response) -> None:
    if response.status_code == 401:
        detail = response.json().get("detail") or "The API key was rejected"
        raise HTTPException(400, f"{detail}. Check it on the Models page.")
    if response.status_code == 429:
        raise HTTPException(
            400,
            "The model's provider refused the request: the quota of your plan is used "
            "up for this model. Try again later, or pick another model on the Models "
            "page (free plans often do not include Pro models).",
        )


# The user's saved keys, readable again (a key the server cannot read is left out)
def saved_keys(row: dict) -> dict[str, str]:
    keys = {}
    for field in KEY_FIELDS:
        if row.get(field):
            try:
                keys[field] = cipher().decrypt(row[field].encode()).decode()
            except (HTTPException, InvalidToken):
                logger.warning("A saved API key could not be read (%s)", field)
    return keys


# The models the user can pick: each provider lists its models with the user's key
async def model_catalog(user_id: str) -> ModelCatalog:
    keys = saved_keys(load_row(user_id))
    async with httpx.AsyncClient(timeout=30.0) as client:
        try:
            # POST: the keys travel in the body, never in a URL
            response = await client.post(
                f"{settings.ml_service_url}/api/process-manuscripts/models", json=keys
            )
            response.raise_for_status()
        except httpx.HTTPError as error:
            logger.warning("Listing the models failed: %s", error)
            raise HTTPException(502, "Could not list the models.") from error
    return ModelCatalog.model_validate(response.json())
