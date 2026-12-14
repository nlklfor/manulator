import base64
import io
import json
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app.config import settings
from app.main import app
from app.services import manuscript
from tests.conftest import MANUSCRIPT_ID, OTHER_USERS_MANUSCRIPT_ID

URL = "/api/upload-manuscripts"


# A real (tiny) PNG: uploads are checked, so made-up bytes are refused
def make_png(color="white") -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", (4, 4), color).save(buffer, format="PNG")
    return buffer.getvalue()


PNG = make_png()


def upload(client, filename, data, content_type, title="Letter", doc_type="Charter"):
    return client.post(
        URL,
        files={"file": (filename, data, content_type)},
        data={"title": title, "document_type": doc_type},
    )


def test_upload_saves_manuscript_and_file(client, fake_supabase):
    response = upload(client, "page.png", PNG, "image/png")

    assert response.status_code == 201  # 201 = created
    manuscript = fake_supabase.tables["manuscripts"][-1]
    page = fake_supabase.tables["manuscript_files"][-1]

    assert response.json()["id"] == manuscript["id"]  # used to delete it later
    assert manuscript["owner_id"] == "user-1"
    assert manuscript["title"] == "Letter"
    assert manuscript["document_type"] == "Charter"
    assert page["manuscript_id"] == manuscript["id"]  # file linked to manuscript
    assert page["file_name"] == "page.png"
    assert page["position"] == 1
    assert fake_supabase.files[page["storage_path"]] == PNG


# A real PDF made with Pillow: one red page, then one blue page
def make_pdf() -> bytes:
    red = Image.new("RGB", (200, 300), "red")
    blue = Image.new("RGB", (200, 300), "blue")
    buffer = io.BytesIO()
    red.save(buffer, format="PDF", save_all=True, append_images=[blue])
    return buffer.getvalue()


def test_upload_pdf_stores_first_page_as_png(client, fake_supabase):
    response = upload(client, "book.pdf", make_pdf(), "application/pdf")

    assert response.status_code == 201
    page = fake_supabase.tables["manuscript_files"][-1]
    assert page["storage_path"].endswith(".png")  # stored as an image, not a PDF
    assert page["content_type"] == "image/png"
    assert page["file_name"] == "book.png"

    stored = fake_supabase.files[page["storage_path"]]
    assert page["size_bytes"] == len(stored)
    image = Image.open(io.BytesIO(stored))
    assert image.format == "PNG"
    # Crop the centre pixel and read its bytes: getpixel() has a union return type
    # that the ty type checker cannot unpack.
    x, y = image.width // 2, image.height // 2
    r, g, b = image.convert("RGB").crop((x, y, x + 1, y + 1)).tobytes()
    assert r > 200 and b < 50  # first page (red), not the second (blue)

    body = response.json()
    assert body["content_type"] == "image/png"
    assert body["filename"] == "book.png"


# A 16-bit greyscale TIFF, like many archive scans: browsers cannot show it
def make_tiff() -> bytes:
    buffer = io.BytesIO()
    Image.new("I;16", (40, 30), 40000).save(buffer, format="TIFF")
    return buffer.getvalue()


def test_upload_tiff_is_stored_as_png(client, fake_supabase):
    response = upload(client, "scan.tif", make_tiff(), "image/tiff")

    assert response.status_code == 201
    page = fake_supabase.tables["manuscript_files"][-1]
    assert page["content_type"] == "image/png"
    assert page["file_name"] == "scan.png"
    image = Image.open(io.BytesIO(fake_supabase.files[page["storage_path"]]))
    assert image.format == "PNG"
    assert image.size == (40, 30)
    assert image.convert("L").tobytes()[0] == 40000 // 256  # grey kept, not white


def test_upload_image_without_type_is_recognised_by_name(client, fake_supabase):
    # Some browsers send no type for TIFF: the file name tells it
    response = upload(client, "scan.tiff", make_tiff(), "application/octet-stream")

    assert response.status_code == 201
    assert fake_supabase.tables["manuscript_files"][-1]["content_type"] == "image/png"


def test_upload_webp_is_kept(client, fake_supabase):
    buffer = io.BytesIO()
    Image.new("RGB", (10, 10), "white").save(buffer, format="WEBP")

    response = upload(client, "page.webp", buffer.getvalue(), "image/webp")

    assert response.status_code == 201
    assert fake_supabase.tables["manuscript_files"][-1]["content_type"] == "image/webp"


def test_upload_broken_image_is_rejected(client, saved_files):
    response = upload(client, "scan.tif", b"not an image", "image/tiff")

    assert response.status_code == 422
    assert saved_files == {}


def test_upload_broken_pdf_is_rejected(client, saved_files):
    response = upload(client, "broken.pdf", b"this is not a pdf", "application/pdf")

    assert response.status_code == 422
    assert saved_files == {}  # nothing was stored


# A text file renamed to .png must not be saved (peer review, #242)
@pytest.mark.parametrize(
    ("filename", "data", "content_type"),
    [
        ("notes.png", b"just some text, not an image", "image/png"),
        ("notes.jpg", b"just some text, not an image", "image/jpeg"),
        ("half.png", make_png()[:20], "image/png"),  # cut off in the middle
    ],
)
def test_upload_refuses_files_that_are_not_images(
    client, saved_files, filename, data, content_type
):
    response = upload(client, filename, data, content_type)

    assert response.status_code == 422
    assert response.json() == {"detail": "This file is not a valid image or PDF."}
    assert saved_files == {}  # nothing was stored


def test_upload_keeps_a_real_image_with_the_wrong_name(client, fake_supabase):
    buffer = io.BytesIO()
    Image.new("RGB", (4, 4), "white").save(buffer, format="JPEG")

    response = upload(client, "photo.png", buffer.getvalue(), "image/png")

    assert response.status_code == 201
    assert response.json()["content_type"] == "image/jpeg"  # what it really is
    assert response.json()["filename"] == "photo.jpg"


def test_rejects_empty_title_or_type(client, saved_files):
    assert upload(client, "a.png", PNG, "image/png", title=" ").status_code == 422
    assert upload(client, "a.png", PNG, "image/png", doc_type="").status_code == 422
    assert saved_files == {}  # 422 = missing or invalid form field


def test_rejects_unsupported_type(client, saved_files):
    response = upload(client, "notes.txt", b"hello", "text/plain")

    assert response.status_code == 415  # 415 = file type not allowed
    assert saved_files == {}


def test_rejects_too_large_file(client, saved_files):
    too_big = b"0" * (1024 * 1024 + 1)  # 1 byte over the 1 MB test limit
    response = upload(client, "big.png", too_big, "image/png")

    assert response.status_code == 413  # 413 = file too large
    assert saved_files == {}


def test_requires_login(saved_files):
    not_logged_in = TestClient(app)
    response = upload(not_logged_in, "page.png", PNG, "image/png")

    assert response.status_code in (401, 403)  # not logged in
    assert saved_files == {}


def test_list_returns_only_own_manuscripts(client, fake_supabase):
    response = client.get(URL)

    assert response.status_code == 200
    manuscripts = response.json()
    assert [m["id"] for m in manuscripts] == [MANUSCRIPT_ID]  # not user-2's
    assert manuscripts[0]["title"] == "Letter"
    assert manuscripts[0]["filename"] == "page.png"
    assert manuscripts[0]["status"] == "uploaded"
    assert manuscripts[0]["url"] == "https://temporary-link/user-1/manuscripts/page.png"
    assert manuscripts[0]["transcription"] is None  # not transcribed yet
    assert manuscripts[0]["overlay_url"] is None


def test_list_includes_transcription_and_overlay(client, fake_supabase):
    page = fake_supabase.tables["manuscript_files"][0]
    page["status"] = "transcribed"
    page["transcription"] = [{"index": 0, "text": "In nomine"}]
    page["overlay_path"] = "user-1/overlays/a.jpg"

    [manuscript] = client.get(URL).json()

    assert manuscript["status"] == "transcribed"
    # Each line has its uncertain words (None: this line has no numbers)
    assert manuscript["transcription"] == [
        {"index": 0, "text": "In nomine", "uncertain_words": None}
    ]
    assert manuscript["overlay_url"] == "https://temporary-link/user-1/overlays/a.jpg"


def test_list_requires_login():
    response = TestClient(app).get(URL)

    assert response.status_code in (401, 403)  # not logged in


def test_update_title_and_document_type(client, fake_supabase):
    response = client.patch(
        f"{URL}/{MANUSCRIPT_ID}",
        json={"title": "  New name ", "document_type": "register"},
    )

    assert response.status_code == 200
    assert response.json() == {
        "id": MANUSCRIPT_ID,
        "title": "New name",  # trimmed
        "document_type": "Register",  # saved as written in the list
        "century": None,
        "script": None,
        "language": None,
        "region": None,
    }
    saved = fake_supabase.tables["manuscripts"][0]
    assert saved["title"] == "New name"
    assert saved["document_type"] == "Register"


def test_update_one_field_keeps_the_other(client, fake_supabase):
    response = client.patch(f"{URL}/{MANUSCRIPT_ID}", json={"title": "Only name"})

    assert response.status_code == 200
    saved = fake_supabase.tables["manuscripts"][0]
    assert saved["title"] == "Only name"
    assert saved["document_type"] == "Religious"  # unchanged


@pytest.mark.parametrize(
    "body",
    [
        {},  # nothing to change
        {"title": "   "},
        {"title": "x" * 201},
        {"document_type": ""},
        {"document_type": "Sermon"},  # not in the list
    ],
)
def test_update_rejects_invalid_input(client, fake_supabase, body):
    response = client.patch(f"{URL}/{MANUSCRIPT_ID}", json=body)

    assert response.status_code == 422
    assert fake_supabase.tables["manuscripts"][0]["title"] == "Letter"  # unchanged


def test_update_other_users_manuscript_is_not_found(client, fake_supabase):
    response = client.patch(
        f"{URL}/{OTHER_USERS_MANUSCRIPT_ID}", json={"title": "Hacked"}
    )

    assert response.status_code == 404
    assert fake_supabase.tables["manuscripts"][1]["title"] == "Secret"


def test_update_requires_login():
    response = TestClient(app).patch(f"{URL}/{MANUSCRIPT_ID}", json={"title": "x"})

    assert response.status_code == 401


def test_delete_manuscript(client, fake_supabase):
    fake_supabase.tables["manuscript_files"][0]["overlay_path"] = (
        "user-1/overlays/a.jpg"
    )
    fake_supabase.files["user-1/overlays/a.jpg"] = b"jpg"

    response = client.delete(f"{URL}/{MANUSCRIPT_ID}")

    assert response.status_code == 204  # 204 = done, nothing to return
    remaining = [m["id"] for m in fake_supabase.tables["manuscripts"]]
    assert MANUSCRIPT_ID not in remaining
    # The file row is deleted with the manuscript, and so is the file in Storage
    assert [f["manuscript_id"] for f in fake_supabase.tables["manuscript_files"]] == [
        OTHER_USERS_MANUSCRIPT_ID
    ]
    assert "user-1/manuscripts/page.png" not in fake_supabase.files
    assert "user-1/overlays/a.jpg" not in fake_supabase.files


def test_delete_with_wrong_id_deletes_nothing(client, fake_supabase):
    unknown_id = "33333333-3333-4333-8333-333333333333"

    for wrong_id in (unknown_id, OTHER_USERS_MANUSCRIPT_ID):
        response = client.delete(f"{URL}/{wrong_id}")
        assert response.status_code == 404  # 404 = not found (or not yours)

    assert len(fake_supabase.tables["manuscripts"]) == 2
    assert len(fake_supabase.tables["manuscript_files"]) == 2
    assert len(fake_supabase.files) == 2


def test_load_manuscript_pages(fake_supabase):
    page = manuscript.load_manuscript_pages(MANUSCRIPT_ID, "user-1")

    assert (page.file_name, page.content_type, page.image_bytes) == (
        "page.png",
        "image/png",
        b"png bytes",
    )


def test_load_transcription_includes_uncertain_words(fake_supabase):
    fake_supabase.tables["manuscript_files"][0]["transcription"] = [
        {"index": 0, "text": "In", "confidence": 0.65, "char_confidences": [0.9, 0.4]},
        {
            "index": 1,
            "text": "domini",
            "original_text": "dornini",
            "char_confidences": [0.9, 0.9, 0.3, 0.9, 0.9, 0.9, 0.9],
        },
        {"index": 2, "text": "nostri"},  # old transcription
    ]

    transcription = manuscript.load_transcription(MANUSCRIPT_ID, "user-1")

    # There is no number for the whole line any more.
    # None: we cannot tell (the line was changed, or it has no numbers)
    assert transcription.lines == [
        {
            "index": 0,
            "text": "In",
            "uncertain_words": [{"start": 0, "end": 2, "confidence": 0.4}],
        },
        {"index": 1, "text": "domini", "uncertain_words": None},
        {"index": 2, "text": "nostri", "uncertain_words": None},
    ]


# Replaces the ML service: every request goes to `handler` instead of the network.
# Returns the list of requests the backend sent, so tests can check them.
@pytest.fixture
def fake_ml_service(monkeypatch):
    requests = []
    responses: dict[str, Any] = {"handler": None}
    real_client = httpx.AsyncClient

    def handle(request):
        requests.append(request)
        return responses["handler"](request)

    def client_with_fake_transport(*args, **kwargs):
        return real_client(*args, transport=httpx.MockTransport(handle), **kwargs)

    monkeypatch.setattr(manuscript.httpx, "AsyncClient", client_with_fake_transport)

    def respond_with(handler):
        responses["handler"] = handler
        return requests

    return respond_with


ML_RESULT = {
    "manuscript_id": MANUSCRIPT_ID,
    "overlay": "data:image/jpeg;base64,anBn",  # b"jpg" in base64
    "data": {"Detect Lines": {"lines": [{"index": 0, "bbox": [0, 0, 10, 5]}]}},
    "success": True,
    "message": "Processing completed successfully",
}

PLAN = {
    "manuscript_id": MANUSCRIPT_ID,
    "steps": None,
    "plan": "Detect Lines",
    "options": None,
}

ML_URL = "/api/process-manuscripts"


def test_process_manuscript(client, fake_supabase, fake_ml_service):
    requests = fake_ml_service(lambda request: httpx.Response(200, json=ML_RESULT))

    response = client.post(f"{ML_URL}/{MANUSCRIPT_ID}", json=PLAN)

    assert response.status_code == 200
    assert response.json() == ML_RESULT

    # The backend sends the stored page and the plan to the ML service
    [sent] = requests
    assert sent.method == "POST"
    assert str(sent.url) == f"{settings.ml_service_url}/api/process-manuscripts/"
    body = sent.read()
    assert b'filename="page.png"' in body
    assert b"Content-Type: image/png" in body
    assert b"png bytes" in body
    assert b'name="process_plan"' in body
    plan_json = json.dumps(
        {
            "manuscript_id": MANUSCRIPT_ID,
            "steps": [],
            "plan": "Detect Lines",
            "options": {},
        }
    ).encode()
    assert plan_json in body
    # Line detection alone has no text, so nothing is saved
    assert fake_supabase.tables["manuscript_files"][0]["status"] == "uploaded"


def test_transcription_is_saved(client, fake_supabase, fake_ml_service):
    transcribed = {
        **ML_RESULT,
        "data": {
            "Detect Lines": {"lines": [{"index": 0, "bbox": [0, 0, 10, 5]}]},
            "Transcribe": {
                "lines": [
                    {
                        "index": 0,
                        "text": "In",
                        "confidence": 0.75,
                        "char_confidences": [0.9, 0.6],
                    }
                ]
            },
        },
    }
    fake_ml_service(lambda request: httpx.Response(200, json=transcribed))

    response = client.post(
        f"{ML_URL}/{MANUSCRIPT_ID}", json={**PLAN, "plan": "Transcribe"}
    )

    assert response.status_code == 200
    page = fake_supabase.tables["manuscript_files"][0]
    assert page["status"] == "transcribed"
    # Each line keeps its text, its position on the page and its confidences
    assert page["transcription"] == [
        {
            "index": 0,
            "bbox": [0, 0, 10, 5],
            "text": "In",
            "confidence": 0.75,
            "char_confidences": [0.9, 0.6],
        }
    ]
    # The frontend gets the uncertain words, not a number for the whole line
    [line] = response.json()["data"]["Transcribe"]["lines"]
    assert "confidence" not in line
    assert line["uncertain_words"] == []  # 0.9 and 0.6 are both above 0.5
    # The overlay image is kept in the bucket, the row only stores its path
    assert page["overlay_path"].startswith("user-1/overlays/")
    assert fake_supabase.files[page["overlay_path"]] == b"jpg"
    # A new transcription makes an old translation and summary wrong
    assert page["translation"] is None
    assert page["summary"] is None


def test_process_manuscript_ml_service_fails(client, fake_supabase, fake_ml_service):
    fake_ml_service(lambda request: httpx.Response(500, json={"detail": "boom"}))

    response = client.post(f"{ML_URL}/{MANUSCRIPT_ID}", json=PLAN)

    assert response.status_code == 502  # 502 = the ML service behind us failed


def test_process_manuscript_ml_service_unreachable(
    client, fake_supabase, fake_ml_service
):
    def not_running(request):
        raise httpx.ConnectError("connection refused", request=request)

    fake_ml_service(not_running)

    response = client.post(f"{ML_URL}/{MANUSCRIPT_ID}", json=PLAN)

    assert response.status_code == 502


def test_process_other_users_manuscript_is_not_found(
    client, fake_supabase, fake_ml_service
):
    # user_id in the body is ignored: only the logged-in user counts
    requests = fake_ml_service(lambda request: httpx.Response(200, json=ML_RESULT))
    plan = {**PLAN, "manuscript_id": OTHER_USERS_MANUSCRIPT_ID, "user_id": "user-2"}

    response = client.post(f"{ML_URL}/{OTHER_USERS_MANUSCRIPT_ID}", json=plan)

    assert response.status_code == 404
    assert requests == []  # the file is never sent to the ML service


# ---------- Classes of a page (century, script, language, region) ----------


def test_upload_saves_classes(client, fake_supabase):
    response = client.post(
        URL,
        files={"file": ("page.png", PNG, "image/png")},
        data={
            "title": "Letter",
            "document_type": "Charter",
            "century": " 14th century ",
            "script": "Cursiva",
            "language": "Latin",
            "region": "",  # left empty by the user
        },
    )

    assert response.status_code == 201
    saved = fake_supabase.tables["manuscripts"][-1]
    assert saved["century"] == "14th century"  # trimmed
    assert saved["script"] == "Cursiva"
    assert saved["language"] == "Latin"
    assert saved["region"] is None  # empty is saved as unknown
    assert response.json()["century"] == "14th century"


def test_upload_without_classes_still_works(client, fake_supabase):
    response = upload(client, "page.png", PNG, "image/png")

    assert response.status_code == 201
    assert fake_supabase.tables["manuscripts"][-1]["century"] is None


def test_list_includes_classes(client, fake_supabase):
    fake_supabase.tables["manuscripts"][0]["script"] = "Textualis"

    [manuscript] = client.get(URL).json()

    assert manuscript["script"] == "Textualis"
    assert manuscript["century"] is None  # never set


def test_update_classes(client, fake_supabase):
    fake_supabase.tables["manuscripts"][0]["region"] = "France"

    response = client.patch(
        f"{URL}/{MANUSCRIPT_ID}", json={"century": "13th century", "region": ""}
    )

    assert response.status_code == 200
    saved = fake_supabase.tables["manuscripts"][0]
    assert saved["century"] == "13th century"
    assert saved["region"] is None  # "" clears it
    assert saved["title"] == "Letter"  # unchanged


def test_update_rejects_a_script_outside_the_list(client, fake_supabase):
    response = client.patch(f"{URL}/{MANUSCRIPT_ID}", json={"script": "Cyrillic"})

    assert response.status_code == 422


def test_update_saves_fixed_class_as_listed(client, fake_supabase):
    response = client.patch(
        f"{URL}/{MANUSCRIPT_ID}",
        json={
            "language": "latin",
            "region": "SWABIA (southwest germany, switzerland, alsace)",
        },
    )

    assert response.status_code == 200
    saved = fake_supabase.tables["manuscripts"][0]
    assert saved["language"] == "Latin"
    assert saved["region"] == "Swabia (Southwest Germany, Switzerland, Alsace)"


def test_update_rejects_values_outside_the_fixed_lists(client, fake_supabase):
    for change in (
        {"century": "5th century"},
        {"century": "XIII"},
        {"language": "Klingon"},
        {"region": "Upper Rhine"},
        {"region": "Switzerland"},  # a country of today, not a medieval region
    ):
        response = client.patch(f"{URL}/{MANUSCRIPT_ID}", json=change)

        assert response.status_code == 422, change


def test_upload_rejects_a_region_outside_the_list(client, fake_supabase):
    response = client.post(
        URL,
        files={"file": ("page.png", b"png bytes", "image/png")},
        data={"title": "Letter", "document_type": "Charter", "region": "Atlantis"},
    )

    assert response.status_code == 422


CLASSIFIER_ANSWER = {
    "century": "14th century",
    "script": "Cursiva",
    "language": "Latin",
    "region": "unknown",
    "document_type": "Charter",
}


def test_classify_returns_suggestions(client, fake_ml_service):
    requests = fake_ml_service(
        lambda request: httpx.Response(200, json=CLASSIFIER_ANSWER)
    )

    response = client.post(
        f"{URL}/classify", files={"file": ("page.png", PNG, "image/png")}
    )

    assert response.status_code == 200
    assert response.json() == {**CLASSIFIER_ANSWER, "region": None}  # unknown -> empty
    assert str(requests[0].url).endswith("/api/process-manuscripts/classify")


def test_classify_sends_first_page_of_pdf_as_png(client, fake_ml_service):
    requests = fake_ml_service(
        lambda request: httpx.Response(200, json=CLASSIFIER_ANSWER)
    )

    response = client.post(
        f"{URL}/classify", files={"file": ("doc.pdf", make_pdf(), "application/pdf")}
    )

    assert response.status_code == 200
    assert b"image/png" in requests[0].content


def test_classify_sends_tiff_as_png(client, fake_ml_service):
    requests = fake_ml_service(
        lambda request: httpx.Response(200, json=CLASSIFIER_ANSWER)
    )

    response = client.post(
        f"{URL}/classify", files={"file": ("scan.tif", make_tiff(), "image/tiff")}
    )

    assert response.status_code == 200
    assert b"image/png" in requests[0].content


def test_classify_ml_service_fails(client, fake_ml_service):
    fake_ml_service(lambda request: httpx.Response(502, json={"detail": "model down"}))

    response = client.post(
        f"{URL}/classify", files={"file": ("page.png", PNG, "image/png")}
    )

    assert response.status_code == 502


def test_classify_rejects_unsupported_type(client, fake_ml_service):
    requests = fake_ml_service(
        lambda request: httpx.Response(200, json=CLASSIFIER_ANSWER)
    )

    response = client.post(
        f"{URL}/classify", files={"file": ("a.txt", b"x", "text/plain")}
    )

    assert response.status_code == 415
    assert requests == []


def test_classify_uploaded_page_sends_stored_image(
    client, fake_supabase, fake_ml_service
):
    requests = fake_ml_service(
        lambda request: httpx.Response(200, json=CLASSIFIER_ANSWER)
    )

    response = client.post(f"{URL}/{MANUSCRIPT_ID}/classify")

    assert response.status_code == 200
    assert response.json() == {**CLASSIFIER_ANSWER, "region": None}
    [sent] = requests
    assert str(sent.url).endswith("/api/process-manuscripts/classify")
    body = sent.read()
    assert b"png bytes" in body  # the page stored in the bucket
    assert b"Content-Type: image/png" in body
    # Only a suggestion: nothing is saved until the user saves the form
    assert fake_supabase.tables["manuscripts"][0].get("century") is None


def test_classify_other_users_page_is_not_found(client, fake_supabase, fake_ml_service):
    requests = fake_ml_service(
        lambda request: httpx.Response(200, json=CLASSIFIER_ANSWER)
    )

    response = client.post(f"{URL}/{OTHER_USERS_MANUSCRIPT_ID}/classify")

    assert response.status_code == 404
    assert requests == []


def test_classify_uploaded_page_ml_service_fails(
    client, fake_supabase, fake_ml_service
):
    fake_ml_service(lambda request: httpx.Response(502, json={"detail": "model down"}))

    response = client.post(f"{URL}/{MANUSCRIPT_ID}/classify")

    assert response.status_code == 502


def test_classify_requires_login():
    response = TestClient(app).post(
        f"{URL}/classify", files={"file": ("page.png", PNG, "image/png")}
    )

    assert response.status_code in (401, 403)


# ---------- Translation and summary ----------

TRANSLATE_URL = f"/api/translate-manuscripts/{MANUSCRIPT_ID}"
SUMMARIZE_URL = f"/api/summarize-manuscripts/{MANUSCRIPT_ID}"
TRANSLATED = {
    "manuscript_id": MANUSCRIPT_ID,
    "translated_lines": [{"index": 0, "text": "In the name of the Lord."}],
    "success": True,
    "message": "Translation completed successfully",
}


@pytest.fixture
def transcribed_page(fake_supabase):
    page = fake_supabase.tables["manuscript_files"][0]
    page.update(
        status="transcribed",
        transcription=[{"index": 0, "text": "In nomine domini"}],
        summary="An old summary",
    )
    return page


def test_translation_is_saved_and_marks_page_translated(
    client, transcribed_page, fake_ml_service
):
    fake_ml_service(lambda request: httpx.Response(200, json=TRANSLATED))

    response = client.post(TRANSLATE_URL, json={"type": "sentences"})

    assert response.status_code == 200
    assert transcribed_page["status"] == "translated"
    assert transcribed_page["translation"] == {
        "type": "sentences",
        "lines": [{"index": 0, "text": "In the name of the Lord."}],
    }
    assert transcribed_page["summary"] is None  # made from the old translation
    [entry] = client.get(URL).json()
    assert entry["translation"]["type"] == "sentences"


def test_failed_translation_keeps_the_status(client, transcribed_page, fake_ml_service):
    fake_ml_service(lambda request: httpx.Response(500, json={"detail": "boom"}))

    response = client.post(TRANSLATE_URL, json={"type": "full"})

    assert response.status_code == 502
    assert transcribed_page["status"] == "transcribed"


def test_summary_is_saved_and_marks_page_summarized(
    client, transcribed_page, fake_ml_service
):
    transcribed_page.update(
        status="translated",
        translation={
            "type": "lines",
            "lines": [
                {"index": 1, "text": "sell a field."},
                {"index": 0, "text": "We, the abbess,"},
            ],
        },
    )
    requests = fake_ml_service(
        lambda request: httpx.Response(200, json={"summary": " A sale of a field. "})
    )

    response = client.post(SUMMARIZE_URL)

    assert response.status_code == 200
    assert response.json() == {
        "manuscript_id": MANUSCRIPT_ID,
        "summary": "A sale of a field.",
        "status": "summarized",
    }
    # The translated lines are sent in reading order, as one text, with the
    # transcription, the manuscript's classes and the page image
    assert json.loads(requests[0].content) == {
        "plan": "Summarize",
        "text": "We, the abbess, sell a field.",
        "original": "In nomine domini",
        "details": {"Document type": "Religious"},
        "image": base64.b64encode(b"png bytes").decode(),
        "image_type": "image/png",
    }
    assert transcribed_page["status"] == "summarized"
    [entry] = client.get(URL).json()
    assert entry["summary"] == "A sale of a field."


def test_summary_needs_a_translation(client, transcribed_page, fake_ml_service):
    response = client.post(SUMMARIZE_URL)

    assert response.status_code == 409
    assert transcribed_page["status"] == "transcribed"


def test_summary_ml_service_fails(client, transcribed_page, fake_ml_service):
    transcribed_page.update(
        status="translated",
        translation={"type": "full", "lines": [{"index": 0, "text": "Some text"}]},
    )
    fake_ml_service(lambda request: httpx.Response(502, json={"detail": "quota"}))

    response = client.post(SUMMARIZE_URL)

    assert response.status_code == 502
    assert transcribed_page["status"] == "translated"


def test_summary_of_other_users_manuscript_is_not_found(client, fake_supabase):
    response = client.post(f"/api/summarize-manuscripts/{OTHER_USERS_MANUSCRIPT_ID}")

    assert response.status_code == 404


# ---------- Correction model ----------

CORRECT_URL = "/api/correct-manuscripts"
CORRECTION_RESULT = {
    "manuscript_id": MANUSCRIPT_ID,
    "corrected_lines": {},
    "success": True,
    "message": "Correction completed successfully",
}


@pytest.fixture
def three_lines(fake_supabase):
    page = fake_supabase.tables["manuscript_files"][0]
    page["status"] = "transcribed"
    page["transcription"] = [
        {"index": 0, "text": "In nomine"},
        {"index": 1, "text": "dornini nostri"},
        {"index": 2, "text": "Amen"},
    ]
    return fake_supabase


def correct(client, lines):
    return client.post(
        f"{CORRECT_URL}/{MANUSCRIPT_ID}",
        json={"manuscript_id": MANUSCRIPT_ID, "lines": lines},
    )


def test_correction_checks_only_the_requested_lines(
    client, three_lines, fake_ml_service
):
    requests = fake_ml_service(
        lambda request: httpx.Response(200, json=CORRECTION_RESULT)
    )

    response = correct(client, [{"index": 1}])

    assert response.status_code == 200
    [sent] = requests
    # The text comes from the database, only line 1 is sent
    [line] = json.loads(sent.read())["lines"]
    assert (line["index"], line["text"]) == (1, "dornini nostri")


def test_correction_without_lines_checks_all_lines(
    client, three_lines, fake_ml_service
):
    requests = fake_ml_service(
        lambda request: httpx.Response(200, json=CORRECTION_RESULT)
    )

    response = correct(client, [])

    assert response.status_code == 200
    [sent] = requests
    assert [line["index"] for line in json.loads(sent.read())["lines"]] == [0, 1, 2]


def test_correction_of_unknown_lines_does_not_call_the_ml_service(
    client, three_lines, fake_ml_service
):
    requests = fake_ml_service(
        lambda request: httpx.Response(200, json=CORRECTION_RESULT)
    )

    response = correct(client, [{"index": 7}])

    assert response.status_code == 200
    assert response.json()["corrected_lines"] == {}
    assert requests == []


# "dornini nostri": Kraken was unsure about "dornini" (0.2) and sure about "nostri"
UNSURE_LINE = {
    "index": 0,
    "text": "dornini nostri",
    "char_confidences": [0.9, 0.9, 0.2, 0.9, 0.9, 0.9, 0.9]
    + [0.9, 0.9, 0.9, 0.9, 0.9, 0.9, 0.9],
}
SURE_LINE = {"index": 1, "text": "Amen", "char_confidences": [0.9, 0.9, 0.9, 0.9]}

# The correction model changes "dornini" -> "domini" and "nostri" -> "nostra"
FIXED_BOTH_WORDS: dict[str, Any] = {
    **CORRECTION_RESULT,
    "corrected_lines": {
        "0": {
            "original": "dornini nostri",
            "corrected": "domini nostra",
            "corrections": [
                {
                    "type": "substitution",
                    "original": "r",
                    "corrected": "m",
                    "start": 2,
                    "end": 3,
                },
                {
                    "type": "deletion",
                    "original": "n",
                    "corrected": "",
                    "start": 3,
                    "end": 4,
                },
                {
                    "type": "substitution",
                    "original": "i",
                    "corrected": "a",
                    "start": 13,
                    "end": 14,
                },
            ],
        }
    },
}


def test_correction_skips_lines_without_uncertain_words(
    client, fake_supabase, fake_ml_service
):
    fake_supabase.tables["manuscript_files"][0]["transcription"] = [
        UNSURE_LINE,
        SURE_LINE,
    ]
    requests = fake_ml_service(
        lambda request: httpx.Response(200, json=CORRECTION_RESULT)
    )

    response = correct(client, [])

    assert response.status_code == 200
    [sent] = requests
    # Only the text is sent, not the numbers
    assert json.loads(sent.read())["lines"] == [{"index": 0, "text": "dornini nostri"}]


def test_correction_keeps_only_fixes_to_uncertain_words(
    client, fake_supabase, fake_ml_service
):
    fake_supabase.tables["manuscript_files"][0]["transcription"] = [UNSURE_LINE]
    fake_ml_service(lambda request: httpx.Response(200, json=FIXED_BOTH_WORDS))

    response = correct(client, [])

    assert response.status_code == 200
    line = response.json()["corrected_lines"]["0"]
    # Kraken was sure about "nostri", so the change to it is thrown away
    assert line["corrected"] == "domini nostri"
    assert [fix["start"] for fix in line["corrections"]] == [2, 3]


def test_correction_keeps_all_fixes_without_confidences(
    client, three_lines, fake_ml_service
):
    # three_lines has no numbers, so all changes are kept
    fake_ml_service(lambda request: httpx.Response(200, json=FIXED_BOTH_WORDS))

    response = correct(client, [])

    assert response.json()["corrected_lines"]["0"]["corrected"] == "domini nostra"


def test_correction_drops_lines_with_only_sure_fixes(
    client, fake_supabase, fake_ml_service
):
    sure_first_word = {
        **UNSURE_LINE,
        "char_confidences": [0.9] * 7 + [0.9, 0.2] + [0.9] * 5,
    }
    fake_supabase.tables["manuscript_files"][0]["transcription"] = [sure_first_word]
    only_first_word = {
        **CORRECTION_RESULT,
        "corrected_lines": {
            "0": {
                **FIXED_BOTH_WORDS["corrected_lines"]["0"],
                "corrected": "domini nostri",
                "corrections": FIXED_BOTH_WORDS["corrected_lines"]["0"]["corrections"][
                    :2
                ],
            }
        },
    }
    fake_ml_service(lambda request: httpx.Response(200, json=only_first_word))

    response = correct(client, [])

    assert response.json()["corrected_lines"] == {}


def test_correction_skips_words_that_are_only_a_little_unsure(
    client, fake_supabase, fake_ml_service
):
    # 0.4 is below 0.5 (yellow) but not below 0.3, so no suggestion is asked for
    a_little_unsure = {**UNSURE_LINE, "char_confidences": [0.9, 0.9, 0.4] + [0.9] * 11}
    fake_supabase.tables["manuscript_files"][0]["transcription"] = [a_little_unsure]
    requests = fake_ml_service(
        lambda request: httpx.Response(200, json=CORRECTION_RESULT)
    )

    response = correct(client, [])

    assert response.status_code == 200
    assert response.json()["corrected_lines"] == {}
    assert requests == []


def test_correction_is_not_offered_for_other_languages(
    client, fake_supabase, fake_ml_service
):
    fake_supabase.tables["manuscripts"][0]["language"] = "Middle Dutch"
    fake_supabase.tables["manuscript_files"][0]["transcription"] = [UNSURE_LINE]
    requests = fake_ml_service(
        lambda request: httpx.Response(200, json=FIXED_BOTH_WORDS)
    )

    response = correct(client, [])

    assert response.status_code == 200
    assert response.json()["success"] is False
    assert "Latin and French" in response.json()["message"]
    assert requests == []


def test_correction_works_for_latin_pages(client, fake_supabase, fake_ml_service):
    fake_supabase.tables["manuscripts"][0]["language"] = "Latin"
    fake_supabase.tables["manuscript_files"][0]["transcription"] = [UNSURE_LINE]
    fake_ml_service(lambda request: httpx.Response(200, json=FIXED_BOTH_WORDS))

    response = correct(client, [])

    assert response.json()["corrected_lines"]["0"]["corrected"] == "domini nostri"
