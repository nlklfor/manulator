"""Step 2 of the pipeline: read the text of each line with Kraken (our fine-tuned model, #124).

Uses the line images that step 1 (segmentation.py) saved in
output/segmentation/<image_id>/lines/. Test results and why we chose this model:
docs/research/htr-finetuning.md
"""

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path

from huggingface_hub import hf_hub_download
from kraken import rpred
from kraken.containers import BaselineLine, Segmentation
from kraken.lib import models
from PIL import Image

from services.hf_models import best_device

ML_DIR = Path(__file__).resolve().parents[1]  # ml/, one level above services/
SEGMENTATION_DIR = ML_DIR / "output" / "segmentation"  # where step 1 saved the lines
OUTPUT_DIR = ML_DIR / "output" / "transcription"  # where this step saves its result
MODEL_REPO = "isabusta/manulator-kraken"  # our fine-tuned Kraken (#124) on Hugging Face
MODEL_FILE = ML_DIR / "models" / "catmus-finetuned" / "model.mlmodel"  # where it is saved locally


@dataclass
class TranscribedLine:
    """The text of one line and the confidence of each character.

    There is no confidence for the whole line: an average hides one badly read word
    among many good ones (#255). The backend marks the uncertain words.
    """

    index: int  # same number as the line image from step 1 (0000.png → 0)
    text: str
    char_confidences: list[float] = field(default_factory=list)  # one per character


def run_transcription(data: dict, options: dict | None = None, out_dir=None) -> dict:
    """Called by pipeline.py after "Detect Lines". Reads all lines of one page."""
    image_id = data["image_id"]
    lines_dir = SEGMENTATION_DIR / image_id / "lines"
    out_dir = Path(out_dir) if out_dir else OUTPUT_DIR

    # the GPU if there is one with room (the model is small), else the CPU
    model = models.load_any(str(download_model()), device=best_device(needed_gb=1))
    lines = []
    for path in sorted(lines_dir.glob("*.png")):
        text, char_confidences = read_line(model, Image.open(path))
        lines.append(TranscribedLine(int(path.stem), text, char_confidences))

    json_path = save_as_json(lines, out_dir / image_id / "transcription.json")
    return {"lines": lines, "json_path": json_path}


def download_model() -> Path:
    """Download the model from Hugging Face the first time; after that, use the saved file."""
    if not MODEL_FILE.exists():
        hf_hub_download(MODEL_REPO, MODEL_FILE.name, local_dir=MODEL_FILE.parent)
    return MODEL_FILE


def read_line(model, image: Image.Image) -> tuple[str, list[float]]:
    """Read one line image with Kraken. Returns the text and the confidence of each character.

    The model was trained on baselines (the line the letters sit on). The line image
    has none, so we give it a straight baseline at 3/4 of its height and the whole
    image as its outline. This is how the model was tested (15.8% CER).
    """
    width, height = image.size
    line = BaselineLine(
        id="line",
        baseline=[(0, int(height * 0.75)), (width - 1, int(height * 0.75))],
        boundary=[(0, 0), (width - 1, 0), (width - 1, height - 1), (0, height - 1)],
    )
    page = Segmentation(
        type="baselines",
        imagename="line",
        text_direction="horizontal-lr",
        script_detection=False,
        lines=[line],
    )
    try:
        record = next(rpred.rpred(model, image, page))
    except Exception:  # a tiny image (a speck, not a line): nothing to read
        return "", []
    # strip() removes spaces, so remove their confidences too
    text = record.prediction.strip()
    start = len(record.prediction) - len(record.prediction.lstrip())
    return text, [float(c) for c in record.confidences[start:start + len(text)]]


def save_as_json(lines: list[TranscribedLine], json_path: Path) -> Path:
    """Save the lines as a JSON file and return its path."""
    json_path.parent.mkdir(parents=True, exist_ok=True)
    json_path.write_text(
        json.dumps([asdict(line) for line in lines], indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    return json_path
