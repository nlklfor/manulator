from pydantic import BaseModel, Field

class ManuscriptProcessPlan(BaseModel):
    manuscript_id: str
    steps: list[str]|None
    plan: str
    options: dict[str, str]|None


class ManuscriptProcessResponse(BaseModel):
    manuscript_id: str
    overlay: str  # JPEG as a data URL, usable directly as <img src>
    data: dict
    success: bool = False
    message: str|None = None

class ManuscriptCorrectionResponse(BaseModel):
    manuscript_id: str
    corrected_lines: dict
    success: bool = False
    message: str|None = None

class ManuscriptCorrectionPlan(BaseModel):
    lines: list[dict]
    manuscript_id: str
    plan: str = "Correct"
    type: str = "lines"

class ManuscriptTranslationResponse(BaseModel):
    manuscript_id: str
    translated_lines: list[dict]  # list of dicts with "index" and "text"
    success: bool = False
    message: str|None = None


class TranslationPlan(BaseModel):
    lines: list[dict]
    manuscript_id: str
    plan: str = "Translate"
    target_language: str = "English"
    type: str = "full"


class SummaryRequest(BaseModel):
    # The translated page as one text, e.g. the translated lines joined in order
    text: str = Field(min_length=1, max_length=50_000)
    # The model the user picked and their API key for it; None = the app's model (ml/.env)
    model: str | None = None
    api_key: str | None = None

