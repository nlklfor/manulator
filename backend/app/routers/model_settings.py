from fastapi import APIRouter, Depends

from app.schemas.model_settings import (
    ModelCatalog,
    ModelSettingsResponse,
    ModelSettingsUpdate,
)
from app.services import model_settings
from app.services.auth import get_current_user_id

router = APIRouter(prefix="/model-settings", tags=["model settings"])


# The models the user picked (Models page), and which API keys are saved
@router.get("", response_model=ModelSettingsResponse)
def get_model_settings(user_id: str = Depends(get_current_user_id)):
    return model_settings.get_model_settings(user_id)


@router.put("", response_model=ModelSettingsResponse)
def save_model_settings(
    update: ModelSettingsUpdate, user_id: str = Depends(get_current_user_id)
):
    return model_settings.save_model_settings(user_id, update)


# The models the user can pick: each provider's current models (with the user's key)
# and the ones Ollama serves right now
@router.get("/models", response_model=ModelCatalog)
async def list_models(user_id: str = Depends(get_current_user_id)):
    return await model_settings.model_catalog(user_id)
