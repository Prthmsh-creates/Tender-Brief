"""The ONLY file that talks to Gemini. Swap providers by replacing GeminiLLM.

Also contains MockLLM so the whole pipeline can be tested without an API key.
Privacy: we never log prompts, documents or model answers, only error codes.
"""
import json
import logging
import time

from pydantic import ValidationError

from app.config import get_api_key, get_model_name

log = logging.getLogger("tender.llm")
RETRY_STATUS = (429, 500, 502, 503, 504)
BACKOFF_SECONDS = (2, 5, 10)   # free tier has per-minute limits, so we wait and retry


class LLMError(Exception):
    """Safe-to-show message; never contains document text."""


def _extract_json(text: str) -> str:
    """Models sometimes wrap JSON in ``` fences or add a sentence. Keep the outer {...}."""
    t = (text or "").strip()
    start, end = t.find("{"), t.rfind("}")
    return t[start:end + 1] if start != -1 and end > start else t


class BaseLLM:
    def generate(self, task, system, prompt, schema, images=None):
        raise NotImplementedError

    def generate_text(self, system, prompt, images=None) -> str:
        raise NotImplementedError


class GeminiLLM(BaseLLM):
    def __init__(self, api_key=None, model=None):
        key = api_key or get_api_key()
        if not key:
            raise LLMError("No Gemini API key found. Put GEMINI_API_KEY in your .env file (see README).")
        from google import genai            # imported here so tests run without the SDK
        from google.genai import types
        self._types = types
        # A hung request would freeze the whole analysis, so every call has a time limit.
        self._client = genai.Client(api_key=key, http_options=types.HttpOptions(timeout=180_000))
        self._model = model or get_model_name()
        # Extraction does not need long "thinking"; switching it off makes every call much faster.
        # If a model refuses that setting we notice (HTTP 400) and continue without it.
        self._thinking_off = True

    def _call(self, system, prompt, images, json_mode):
        parts = [prompt] + [self._types.Part.from_bytes(data=img, mime_type="image/png") for img in (images or [])]
        settings = dict(
            system_instruction=system,
            temperature=0.0,                 # extraction, not creativity: same input -> same output
            response_mime_type="application/json" if json_mode else "text/plain",
        )
        if self._thinking_off and hasattr(self._types, "ThinkingConfig"):
            settings["thinking_config"] = self._types.ThinkingConfig(thinking_budget=0)
        try:
            resp = self._client.models.generate_content(
                model=self._model, contents=parts, config=self._types.GenerateContentConfig(**settings))
        except Exception as e:
            if self._thinking_off and getattr(e, "code", None) == 400:
                self._thinking_off = False   # this model does not allow switching thinking off
                return self._call(system, prompt, images, json_mode)
            raise
        return resp.text or ""

    def _with_retries(self, fn):
        for attempt, wait in enumerate(BACKOFF_SECONDS + (None,)):
            try:
                return fn()
            except Exception as e:
                code = getattr(e, "code", None)
                # 429/5xx = Google is busy; no code = timeout or network hiccup (retried twice only).
                transient = code in RETRY_STATUS or (code is None and attempt < 2)
                if transient and wait is not None:
                    log.debug("AI service busy or slow (status %s), retry %d", code, attempt + 1)  # normal, so not shown
                    time.sleep(wait)
                    continue
                # str(e) is NOT included: error text can echo request content.
                raise LLMError(f"The AI service returned an error (code {code})." if code
                               else "The AI service could not be reached.") from None

    def generate(self, task, system, prompt, schema, images=None):
        schema_text = json.dumps(schema.model_json_schema())
        full = f"{prompt}\n\nReturn ONLY a JSON object that matches this JSON schema:\n{schema_text}"
        for _ in range(2):                   # one automatic repair attempt
            raw = self._with_retries(lambda: self._call(system, full, images, True))
            try:
                return schema.model_validate_json(_extract_json(raw))
            except (ValidationError, ValueError) as e:
                full = (f"{prompt}\n\nYour previous answer did not match the required JSON schema "
                        f"({str(e)[:400]}). Return ONLY a corrected JSON object for this schema:\n{schema_text}")
        raise LLMError("The AI returned an answer in an unexpected format. Please try again.")

    def generate_text(self, system, prompt, images=None) -> str:
        return self._with_retries(lambda: self._call(system, prompt, images, False))


class MockLLM(BaseLLM):
    """Returns canned answers per task name. Lets us test everything offline."""

    def __init__(self, responses):
        self.responses, self.calls = responses, []

    def generate(self, task, system, prompt, schema, images=None):
        self.calls.append(task)
        r = self.responses[task]
        r = r(prompt) if callable(r) else r
        return schema.model_validate(r) if isinstance(r, dict) else r

    def generate_text(self, system, prompt, images=None) -> str:
        self.calls.append("transcribe")
        return self.responses.get("transcribe", "[transcribed text]")
