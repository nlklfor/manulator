"""Write an English summary of one manuscript page, checked by a second model call.

1. The writer gets the page image, the transcription (original language), its English
   translation and the manuscript's details (document type, century, ...), and writes a
   summary (WRITER_PROMPT).
2. The checker gets the same sources and the summary, and lists every statement the sources
   do not support, every wrong detail and every important point left out (CHECKER_PROMPT).
3. If it found problems, the writer corrects the summary (REVISION_PROMPT) and the checker
   checks the correction: at most SUMMARY_REVIEW_ROUNDS corrections (ml/.env, default 2).
   Every correction is checked; if the last check still finds problems, the last
   correction is kept, as it fixed the problems found before.

So a summary takes 1 model call (no check), or 2 to 2 + 2 * SUMMARY_REVIEW_ROUNDS calls.
Both steps use the app's model: CLASSIFIER_MODEL in ml/.env (see services/llm.py); the
checker can be another model (SUMMARY_CHECKER_MODEL).
Readers use the summary to see in a few seconds what a page is about.

The prompts follow common guidance on summaries:
- writing-centre guides: start with the main point, keep the source's order, use your own
  words, leave out details, examples and opinions;
- plain-language and lay-summary guides: everyday words, active voice, sentences of about
  15 to 20 words, understood on first reading;
- the team's guideline (docs/research/gemini-test/prompts.md): 3 to 4 short sentences, at
  most 80 words, who, what, where and when;
- summary research: the checker covers SummEval's consistency, relevance, coherence and
  fluency, checks the summary fact by fact (as in FActScore), and looks for both facts that
  contradict the source (intrinsic errors) and facts the source does not give (extrinsic).
  Checking with a different model than the writer finds more errors (MAMM-Refine, 2025):
  set SUMMARY_CHECKER_MODEL in ml/.env to use one.
They were tested by hand on made-up pages with typical traps: wrong catalogue details,
Roman dates, garbled lines, a translation that disagrees with the transcription, and a
prayer book page.
"""

import time
from dataclasses import dataclass, field
from typing import Literal

from PIL import UnidentifiedImageError
from pydantic import BaseModel

from app.config import settings
from services.classification import to_jpeg
from services.llm import PageImage, get_model

# Longer sides are made smaller before sending: enough to read the page, and the image is
# sent with every model call
MAX_IMAGE_SIDE = 2000

WRITER_PROMPT = """Summarise one page of a medieval manuscript in plain English for everyday readers. The summary is a short, compressed version of the translation: it gives the main point and its context, so that anyone understands on first reading what the page is about.

{sources}

How to read the sources
- The translation is the easiest to read, but it was made by machine from a text that was also read by machine. For names, numbers, sums, measures, dates and who does what to whom (e.g. who sells and who buys), follow the transcription; use the page image only to confirm it.
- Where the transcription is garbled, treat that passage as unclear, even if the translation reads smoothly there.
- The catalogue details may be wrong. Never take the document type, century, script, language or region from them: name the kind of text from what the page shows, and give a date only if the page states one.

How to write it
1. Find the main point of the page and start with it: what kind of text it is and its main point, as the page states it.
2. Add only the key facts the page gives, in the page's order: who is involved; what is agreed, given, sold, ordered or described; for what price or sum; where; and when.
3. Leave out everything else: witnesses, set phrases, repeated points, examples, side details and long lists. For prayers, psalms and other religious texts, say in a few plain words what they are and what they ask or say, e.g. "short prayers asking God for help"; do not quote them.
4. If the page starts or ends in the middle of a text, say so in a few words. If most of it is too garbled to understand, say so in one short sentence and summarise only what is clear.

Rules
- Use only what the page says: no background knowledge, explanations, opinions or guesses.
- Say it in your own plain words: no quotations and no Latin or other original-language words, unless a name, measure or term has no exact English equivalent.
- Give names of people and places as the text gives them; use a modern place name only if the translation gives it.
- Give dates in the text's own words; do not convert them to the modern calendar.
- Leave out what the page does not say: never write that something is "not mentioned", "not given" or "unknown".

Form
- 2 to 4 short sentences, at most 80 words, in one paragraph, with no headings, lists or markdown.
- Everyday words, and short sentences in the active voice (about 15 to 20 words), e.g. "The page begins with a prayer", not "This page contains the opening of"; "warning", not "admonition"."""

CHECKER_PROMPT = """You check a short summary of one page of a medieval manuscript against its sources. The summary is for everyday readers: a compressed version of the translation in plain English that gives the main point and its context, in 2 to 4 short sentences and at most 80 words, and that states only what the page supports.

{sources}

The summary to check:
<<<
{summary}
>>>

First split the summary into its single facts (who, what, how much, where, when) and check each one against the sources. Then check the whole summary. Look for:
1. Unsupported: a fact that is not in the page, such as background knowledge, an explanation, an opinion, a guess, an identification of a person or place, a modern place name the translation does not give, or a date converted to the modern calendar. The catalogue details are not evidence: report any statement that comes only from them (e.g. the document type, century, region or language) and that the page itself does not show.
2. Wrong: a fact that contradicts the sources: names, numbers, sums, measures, dates, places or roles that differ from the transcription, or who did what to whom stated wrongly. For these, the transcription is right where the translation disagrees.
3. Missing: only the main point and its key facts: what kind of text it is, who is involved, what is agreed, given, sold, ordered or described, for what price or sum, where and when, as far as the page states them.
4. Too much: more than 80 words or more than 4 sentences; quotations or Latin words where plain English would do; side details such as witnesses, set phrases, repeated points or long lists.
5. Hard to read: headings, lists or markdown; sentences longer than 25 words; sentences that do not follow on from each other; words most readers would not know where an everyday word says the same (dates in the text's own words are fine); phrases such as "not mentioned" or "unknown".

Where the transcription is garbled, the summary should only say that the passage is unclear: do not ask for content from it, and do not propose readings of it. Do not ask for anything the page does not support, and do not report other matters of style.

If there is nothing to report, the verdict is "approved" and problems is empty. Otherwise the verdict is "needs changes" and problems lists each problem on its own line: what is wrong, and what to do instead."""

REVISION_PROMPT = """

Your earlier summary:
<<<
{summary}
>>>

A checker compared it with the sources and found these problems:
{problems}

Write the corrected summary. Fix each problem that the sources confirm (where the checker is wrong, follow the sources and the rules above), keep everything that is right, and stay within 80 words."""

ANSWER_ONLY = "\n\nAnswer with the summary only."


class Summary(BaseModel):
    summary: str


class Review(BaseModel):
    # "needs changes" first: an answer without a valid verdict counts as not approved
    verdict: Literal["needs changes", "approved"]
    problems: str


@dataclass
class Page:
    translation: str  # the English translation of the page
    transcription: str = ""  # the text in the original language, as read (and corrected)
    image: PageImage | None = None
    details: dict[str, str] = field(default_factory=dict)  # e.g. {"Document type": "Charter"}


def summarize_page(page: Page) -> Summary:
    """Write a summary of the page, have it checked and corrected (see the top of this file)."""
    ask, _ = get_model(settings.classifier_model)
    # The checker may be another model (SUMMARY_CHECKER_MODEL), which finds more of the writer's errors
    check = get_model(settings.summary_checker_model)[0] if settings.summary_checker_model else ask
    image = page_image(page.image)
    sources = describe_sources(page, has_image=image is not None)
    writer_prompt = WRITER_PROMPT.format(sources=sources)
    started = time.monotonic()
    log(f"Start: writer {settings.classifier_model}, checker "
        f"{settings.summary_checker_model or settings.classifier_model}, "
        f"{'with' if image else 'without'} image, {len(page.transcription)} characters of "
        f"transcription, {len(page.translation)} of translation, "
        f"at most {settings.summary_review_rounds} correction(s)")

    log("1. Writing the summary ...")
    step = time.monotonic()
    summary = clean(ask(writer_prompt + ANSWER_ONLY, image=image))
    log(f"   done in {time.monotonic() - step:.1f}s, {len(summary.split())} words:\n{indent(summary)}")
    if not summary:
        raise RuntimeError("The model gave an empty summary")
    if settings.summary_review_rounds <= 0:
        log(f"Done in {time.monotonic() - started:.1f}s (no check, SUMMARY_REVIEW_ROUNDS=0)")
        return Summary(summary=summary)

    for correction in range(settings.summary_review_rounds + 1):
        log(f"{2 + 2 * correction}. Checking the summary ...")
        step = time.monotonic()
        try:
            review = check(CHECKER_PROMPT.format(sources=sources, summary=summary), Review, image)
        except Exception as error:  # the summary is still useful without the check
            log(f"   check failed after {time.monotonic() - step:.1f}s, keeping the summary: {error}")
            break
        problems = review.problems.strip()
        if review.verdict == "approved" or problems.lower() in ("", "unknown", "none"):
            log(f"   approved in {time.monotonic() - step:.1f}s, after {correction} correction(s)")
            break
        log(f"   needs changes ({time.monotonic() - step:.1f}s):\n{indent(problems)}")
        if correction == settings.summary_review_rounds:
            log("   no corrections left, keeping the last summary")
            break  # no corrections left: keep the last one
        log(f"{3 + 2 * correction}. Correcting the summary ...")
        step = time.monotonic()
        revised = clean(ask(writer_prompt + REVISION_PROMPT.format(summary=summary, problems=problems)
                            + ANSWER_ONLY, image=image))
        if revised:
            summary = revised
            log(f"   done in {time.monotonic() - step:.1f}s, {len(summary.split())} words:\n{indent(summary)}")
        else:
            log(f"   empty answer after {time.monotonic() - step:.1f}s, keeping the earlier summary")
    log(f"Done in {time.monotonic() - started:.1f}s")
    return Summary(summary=summary)


def log(message: str) -> None:
    """One step of the summary in the terminal (docker compose logs ml), shown at once."""
    print(f"[summary] {message}", flush=True)


def indent(text: str) -> str:
    return "\n".join("   | " + line for line in text.splitlines())

def run_summarization(data, option: dict = None) -> Summary:
    return summarize_page(data["page"])

def describe_sources(page: Page, has_image: bool) -> str:
    """The sources as the prompts show them: catalogue details, transcription, translation."""
    parts = []
    if has_image:
        parts.append("The image of the page is attached.")
    details = [f"- {name}: {value}" for name, value in page.details.items() if value and value.strip()]
    if details:
        parts.append("Catalogue details of the manuscript (entered by the user or detected "
                     "automatically, so they may be wrong):\n" + "\n".join(details))
    if page.transcription.strip():
        parts.append("Transcription in the original language (read by handwriting recognition, "
                     "so letters and words may be misread):\n<<<\n" + page.transcription.strip() + "\n>>>")
    parts.append("English translation of the transcription (made by machine, so it may contain wrong "
                 "words, garbled passages and words left untranslated):\n<<<\n"
                 + page.translation.strip() + "\n>>>")
    return "\n\n".join(parts)


def page_image(image: PageImage | None) -> PageImage | None:
    """The image as JPEG with sides of at most MAX_IMAGE_SIDE, or None if it cannot be read."""
    if image is None:
        return None
    try:
        return PageImage(to_jpeg(image.data, MAX_IMAGE_SIDE), "image/jpeg")
    except (UnidentifiedImageError, OSError) as error:
        log(f"Summarizing without the image, it could not be read: {error}")
        return None


def clean(text: str) -> str:
    """The summary without spaces around it or the <<< >>> marks the prompts use."""
    return text.strip().removeprefix("<<<").removesuffix(">>>").strip()
