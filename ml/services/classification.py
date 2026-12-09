"""Look at a manuscript page and guess its century, script, language, region and document type.

The page image is sent to a vision model together with PROMPT (the question below). The model
must answer in the Classification format, and every class must be one of the allowed values.
The model is set in ml/.env (CLASSIFIER_MODEL): see services/llm.py.
How well each model works: ml/eval/README.md.
"""

import io
from typing import Literal

from PIL import Image
from pydantic import BaseModel

from app.classes import CENTURIES, DOCUMENT_TYPES, LANGUAGES, REGIONS, SCRIPTS
from app.config import settings
from services.llm import PageImage, get_model


# The classes and their values are in app/classes.py (the same file as in the backend
# and the frontend). The model must answer with one of these values, or "unknown".
DocumentType = Literal[tuple(DOCUMENT_TYPES)]
Century = Literal[tuple(CENTURIES + ["unknown"])]
Script = Literal[tuple(SCRIPTS + ["unknown"])]
Language = Literal[tuple(LANGUAGES + ["unknown"])]
Region = Literal[tuple(REGIONS + ["unknown"])]

# What to look at for each value. Every value of DOCUMENT_TYPES and SCRIPTS needs one.
DOCUMENT_TYPE_HINTS = {
    "Charter": "a document of practice: a legal act, e.g. a sale, gift or privilege",
    "Register": "a document of practice: a book of records kept by an office",
    "Letter": "a document of practice: a message to a person or institution",
    "Cartulary": "a book of copied charters",
    "Chronicle": "a history told year by year",
    "Book": "a codex page with a literary, religious, legal or scholarly text",
    "Other": "any other kind of document",
}
SCRIPT_HINTS = {
    "Beneventan": "Southern Italy (Monte Cassino); angular, laterally compressed letters with broken strokes; a shaped like cc; characteristic ti and ei ligatures",
    "Caroline": "minuscule; round uncial a; half-uncial d; g with a small round eye; flat-topped t",
    "Cursiva": "single-compartment a; f and long s go below the line; loops on the ascenders",
    "Half-Uncial": "minuscule; mainly open a; vertical d; 3- or z-shaped g; t with a loop on the left",
    "Humanistic": "upright script imitating Caroline, with dotted i",
    "Humanistic Cursive": "Humanistic with cursive forms and an italic slant",
    "Hybrida": "single-compartment a; f and long s go below the line; ascenders without loops",
    "Insular": "Irish and Anglo-Saxon script; wedge-shaped serifs on the ascenders; flat-topped, open g; many special abbreviations",
    "Merovingian": "Frankish script before Caroline; cursive and crowded with ligatures; a shaped like cc; tall, club-shaped ascenders",
    "Praegothica": "Caroline with lateral compression (narrower letters, fusions); vertical uncial a; f and long s on the line",
    "Semihybrida": "Hybrida in which only some ascenders lack loops",
    "Semitextualis": "Textualis, but with a single-compartment a",
    "Southern Textualis": "(Rotunda) the Mediterranean Textualis, with broad round bows (b, c, d, e, h, o, p, q, round r)",
    "Textualis": "two-compartment a; f and long s on the line; ascenders without loops",
    "Uncial": "mostly capitals, almost no ascenders or descenders",
    "Visigothic": "Iberian script; open a shaped like u; g with an open, 3-shaped bowl; t with a hooked top; tall i (i-longa)",
    "Other": "a script outside these classes (e.g. Greek or Hebrew)",
}
assert list(DOCUMENT_TYPE_HINTS) == DOCUMENT_TYPES, "a document type has no hint"
assert list(SCRIPT_HINTS) == SCRIPTS, "a script has no hint"


def hints(values: dict[str, str]) -> str:
    return "\n".join(f"- {value}: {hint}" for value, hint in values.items())


def lines(values: list[str]) -> str:
    return "\n".join(f"- {value}" for value in values if value != "Other")


def one_of(values: list[str]) -> str:
    return ", ".join(f'"{value}"' for value in values)


# The question sent with every page. The allowed values come from app/classes.py,
# in the order of CLASS_FIELDS (document type, century, script, language, region).
PROMPT = f"""This is a page, or part of a page, from a historical manuscript. Identify its document type, century, script, language and region. Answer each with exactly one of the values listed for it.

Document type: one of
{hints(DOCUMENT_TYPE_HINTS)}

Century: one of {one_of(CENTURIES)}. Give the most likely one even if you are not sure.

Script: choose the class whose letter forms match best. Look at the shape of a, whether f and long s stand on the line or go below it, and whether the ascenders of b, h, k, l have loops. One of
{hints(SCRIPT_HINTS)}

Language: one of {one_of(LANGUAGES)}. Use "Other" for any other language.

Region: the medieval region where the manuscript was made, judged from the script, language, spelling and decoration (the area of today is in brackets). Ignore modern additions such as library labels, stamps, shelfmarks and foliation: they tell where the manuscript is kept today, not where it was made. One of
{lines(REGIONS)}
Use "Other" for a region outside this list.

Use "unknown" for a century, script, language or region you cannot tell, and "Other" for a document type you cannot tell."""


# The 5 classes, in the order of CLASS_FIELDS in app/classes.py
class Classification(BaseModel):
    document_type: DocumentType
    century: Century
    script: Script
    language: Language
    region: Region


def classify_page(image: bytes, media_type: str) -> Classification:
    """Ask the app's model (CLASSIFIER_MODEL in ml/.env) about one page."""
    if media_type not in ("image/jpeg", "image/png"):  # the models only take JPEG or PNG (e.g. not TIFF)
        image, media_type = to_jpeg(image), "image/jpeg"
    classify, _ = get_classifier(settings.classifier_model)
    return classify(image, media_type)


def to_jpeg(image: bytes, max_side: int | None = None) -> bytes:
    """The image as JPEG; with max_side, made smaller so that no side is longer."""
    picture = Image.open(io.BytesIO(image))  # only the first page of a multi-page TIFF
    if picture.mode.startswith("I"):  # 16 or 32 bit grey, e.g. from a scanner
        picture = picture.convert("I").point(lambda value: value / 256).convert("L")
    elif picture.mode not in ("L", "RGB"):  # e.g. with transparency, CMYK or a palette
        picture = picture.convert("RGB")
    if max_side:
        picture.thumbnail((max_side, max_side))  # keeps the proportions
    buffer = io.BytesIO()
    picture.save(buffer, "JPEG", quality=90)
    return buffer.getvalue()


def get_classifier(choice: str, effort: str | None = None):
    """Turn a model name (see services/llm.py) into a function (image, media_type) -> Classification.

    Also returns a short name for the model and its settings, used by the tests to save answers.
    """
    ask, name = get_model(choice, effort)
    return (lambda image, media_type: ask(PROMPT, Classification, PageImage(image, media_type))), name
