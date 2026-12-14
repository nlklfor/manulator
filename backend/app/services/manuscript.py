import base64
import json
import logging
from dataclasses import dataclass

import httpx
from fastapi import HTTPException, UploadFile
from postgrest import APIError
from storage3.utils import StorageException

from app.classes import CLASS_FIELDS
from app.config import settings
from app.schemas.manuscript import (
    LineCorrectionResponse,
    ManuscriptCorrectionPlan,
    ManuscriptCorrectionResponse,
    ManuscriptProcessPlan,
    ManuscriptSummaryResponse,
    ManuscriptTranscriptResponse,
    ManuscriptTranslationResponse,
    PageClasses,
    TranslationPlan,
)
from app.services.bucket import delete_file, download_file, upload_file
from app.services.confidence import (
    for_frontend,
    only_uncertain_fixes,
    uncertain_words,
)
from app.services.database import get_admin_client
from app.services.images import PageError, content_type_of, is_supported, to_page_image

logger = logging.getLogger(__name__)


# Asks the ML service what kind of page this is, before it is uploaded.
# The user sees the suggestions in the upload form and can change them.
async def classify_file(file: UploadFile) -> PageClasses:
    content_type = content_type_of(file.content_type, file.filename)
    if not is_supported(content_type):
        raise HTTPException(415, f"Unsupported file type: {content_type}")
    limit = settings.max_upload_mb * 1024 * 1024
    data = file.file.read(limit + 1)
    if len(data) > limit:
        raise HTTPException(413, f"File exceeds the {settings.max_upload_mb} MB limit")

    # Like the upload: the first page of a PDF, other images (e.g. TIFF) as PNG
    try:
        data, content_type = to_page_image(data, content_type)
    except PageError as error:
        raise HTTPException(422, str(error)) from error

    return await ask_classifier(data, file.filename or "page", content_type)


# Classifies a page that is already uploaded, e.g. "Classify again" in the edit form.
# The stored page is already an image the models can read (see save_upload).
async def classify_manuscript(manuscript_id: str, user_id: str) -> PageClasses:
    page = load_manuscript_pages(manuscript_id, user_id)
    return await ask_classifier(page.image_bytes, page.file_name, page.content_type)


# Sends one page image to the ML service and returns its suggested classes
async def ask_classifier(data: bytes, filename: str, content_type: str) -> PageClasses:
    async with httpx.AsyncClient(timeout=120.0) as client:
        try:
            response = await client.post(
                f"{settings.ml_service_url}/api/process-manuscripts/classify",
                files={"file": (filename, data, content_type)},
            )
            response.raise_for_status()
        except httpx.HTTPError as exc:
            logger.warning("Classifying the page failed: %s", exc)
            raise HTTPException(502, "Could not detect the classes.") from exc

    # "unknown" becomes None, so the form shows an empty field for the user to fill in
    answer = {
        name: None if str(value).strip().lower() == "unknown" else value
        for name, value in response.json().items()
    }
    return PageClasses.model_validate(answer)


@dataclass
class ManuscriptPage:
    id: str
    file_name: str
    content_type: str
    image_bytes: bytes
    overlay_path: str | None  # overlay saved by an earlier run, if any


@dataclass
class Transcription:
    manuscript_id: str
    lines: list[dict]
    language: str | None = None  # from the categorization, e.g. "Latin"; None = unknown


# Loads all files (pages) of a manuscript from the bucket, in page order.
# user_id must be the logged-in user, never a value sent by the client.
def load_manuscript_pages(manuscript_id: str, user_id: str) -> ManuscriptPage:
    db = get_admin_client()
    try:
        # The admin client ignores RLS, so the owner must be checked here
        manuscript = (
            db.table("manuscripts")
            .select("id")
            .eq("id", manuscript_id)
            .eq("owner_id", user_id)
            .execute()
        )
        if not manuscript.data:
            raise HTTPException(404, "Manuscript not found")

        file = (
            db.table("manuscript_files")
            .select("id, file_name, storage_path, content_type, overlay_path")
            .eq("manuscript_id", manuscript_id)
            .eq("owner_id", user_id)
            .order("position")
            .execute()
        )
    except APIError as error:
        logger.warning("Supabase query failed: %s", error)
        raise HTTPException(
            502, "Could not read the manuscript. Please try again."
        ) from error

    if not file.data:
        raise HTTPException(404, "No file found for the manuscript")

    row = file.data[0]

    try:
        data = download_file(row["storage_path"])
    except StorageException as error:
        logger.warning("Could not load file %s: %s", row["storage_path"], error)
        raise HTTPException(
            502, "Could not load the manuscript file. Please try again."
        ) from error

    return ManuscriptPage(
        row["id"], row["file_name"], row["content_type"], data, row.get("overlay_path")
    )


# process_manuscript sends the manuscript file
# and the processing plan to the ML service,
async def process_manuscript(
    user_plan: ManuscriptProcessPlan, manuscript_id: str, user_id: str
) -> ManuscriptTranscriptResponse:
    # load file from bucket
    page = load_manuscript_pages(manuscript_id, user_id)

    # send the file to the ML pipeline and get the overlay image
    # send httpx request to ml/ endpoint and get the overlay image
    files = {"file": (page.file_name, page.image_bytes, page.content_type)}
    # send the processing plan to the ML service
    form = {
        "process_plan": json.dumps(
            {
                "manuscript_id": manuscript_id,
                "steps": [],
                "plan": user_plan.plan,
                "options": user_plan.options or {},
            }
        ),
    }
    # Create a post request to the ML service
    # with a timeout of 300 seconds (5 minutes)
    async with httpx.AsyncClient(timeout=300.0) as client:
        try:
            response = await client.post(
                f"{settings.ml_service_url}/api/process-manuscripts/",
                files=files,
                data=form,
            )
            response.raise_for_status()
        except httpx.HTTPError as exc:
            raise HTTPException(
                status_code=502,
                detail="ML service failed",
            ) from exc

    result = ManuscriptTranscriptResponse.model_validate(response.json())
    save_transcription(page, user_id, result)
    # Add the uncertain words for the frontend (the same as in storage.py)
    if "Transcribe" in result.data:
        transcribed = result.data["Transcribe"]
        transcribed["lines"] = for_frontend(transcribed["lines"])
    return result


# Saves the transcribed lines and the overlay image, and marks the page "transcribed".
# Each line gets its text (from "Transcribe") and its position (from "Detect Lines").
# The overlay goes to the bucket; the database only keeps its path.
def save_transcription(
    page: ManuscriptPage, user_id: str, result: ManuscriptTranscriptResponse
) -> None:
    data = result.data
    if "Transcribe" not in data:
        return  # only line detection ran, there is no text to save
    positions = {line["index"]: line for line in data["Detect Lines"]["lines"]}
    lines = [
        {**positions.get(line["index"], {}), **line}
        for line in data["Transcribe"]["lines"]
    ]
    # "data:image/jpeg;base64,<data>" -> the JPEG bytes
    overlay = base64.b64decode(result.overlay.split(",", 1)[-1])

    overlay_path = None
    try:
        overlay_path, _ = upload_file(overlay, "image/jpeg", user_id, "overlays")
        get_admin_client().table("manuscript_files").update(
            {
                "transcription": lines,
                "overlay_path": overlay_path,
                "status": "transcribed",
                # A new transcription makes the old translation and summary wrong
                "translation": None,
                "summary": None,
            }
        ).eq("id", page.id).eq("owner_id", user_id).execute()
    except (APIError, StorageException) as error:
        logger.warning("Saving the transcription failed: %s", error)
        if overlay_path:
            delete_file(overlay_path)  # not linked to any row, so remove it
        raise HTTPException(
            502, "Could not save the transcription. Please try again."
        ) from error

    # A re-run replaces the overlay, so the old one is no longer needed
    if page.overlay_path:
        try:
            delete_file(page.overlay_path)
        except StorageException as error:
            logger.warning("Could not delete old overlay: %s", error)


# A corrected line must not be empty. Returns the trimmed text.
def check_line_text(text: str) -> str:
    text = text.strip()
    if not text:
        raise HTTPException(422, "The corrected line must not be empty.")
    return text


# Replaces the text of one transcribed line with the researcher's correction and
# marks the page "corrected". The model's reading is kept in "original_text" the
# first time a line is corrected, so the frontend can show which lines were changed.
# A line set back to the model's reading is no longer marked as corrected.
def save_line_correction(
    manuscript_id: str, line_index: int, text: str, user_id: str
) -> LineCorrectionResponse:
    text = check_line_text(text)
    db = get_admin_client()
    try:
        files = (
            db.table("manuscript_files")
            .select("id, transcription")
            .eq("manuscript_id", manuscript_id)
            .eq("owner_id", user_id)
            .order("position")
            .execute()
        )
    except APIError as error:
        logger.warning("Supabase query failed: %s", error)
        raise HTTPException(
            502, "Could not read the manuscript. Please try again."
        ) from error

    if not files.data:
        raise HTTPException(404, "Manuscript not found")

    page = files.data[0]  # only the first page is transcribed for now
    lines = page.get("transcription")
    if not lines:
        raise HTTPException(409, "The manuscript has not been transcribed yet.")
    line = next((line for line in lines if line.get("index") == line_index), None)
    if line is None:
        raise HTTPException(404, "Line not found")

    corrected_line = correct_line(line, text)
    corrected = [
        corrected_line if item.get("index") == line_index else item for item in lines
    ]
    try:
        result = (
            db.table("manuscript_files")
            .update({"transcription": corrected, "status": "corrected"})
            .eq("id", page["id"])
            .eq("owner_id", user_id)
            .execute()
        )
    except APIError as error:
        logger.warning("Saving the correction failed: %s", error)
        raise HTTPException(
            502, "Could not save the correction. Please try again."
        ) from error

    # The row was deleted between reading and saving
    if not result.data:
        raise HTTPException(404, "Manuscript not found")

    return LineCorrectionResponse(
        manuscript_id=manuscript_id,
        index=line_index,
        text=text,
        original_text=corrected_line.get("original_text"),
        status="corrected",
    )


# Returns the line with the new text. "original_text" holds the model's reading
# while the line differs from it, and is removed once the text matches it again.
def correct_line(line: dict, text: str) -> dict:
    original = line.get("original_text", line.get("text"))
    updated = {key: value for key, value in line.items() if key != "original_text"}
    updated["text"] = text
    if text != original:
        updated["original_text"] = original
    return updated


# This method loads the transcribed lines from the database.
# threshold: below which number a word counts as uncertain (see confidence.py)
def load_transcription(
    manuscript_id: str, user_id: str, threshold: float = settings.uncertain_threshold
) -> Transcription:
    # Read the manuscript from the database
    db = get_admin_client()
    try:
        # The admin client ignores RLS, so the owner must be checked here
        manuscript = (
            db.table("manuscripts")
            .select("id, language")
            .eq("id", manuscript_id)
            .eq("owner_id", user_id)
            .execute()
        )
        if not manuscript.data:
            raise HTTPException(404, "Manuscript not found")

        # load the transcribed lines from the database
        transcribed_lines = (
            db.table("manuscript_files")
            .select("transcription")
            .eq("manuscript_id", manuscript_id)
            .eq("owner_id", user_id)
            .order("position")
            .execute()
        )

    except APIError as error:
        logger.warning("Supabase query failed: %s", error)
        raise HTTPException(
            502, "Could not read the manuscript. Please try again."
        ) from error

    if not transcribed_lines.data or len(transcribed_lines.data) == 0:
        raise HTTPException(
            404,
            "No transcribed lines found or the manuscript has not been transcribed yet",
        )

    row = transcribed_lines.data[0]

    if not row.get("transcription"):
        raise HTTPException(404, "The manuscript has not been transcribed yet")
    # Each line has "index", "text" and "uncertain_words".
    # uncertain_words is None when we cannot tell (see confidence.py).
    lines = [
        {
            "index": line.get("index"),
            "text": line.get("text"),
            "uncertain_words": uncertain_words(line, threshold),
        }
        for line in row["transcription"]
        if line.get("text")
    ]

    transcription = Transcription(
        manuscript_id=manuscript_id,
        lines=lines,
        language=manuscript.data[0].get("language"),
    )
    return transcription


# This function asks the correction model to correct the lines.
# It returns the changes as suggestions and does not save anything.
# The researcher accepts or rejects each suggestion later.
#
# correction_plan.lines can name the lines to check ([{"index": 3}, ...]).
# If it is empty, all lines are checked.
# The text always comes from the database, not from the request.
#
# How the uncertain words are used (see confidence.py):
# - A line with no uncertain words is not sent to the model.
# - The model gets the whole line and corrects it.
# - We keep only the changes in uncertain words and throw away the others.
# - If we cannot tell which words are uncertain, we keep all changes.
async def correct_manuscript(
    manuscript_id: str, correction_plan: ManuscriptCorrectionPlan, user_id: str
):
    # load the manuscript from the database; only words below
    # suggestion_threshold (0.3) count as uncertain here, so only they get a suggestion
    transcription = load_transcription(
        manuscript_id, user_id, settings.suggestion_threshold
    )

    if not transcription.lines or len(transcription.lines) == 0:
        raise HTTPException(
            404,
            "No transcribed lines found or the manuscript has not been transcribed yet",
        )

    # The model only knows some languages; unknown language (None) is allowed
    if (
        transcription.language
        and transcription.language not in settings.suggestion_languages
    ):
        languages = " and ".join(settings.suggestion_languages)
        return ManuscriptCorrectionResponse(
            manuscript_id=manuscript_id,
            corrected_lines={},
            success=False,
            message=f"Suggestions are only available for {languages} pages.",
        )

    lines = transcription.lines
    wanted = {line.get("index") for line in correction_plan.lines}
    if wanted:
        lines = [line for line in lines if line["index"] in wanted]
    # [] means no word is unsure enough, so the line is not sent
    lines = [line for line in lines if line["uncertain_words"] != []]
    if not lines:
        return ManuscriptCorrectionResponse(
            manuscript_id=manuscript_id,
            corrected_lines={},
            success=True,
            message="No lines to correct",
        )

    data = {
        "manuscript_id": manuscript_id,
        "lines": [{"index": line["index"], "text": line["text"]} for line in lines],
        "plan": correction_plan.plan,
        "type": correction_plan.type,
    }

    # Create a post request to the ML service
    # with a timeout of 300 seconds (5 minutes)
    async with httpx.AsyncClient(timeout=300.0) as client:
        try:
            response = await client.post(
                f"{settings.ml_service_url}/api/process-manuscripts/correct",
                json=data,
            )
            response.raise_for_status()
        except httpx.HTTPError as exc:
            raise HTTPException(
                status_code=502,
                detail="ML service failed",
            ) from exc

    result = ManuscriptCorrectionResponse.model_validate(response.json())

    # Keep only the changes in uncertain words.
    # The keys are the line numbers as text, for example "0".
    words = {line["index"]: line["uncertain_words"] for line in lines}
    kept = {}
    for key, line_result in result.corrected_lines.items():
        uncertain = words.get(int(key))
        if uncertain is None:  # we cannot tell, so keep all changes
            kept[key] = line_result
        elif fixed := only_uncertain_fixes(line_result, uncertain):
            kept[key] = fixed
    result.corrected_lines = kept

    return result


# This function reads the transcribed lines from the database
# and forwards them to the ML service for translation.
# The ML service returns the translated lines
# The translated lines are not saved in the database yet
async def translate_manuscript(
    manuscript_id: str, translation_plan: TranslationPlan, user_id: str
) -> ManuscriptTranslationResponse:
    if translation_plan.target_language != "English":
        raise HTTPException(
            400, "Only translation to English is supported at the moment"
        )

    # load the transcribed lines from the database
    transcription = load_transcription(manuscript_id, user_id)
    data = {
        "manuscript_id": manuscript_id,
        "lines": transcription.lines,
        "plan": translation_plan.plan,
        "target_language": translation_plan.target_language,
        "type": translation_plan.type,
    }

    # Create a post request to the ML service
    # with a timeout of 300 seconds (5 minutes)
    async with httpx.AsyncClient(timeout=300.0) as client:
        try:
            response = await client.post(
                f"{settings.ml_service_url}/api/process-manuscripts/translate",
                json=data,
            )
            response.raise_for_status()
        except httpx.HTTPError as exc:
            raise HTTPException(
                status_code=502,
                detail="ML service failed",
            ) from exc

    result = ManuscriptTranslationResponse.model_validate(response.json())

    # Save the translation and mark the page "translated". The old summary was made
    # from the old translation, so it is removed.
    if result.success and result.translated_lines:
        translation = {"type": translation_plan.type, "lines": result.translated_lines}
        save_page(
            manuscript_id,
            user_id,
            {"translation": translation, "summary": None, "status": "translated"},
        )
    return result


# Reads the first page (file row) of a manuscript that belongs to the user.
def load_first_page(manuscript_id: str, user_id: str, columns: str) -> dict:
    db = get_admin_client()
    try:
        # The admin client ignores RLS, so the owner is checked here
        pages = (
            db.table("manuscript_files")
            .select(f"id, {columns}")
            .eq("manuscript_id", manuscript_id)
            .eq("owner_id", user_id)
            .order("position")
            .execute()
        )
    except APIError as error:
        logger.warning("Supabase query failed: %s", error)
        raise HTTPException(
            502, "Could not read the manuscript. Please try again."
        ) from error
    if not pages.data:
        raise HTTPException(404, "Manuscript not found")
    return pages.data[0]


# Saves changes (e.g. translation and status) on the first page of a manuscript.
def save_page(manuscript_id: str, user_id: str, changes: dict) -> None:
    page = load_first_page(manuscript_id, user_id, "status")
    try:
        get_admin_client().table("manuscript_files").update(changes).eq(
            "id", page["id"]
        ).eq("owner_id", user_id).execute()
    except APIError as error:
        logger.warning("Saving the page failed: %s", error)
        raise HTTPException(
            502, "Could not save the result. Please try again."
        ) from error


# Summarizes the page with the ML service (same model as the classifier), saves the
# summary and marks the page "summarized". The model gets the translation, the
# transcription, the page image and the manuscript's classes, and checks its own
# summary against them.
async def summarize_manuscript(
    manuscript_id: str, user_id: str
) -> ManuscriptSummaryResponse:
    page = load_first_page(manuscript_id, user_id, "transcription, translation")
    translation = page.get("translation") or {}
    lines = sorted(translation.get("lines") or [], key=lambda line: line["index"])
    text = " ".join(line["text"].strip() for line in lines if line.get("text"))
    if not text:
        raise HTTPException(409, "The page has not been translated yet.")

    transcription = sorted(
        page.get("transcription") or [], key=lambda line: line["index"]
    )
    request = {
        "plan": "Summarize",
        "text": text,
        # one line per line of the page, with the user's corrections
        "original": "\n".join(
            line["text"].strip() for line in transcription if line.get("text")
        ),
        "details": load_classes(manuscript_id, user_id),
    }
    try:
        image = load_manuscript_pages(manuscript_id, user_id)
        request["image"] = base64.b64encode(image.image_bytes).decode()
        request["image_type"] = image.content_type
    except HTTPException as error:  # the text alone still gives a summary
        logger.warning("Summarizing without the page image: %s", error.detail)

    # The model is called up to 5 times (write, check, correct, check, correct)
    async with httpx.AsyncClient(timeout=600.0) as client:
        try:
            response = await client.post(
                f"{settings.ml_service_url}/api/process-manuscripts/summarize",
                json=request,
            )
            response.raise_for_status()
        except httpx.HTTPError as exc:
            # The ML service's own message (e.g. Gemini's error) is in the body
            detail = ""
            if isinstance(exc, httpx.HTTPStatusError):
                detail = exc.response.text[:500]
            logger.warning("Summarizing the page failed: %s %s", exc, detail)
            raise HTTPException(502, "Could not summarize the page.") from exc

    summary = str(response.json().get("summary") or "").strip()
    if not summary:
        raise HTTPException(502, "The model gave no summary. Please try again.")
    save_page(manuscript_id, user_id, {"summary": summary, "status": "summarized"})
    return ManuscriptSummaryResponse(
        manuscript_id=manuscript_id, summary=summary, status="summarized"
    )


# The manuscript's classes that are filled in, e.g. {"Document type": "Charter"}
def load_classes(manuscript_id: str, user_id: str) -> dict[str, str]:
    try:
        rows = (
            get_admin_client()
            .table("manuscripts")
            .select(", ".join(CLASS_FIELDS))
            .eq("id", manuscript_id)
            .eq("owner_id", user_id)
            .execute()
        ).data
    except APIError as error:  # the summary works without them
        logger.warning("Could not read the manuscript's classes: %s", error)
        return {}
    row = rows[0] if rows else {}
    return {
        name.replace("_", " ").capitalize(): str(row[name])
        for name in CLASS_FIELDS
        if row.get(name)
    }
