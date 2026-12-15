"""Ask a language model a question and get the answer in a fixed format.

Used by the classifier (services/classification.py: question + page image), the full
translation (services/translation.py, Gemini only) and the
summarizer (services/summarization.py: transcription, translation and page image; a second
call checks the summary).
The answer must fit a pydantic model, e.g. Classification: every field is a string,
and a Literal field may only take one of its allowed values.

The models, chosen by name:
  claude-haiku-5-5          Claude (Anthropic). Needs ANTHROPIC_API_KEY in ml/.env
  claude-sonnet-5-5         (Haiku is the default: cheap. Sonnet is better but ~10x the price)
  gemini:gemini-3.5-flash   Google Gemini (any model name from Google). Needs GEMINI_API_KEY in ml/.env
  local:Qwen/Qwen3.5-4B     a free model that runs inside the ML service, like the translation models
                            (any vision-language model on Hugging Face). Downloaded into ml/models the
                            first time; uses the GPU if there is room, else the CPU. See services/local_llm.py
  ollama:<model>            open models run by Ollama on your own machine (e.g. ollama:qwen2.5vl:7b),
                            at OLLAMA_URL in ml/.env. ollama:<model>@<effort> sets how much a thinking
                            model thinks, e.g. ollama:qwen3.5:9b@none (no thinking) or @low

The app uses the model set in ml/.env (CLASSIFIER_MODEL, default claude-haiku-5-5).
The tests in ml/eval/ can try any of them with --model.
"""

import base64
import json
import re
import time
import typing
import urllib.error
import urllib.request
from collections.abc import Callable
from functools import lru_cache

import anthropic
from pydantic import BaseModel

from app.config import settings


class QuotaUsedUp(RuntimeError):
    """The model's provider refuses more requests for now (e.g. Gemini's free tier: 20 per day)."""


class PageImage(typing.NamedTuple):
    data: bytes
    media_type: str  # "image/jpeg" or "image/png"


# ask(prompt, answer_type=None, image=None) -> an answer_type object,
# or plain text when answer_type is None (e.g. a summary)
Ask = Callable[..., typing.Any]


def answer_format(answer_type: type[BaseModel]) -> dict:
    """Describe the answer we want: its fields, with their allowed values (JSON Schema)."""
    fields = {}
    for name, field in answer_type.model_fields.items():
        allowed_values = typing.get_args(field.annotation)  # e.g. ("Charter", "Register", ...), or () for free text
        fields[name] = {"type": "string"}
        if allowed_values:
            fields[name]["enum"] = list(allowed_values)
    return {"type": "object", "properties": fields, "required": list(fields), "additionalProperties": False}


def allowed_values(answer_type: type[BaseModel]) -> dict[str, tuple]:
    """e.g. {"script": ("Caroline", ...), "century": ()}: () means free text."""
    return {name: typing.get_args(field.annotation) for name, field in answer_type.model_fields.items()}


def json_instructions(answer_type: type[BaseModel]) -> str:
    fields = allowed_values(answer_type)
    example = json.dumps({name: "..." for name in fields})
    rules = [f'- {name}: one of {json.dumps(list(values))}' for name, values in fields.items() if values]
    return "Answer with JSON only, no other text, in this format:\n" + example + "\n" + "\n".join(rules)


def read_answer(text: str, answer_type: type[BaseModel]):
    """Read the JSON in the answer and fix small mistakes, so one odd value does not lose the page."""
    start, end = text.find("{"), text.rfind("}")
    try:
        # strict=False: some models put line breaks inside a string
        data = json.loads(text[start:end + 1], strict=False) if start >= 0 else {}
    except json.JSONDecodeError:
        data = {}
    if not data:
        raise RuntimeError(f"The model did not answer in JSON: {text[:200]}")
    fixed = {}
    for name, values in allowed_values(answer_type).items():
        value = str(data.get(name) or "unknown").strip()
        if values and value not in values:
            # e.g. "textualis", or "Swabia" for "Swabia (Southwest Germany, Switzerland, Alsace)"
            same = [v for v in values
                    if value.lower() in (v.lower(), v.split(" (")[0].lower())]
            # A value outside the list (e.g. script "Insular") becomes "Other"; an empty
            # answer stays "unknown" (see above)
            fallback = "Other" if "Other" in values else "unknown" if "unknown" in values else values[0]
            value = same[0] if same else fallback
        fixed[name] = value
    return answer_type.model_validate(fixed)


def get_model(choice: str, effort: str | None = None) -> tuple[Ask, str]:
    """Turn a model name into a function ask(prompt, answer_type=None, image=None).

    With an answer_type the model must answer in that format; without one it answers in
    plain text. Free text is better asked as plain text: inside a forced JSON format some
    models end the text too early (Gemma 4 stopped summaries mid-sentence).

    Also returns a short name for the model and its settings, used by the tests to save answers.
    """
    if choice.startswith("local:"):
        repo = choice.split(":", 1)[1]
        if "/" not in repo:
            raise ValueError(f"Use local:<Hugging Face model>, e.g. local:Qwen/Qwen3.5-4B (not '{choice}')")
        from services.local_llm import ask_local  # loads transformers only when a local model is used
        return (lambda prompt, answer_type=None, image=None:
                ask_local(prompt, answer_type, image, repo)), f"{choice}/greedy"
    if choice.startswith("claude-"):
        if not settings.anthropic_api_key:
            raise ValueError("Put ANTHROPIC_API_KEY=... in ml/.env to use Claude")
        effort = effort or "low"
        return (lambda prompt, answer_type=None, image=None:
                ask_claude(prompt, answer_type, image, choice, effort)), f"{choice}/{effort}"
    if choice.startswith("gemini:"):
        if not settings.gemini_api_key:
            raise ValueError("Put GEMINI_API_KEY=... in ml/.env to use Gemini")
        model = choice.split(":", 1)[1]
        # Gemini 2 and Gemma (open models, also served by the Gemini API) have no thinking levels
        effort = effort or (None if model.startswith(("gemini-2", "gemma")) else "low")
        return (lambda prompt, answer_type=None, image=None:
                ask_gemini(prompt, answer_type, image, model, effort)), f"{choice}/{effort or 'default'}"
    if choice.startswith("ollama:"):
        model = choice.split(":", 1)[1]
        # effort: how long a thinking model thinks (e.g. low for gpt-oss); None = the model's default.
        # "@effort" in the name sets it for this model only (e.g. ollama:qwen3.5:9b@none)
        model, _, own_effort = model.partition("@")
        effort = own_effort or effort
        return (lambda prompt, answer_type=None, image=None: ask_openai_compatible(
            prompt, answer_type, image, model, settings.ollama_url.rstrip("/") + "/v1", None, effort)), \
            f"{choice}/t0" + (f"/{effort}" if effort and not own_effort else "")  # the name as given, for the tests
    raise ValueError(f"Unknown model '{choice}'. Use a Claude model (e.g. claude-haiku-5-5), "
                     "gemini:<name> (e.g. gemini:gemini-3.5-flash), local:<Hugging Face model> (e.g. local:Qwen/Qwen3.5-4B) "
                     "or ollama:<model>")


def to_base64(data: bytes) -> str:
    return base64.standard_b64encode(data).decode()


@lru_cache
def claude_client() -> anthropic.Anthropic:
    return anthropic.Anthropic(api_key=settings.anthropic_api_key)


def ask_claude(prompt: str, answer_type: type[BaseModel] | None, image: PageImage | None, model: str, effort: str):
    """Ask a Claude model."""
    content = [{"type": "text", "text": prompt}]
    if image:
        content.insert(0, {"type": "image", "source": {
            "type": "base64", "media_type": image.media_type, "data": to_base64(image.data)}})
    settings_ = {"model": model, "max_tokens": 4096, "output_config": {"effort": effort},
                 "messages": [{"role": "user", "content": content}]}
    if answer_type is None:
        response = claude_client().messages.create(**settings_)
    else:
        response = claude_client().messages.parse(**settings_, output_format=answer_type)
    if response.stop_reason == "refusal":
        raise RuntimeError("The model refused to answer")
    if answer_type is None:
        return "".join(block.text for block in response.content if block.type == "text")
    return response.parsed_output


# Gemini keys whose daily quota is used up, with the model: (key, model). The free tier counts
# requests per day for each model and key, so another key (or model) can go on.
used_up_gemini_keys: set[tuple[str, str]] = set()
# Longest wait after "too many requests per minute", in seconds (Gemini, Ollama).
# Short for the app, so the user is not kept waiting; the benchmark (eval/llm_benchmark) waits
# longer instead of failing.
MAX_RATE_LIMIT_WAIT = 15
# Seconds to wait for a Gemini answer. Gemini 3.6 Flash with a page image and a long text
# sometimes takes more than a minute (a summary failed at 60 s), and Gemma 4 31B too.
# The backend waits up to 600 s for a whole summary (up to 6 calls).
GEMINI_TIMEOUT = 120
LOCAL_SERVER_TIMEOUT = 300  # seconds; local models (Ollama) can be slow


def gemini_key(model: str) -> str:
    """The first key in GEMINI_API_KEY (one key, or several separated by commas) with quota left for model."""
    keys = [key.strip() for key in (settings.gemini_api_key or "").split(",") if key.strip()]
    for key in keys:
        if (key, model) not in used_up_gemini_keys:
            return key
    raise QuotaUsedUp(f"The daily Gemini quota for {model} is used up on all {len(keys)} key(s) in GEMINI_API_KEY. "
                      "Add another key (several keys: separated by commas) or try again tomorrow.")


def ask_gemini(prompt: str, answer_type: type[BaseModel] | None, image: PageImage | None, model: str,
               effort: str | None = None):
    """Ask a Google Gemini model. effort ("low", "high"...) sets how much it thinks; Gemini 3 and newer only."""
    config = {}
    if answer_type:
        # JSON asked in the prompt, not forced with Gemini's responseSchema: forced, a page took
        # ~25 s instead of ~2 s and sometimes ran past the time limit. read_answer() checks it.
        prompt += "\n\n" + json_instructions(answer_type)
        if not model.startswith("gemma"):  # the API has no JSON mode for Gemma; read_answer() finds the JSON
            config = {"responseMimeType": "application/json"}
    if effort:
        config["thinkingConfig"] = {"thinkingLevel": effort}
    parts = [{"text": prompt}]
    if image:
        parts.insert(0, {"inline_data": {"mime_type": image.media_type, "data": to_base64(image.data)}})
    body = {"contents": [{"parts": parts}], "generationConfig": config}
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    reply = None
    while reply is None:
        key = gemini_key(model)
        request = urllib.request.Request(url, json.dumps(body).encode(),
                                         {"Content-Type": "application/json", "x-goog-api-key": key})
        for attempt in range(4):
            try:
                with urllib.request.urlopen(request, timeout=GEMINI_TIMEOUT) as response:
                    reply = json.load(response)
                break
            except urllib.error.HTTPError as error:
                message = error.read()[:2000].decode(errors="replace")
                if error.code == 429 and "PerDay" in message:  # this key's daily quota for this model is used up
                    used_up_gemini_keys.add((key, model))
                    break  # try the next key, if there is one
                # 429 = too many requests per minute, 500/503 = busy: wait a little and try again
                # (the app waits at most ~15 s each time, so the user is not kept waiting)
                if error.code in (429, 500, 503) and attempt < 3:
                    asked = re.search(r'"retryDelay":\s*"(\d+)', message)
                    wait = int(error.headers.get("Retry-After") or 0) or (int(asked[1]) + 1 if asked else 5 * (attempt + 1))
                    time.sleep(min(wait, MAX_RATE_LIMIT_WAIT))
                    continue
                if error.code == 429:
                    raise QuotaUsedUp("Gemini quota used up (too many requests). Try again later, "
                                      f"or check the plan of GEMINI_API_KEY. Gemini said: {message[:300]}") from None
                raise RuntimeError(f"Gemini answered HTTP {error.code}: {message[:300]}") from None
    candidates = reply.get("candidates") or [{}]
    if "content" not in candidates[0]:  # Gemini sometimes blocks an answer, e.g. for "safety"
        raise RuntimeError(f"Gemini gave no answer: {candidates[0].get('finishReason') or reply.get('promptFeedback')}")
    text = "".join(part.get("text", "") for part in candidates[0]["content"]["parts"] if not part.get("thought"))
    return read_answer(text, answer_type) if answer_type else text


def ask_openai_compatible(prompt: str, answer_type: type[BaseModel] | None, image: PageImage | None, model: str,
                          base_url: str, api_key: str | None, effort: str | None = None):
    """Ask a model through the OpenAI chat format, which Ollama offers (and other servers, e.g. llama.cpp).

    temperature 0: the most likely answer, so a rerun gives (nearly) the same result.
    """
    if answer_type:
        prompt += "\n\n" + json_instructions(answer_type)
    content: list[dict] = [{"type": "text", "text": prompt}]
    if image:
        content.insert(0, {"type": "image_url", "image_url": {
            "url": f"data:{image.media_type};base64,{to_base64(image.data)}"}})
    body = {"model": model, "temperature": 0, "messages": [{"role": "user", "content": content}]}
    if effort:
        body["reasoning_effort"] = effort
    headers = {"Content-Type": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    request = urllib.request.Request(f"{base_url}/chat/completions", json.dumps(body).encode(), headers)
    for attempt in range(4):
        try:
            with urllib.request.urlopen(request, timeout=LOCAL_SERVER_TIMEOUT) as response:
                reply = json.load(response)
            break
        except urllib.error.HTTPError as error:
            message = error.read()[:300].decode(errors="replace")
            if error.code == 400 and "does not support thinking" in message and "reasoning_effort" in body:
                # A model without thinking (e.g. phi4) among thinking ones: ask it without the effort
                del body["reasoning_effort"]
                request = urllib.request.Request(f"{base_url}/chat/completions", json.dumps(body).encode(), headers)
                continue
            if error.code in (429, 500, 502, 503) and attempt < 3:
                wait = int(error.headers.get("Retry-After") or 0) or 10 * (attempt + 1)
                time.sleep(min(wait, MAX_RATE_LIMIT_WAIT))
                continue
            if error.code == 429:
                raise QuotaUsedUp(f"{model}: quota used up (too many requests). Said: {message}") from None
            raise RuntimeError(f"{model} answered HTTP {error.code}: {message}") from None
    if reply.get("error"):  # some servers report errors inside a 200 answer
        raise RuntimeError(f"{model} gave an error: {str(reply['error'])[:300]}")
    text = (reply.get("choices") or [{}])[0].get("message", {}).get("content") or ""
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.DOTALL)  # thinking models (e.g. Qwen3)
    if not text.strip():
        raise RuntimeError(f"{model} gave an empty answer")
    return read_answer(text, answer_type) if answer_type else text
