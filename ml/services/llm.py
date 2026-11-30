"""Ask a language model a question and get the answer in a fixed format.

Used by the classifier (services/classification.py: question + page image) and the
summarizer (services/summarization.py: question + translated text).
The answer must fit a pydantic model, e.g. Classification: every field is a string,
and a Literal field may only take one of its allowed values.

The models, chosen by name:
  claude-haiku-5-5          Claude (Anthropic). Needs ANTHROPIC_API_KEY in ml/.env
  claude-sonnet-5-5         (Haiku is the default: cheap. Sonnet is better but ~10x the price)
  gemini:gemini-3.5-flash   Google Gemini (any model name from Google). Needs GEMINI_API_KEY in ml/.env
  openai:gpt-5-mini         OpenAI (any model name from OpenAI). Needs OPENAI_API_KEY in ml/.env
  ollama:qwen3-vl            a model served by Ollama (OLLAMA_URL in ml/.env), e.g. on the user's computer
  local:Qwen/Qwen3.5-4B     a free model that runs inside the ML service, like the translation models
                            (any vision-language model on Hugging Face). Downloaded into ml/models the
                            first time; uses the GPU if there is room, else the CPU. See services/local_llm.py

The app uses the model set in ml/.env (CLASSIFIER_MODEL, default claude-haiku-5-5), unless the
user picked another one on the Models page: then the backend sends the model and the user's
own API key with the request. The tests in ml/eval/ can try any of them with --model.
"""

import base64
import json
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


class ApiKeyRejected(RuntimeError):
    """The provider did not accept the API key (wrong, revoked, or without access to the model)."""


# The paid models users can pick on the Models page (any other name of these providers works too)
CLAUDE_MODELS = ["claude-haiku-5-5", "claude-sonnet-5-5", "claude-opus-5-5"]
GEMINI_MODELS = ["gemini:gemini-3.5-flash", "gemini:gemini-3-flash-preview", "gemini:gemini-3.1-pro-preview"]
OPENAI_MODELS = ["openai:gpt-5-mini", "openai:gpt-5"]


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
        data = json.loads(text[start:end + 1]) if start >= 0 else {}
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


def get_model(choice: str, effort: str | None = None, api_key: str | None = None) -> tuple[Ask, str]:
    """Turn a model name into a function ask(prompt, answer_type=None, image=None).

    With an answer_type the model must answer in that format; without one it answers in
    plain text. Free text is better asked as plain text: inside a forced JSON format some
    models end the text too early (Gemma 4 stopped summaries mid-sentence).

    api_key: the user's own key for Claude or Gemini; without it the key in ml/.env is used.

    Also returns a short name for the model and its settings, used by the tests to save answers.
    """
    if choice.startswith("ollama:"):
        model = choice.split(":", 1)[1]
        return (lambda prompt, answer_type=None, image=None:
                ask_ollama(prompt, answer_type, image, model)), choice
    if choice.startswith("local:"):
        repo = choice.split(":", 1)[1]
        if "/" not in repo:
            raise ValueError(f"Use local:<Hugging Face model>, e.g. local:Qwen/Qwen3.5-4B (not '{choice}')")
        from services.local_llm import ask_local  # loads transformers only when a local model is used
        return (lambda prompt, answer_type=None, image=None:
                ask_local(prompt, answer_type, image, repo)), f"{choice}/greedy"
    if choice.startswith("claude-"):
        key = api_key or settings.anthropic_api_key
        if not key:
            raise ApiKeyRejected("No Claude API key: add one on the Models page")
        effort = effort or "low"
        return (lambda prompt, answer_type=None, image=None:
                ask_claude(prompt, answer_type, image, choice, effort, key)), f"{choice}/{effort}"
    if choice.startswith("gemini:"):
        key = api_key or settings.gemini_api_key
        if not key:
            raise ApiKeyRejected("No Gemini API key: add one on the Models page")
        model = choice.split(":", 1)[1]
        effort = effort or (None if model.startswith("gemini-2") else "low")  # Gemini 2 has no thinking levels
        return (lambda prompt, answer_type=None, image=None:
                ask_gemini(prompt, answer_type, image, model, effort, key)), f"{choice}/{effort or 'default'}"
    if choice.startswith("openai:"):
        key = api_key or settings.openai_api_key
        if not key:
            raise ApiKeyRejected("No OpenAI API key: add one on the Models page")
        model = choice.split(":", 1)[1]
        return (lambda prompt, answer_type=None, image=None:
                ask_openai(prompt, answer_type, image, model, key)), choice
    raise ValueError(f"Unknown model '{choice}'. Use a Claude model (e.g. claude-haiku-5-5), "
                     "gemini:<name> (e.g. gemini:gemini-3.5-flash), openai:<name> (e.g. openai:gpt-5-mini), "
                     "ollama:<name> (e.g. ollama:qwen3-vl) "
                     "or local:<Hugging Face model> (e.g. local:Qwen/Qwen3.5-4B)")


def to_base64(data: bytes) -> str:
    return base64.standard_b64encode(data).decode()


@lru_cache(maxsize=32)
def claude_client(api_key: str) -> anthropic.Anthropic:
    """One client per API key (the server's, or a user's own), reused between requests."""
    return anthropic.Anthropic(api_key=api_key)


def ask_claude(prompt: str, answer_type: type[BaseModel] | None, image: PageImage | None, model: str,
               effort: str, api_key: str):
    """Ask a Claude model."""
    content = [{"type": "text", "text": prompt}]
    if image:
        content.insert(0, {"type": "image", "source": {
            "type": "base64", "media_type": image.media_type, "data": to_base64(image.data)}})
    settings_ = {"model": model, "max_tokens": 4096, "output_config": {"effort": effort},
                 "messages": [{"role": "user", "content": content}]}
    client = claude_client(api_key)
    try:
        if answer_type is None:
            response = client.messages.create(**settings_)
        else:
            response = client.messages.parse(**settings_, output_format=answer_type)
    except (anthropic.AuthenticationError, anthropic.PermissionDeniedError) as error:
        raise ApiKeyRejected("Claude did not accept the API key") from error
    if response.stop_reason == "refusal":
        raise RuntimeError("The model refused to answer")
    if answer_type is None:
        return "".join(block.text for block in response.content if block.type == "text")
    return response.parsed_output


def ask_gemini(prompt: str, answer_type: type[BaseModel] | None, image: PageImage | None, model: str,
               effort: str | None, api_key: str):
    """Ask a Google Gemini model. effort ("low", "high"...) sets how much it thinks; Gemini 3 and newer only."""
    config = {}
    if answer_type:
        # JSON asked in the prompt, not forced with Gemini's responseSchema: forced, a page took
        # ~25 s instead of ~2 s and sometimes ran past the time limit. read_answer() checks it.
        prompt += "\n\n" + json_instructions(answer_type)
        config = {"responseMimeType": "application/json"}
    if effort:
        config["thinkingConfig"] = {"thinkingLevel": effort}
    parts = [{"text": prompt}]
    if image:
        parts.insert(0, {"inline_data": {"mime_type": image.media_type, "data": to_base64(image.data)}})
    body = {"contents": [{"parts": parts}], "generationConfig": config}
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    request = urllib.request.Request(url, json.dumps(body).encode(),
                                     {"Content-Type": "application/json", "x-goog-api-key": api_key})
    for attempt in range(3):
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                reply = json.load(response)
            break
        except urllib.error.HTTPError as error:
            message = error.read()[:300].decode(errors="replace")
            # 429 = too many requests or quota used up, 500/503 = busy: wait a little and try again,
            # but at most ~30 s in total, so the user is not kept waiting
            if error.code in (429, 500, 503) and attempt < 2:
                time.sleep(min(int(error.headers.get("Retry-After") or 0) or 5 * (attempt + 1), 15))
                continue
            if error.code in (401, 403) or "API_KEY_INVALID" in message:
                raise ApiKeyRejected("Gemini did not accept the API key") from None
            if error.code == 429:
                raise QuotaUsedUp("Gemini quota used up (too many requests). Try again later, "
                                  f"or check the plan of GEMINI_API_KEY. Gemini said: {message}") from None
            raise RuntimeError(f"Gemini answered HTTP {error.code}: {message}") from None
    candidates = reply.get("candidates") or [{}]
    if "content" not in candidates[0]:  # Gemini sometimes blocks an answer, e.g. for "safety"
        raise RuntimeError(f"Gemini gave no answer: {candidates[0].get('finishReason') or reply.get('promptFeedback')}")
    text = "".join(part.get("text", "") for part in candidates[0]["content"]["parts"] if not part.get("thought"))
    return read_answer(text, answer_type) if answer_type else text



def ask_openai(prompt: str, answer_type: type[BaseModel] | None, image: PageImage | None, model: str,
               api_key: str):
    """Ask an OpenAI model (Chat Completions). With an answer_type, OpenAI must answer in that
    format (strict JSON Schema); read_answer() still checks the values."""
    content: list[dict] = [{"type": "text", "text": prompt}]
    if image:
        content.insert(0, {"type": "image_url", "image_url": {
            "url": f"data:{image.media_type};base64,{to_base64(image.data)}"}})
    body: dict = {"model": model, "messages": [{"role": "user", "content": content}]}
    if answer_type:
        body["response_format"] = {"type": "json_schema", "json_schema": {
            "name": answer_type.__name__, "schema": answer_format(answer_type), "strict": True}}
    request = urllib.request.Request("https://api.openai.com/v1/chat/completions", json.dumps(body).encode(),
                                     {"Content-Type": "application/json", "Authorization": f"Bearer {api_key}"})
    try:
        with urllib.request.urlopen(request, timeout=120) as response:
            reply = json.load(response)
    except urllib.error.HTTPError as error:
        if error.code in (401, 403):
            raise ApiKeyRejected("OpenAI did not accept the API key") from None
        message = error.read()[:300].decode(errors="replace")
        if error.code == 429:
            raise QuotaUsedUp(f"OpenAI quota used up or too many requests. OpenAI said: {message}") from None
        raise RuntimeError(f"OpenAI answered HTTP {error.code}: {message}") from None
    answer = (reply.get("choices") or [{}])[0].get("message") or {}
    if answer.get("refusal"):
        raise RuntimeError("The model refused to answer")
    text = answer.get("content") or ""
    return read_answer(text, answer_type) if answer_type else text

def ask_ollama(prompt: str, answer_type: type[BaseModel] | None, image: PageImage | None, model: str):
    """Ask a model served by Ollama (OLLAMA_URL in ml/.env). With an answer_type, Ollama is given
    the answer format (JSON Schema), and read_answer() still checks the values."""
    message = {"role": "user", "content": prompt}
    if image:
        message["images"] = [to_base64(image.data)]
    body = {"model": model, "messages": [message], "stream": False,
            "options": {"temperature": 0}}  # the most likely answer, so the same page gives the same result
    if answer_type:
        body["format"] = answer_format(answer_type)
    request = urllib.request.Request(f"{settings.ollama_url.rstrip('/')}/api/chat", json.dumps(body).encode(),
                                     {"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=600) as response:  # a large model on a CPU is slow
            reply = json.load(response)
    except urllib.error.HTTPError as error:
        raise RuntimeError(f"Ollama answered HTTP {error.code}: {error.read()[:300].decode(errors='replace')}") from None
    except urllib.error.URLError as error:
        raise RuntimeError(f"Ollama is not reachable at {settings.ollama_url}: {error.reason}") from None
    text = reply.get("message", {}).get("content", "")
    return read_answer(text, answer_type) if answer_type else text


def ollama_models() -> list[str]:
    """The models Ollama serves right now, as choices ("ollama:<name>"). Raises if Ollama is not reachable."""
    try:
        with urllib.request.urlopen(f"{settings.ollama_url.rstrip('/')}/api/tags", timeout=5) as response:
            tags = json.load(response)
    except (urllib.error.URLError, TimeoutError) as error:
        reason = getattr(error, "reason", error)
        raise RuntimeError(f"Ollama is not reachable at {settings.ollama_url}: {reason}") from None
    return [f"ollama:{model['name']}" for model in tags.get("models", [])]
