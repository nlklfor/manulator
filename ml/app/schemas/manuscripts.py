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
    type: str = "sentences"


class SummaryRequest(BaseModel):
    plan: str = "Summarize"
    # The translated page as one text, e.g. the translated lines joined in order
    text: str = Field(min_length=1, max_length=50_000)
    # Optional, they make the summary more accurate (see services/summarization.py):
    # the transcription in the original language, one line per line of the page
    original: str = Field("", max_length=50_000)
    # the page image as base64, and its type
    image: str | None = Field(None, max_length=30_000_000)
    image_type: str = "image/jpeg"
    # the manuscript's details, e.g. {"Document type": "Charter", "Century": "13th century"}
    details: dict[str, str] = Field(default_factory=dict, max_length=20)
