"""End-to-end verification pipeline for ClauseProof.

Connects the three layers:
  1. pii_redactor.redact_text  - local PII redaction BEFORE any network call.
  2. Nebius Token Factory VL   - nvidia/Nemotron-3.5-Super-VL extracts a JSON
     evidence dict from the image (defensive parsing; no strict JSON schema
     with maxItems: that combination is known to cause model loops).
  3. verifier.evaluate_rule    - deterministic, code-based verdict.

Privacy invariants:
- context_text is ALWAYS redacted locally (pii_redactor.redact_text) BEFORE
  the prompt is built; raw context text is never sent anywhere.
- The image is read locally and encoded as a base64 data URL; the MIME type is
  detected from the file extension (.png, .jpg/.jpeg, .webp).

Robustness invariants:
- message.content may be a str or a list of parts; both are flattened.
- Optional markdown ```json fences (and stray "json" markers) are stripped
  before parsing; a brace-span fallback is used as a last resort.
- Any parse failure yields extracted_evidence={"unclear_fields": [...]} so
  verifier.evaluate_rule returns INCONCLUSIVE deterministically. This module
  never raises because of model output.
- NEBIUS_API_KEY is only required when `client is None` (os.environ lookup;
  callers may inject any compatible client, e.g. for tests).
"""

from __future__ import annotations

import base64
import json
import os
import time

from openai import OpenAI

from pii_redactor import redact_text
from verifier import evaluate_rule, required_evidence_fields

MODEL_NAME = "nvidia/Nemotron-3.5-Super-VL"
NEBIUS_BASE_URL = "https://api.tokenfactory.nebius.com/v1/"
MAX_TOKENS = 1500

_MIME_BY_EXT = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
}

_PROMPT_TEMPLATE = (
    "You are extracting structured evidence for a compliance check. "
    "Respond with ONLY a valid JSON object (no markdown, no commentary) "
    "containing these keys: {fields}. "
    "Use null for any value you cannot read confidently, and list the names of "
    "unreadable keys in an extra \"unclear_fields\" array. {context_block}"
)


def _image_data_url(image_path: str) -> str:
    ext = os.path.splitext(image_path)[1].lower()
    mime = _MIME_BY_EXT.get(ext)
    if mime is None:
        raise ValueError(
            f"unsupported image extension {ext!r}; expected one of {sorted(_MIME_BY_EXT)}"
        )
    with open(image_path, "rb") as handle:
        encoded = base64.b64encode(handle.read()).decode("ascii")
    return f"data:{mime};base64,{encoded}"


def _build_prompt(rule: dict, redacted_context: str) -> str:
    fields = ", ".join(required_evidence_fields(rule))
    context_block = (f"Context (PII redacted): {redacted_context}"
                     if redacted_context else "")
    return _PROMPT_TEMPLATE.format(fields=fields, context_block=context_block)


def _content_to_text(content) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for part in content:
            if isinstance(part, dict):
                parts.append(str(part.get("text", "")))
            elif isinstance(part, str):
                parts.append(part)
        return "".join(parts)
    return ""


def _strip_json_fences(text: str) -> str:
    text = text.strip()
    if text.startswith("```"):
        text = text[3:]
        if text[:4].casefold() == "json":
            text = text[4:]
        text = text.strip()
        if text.endswith("```"):
            text = text[:-3]
    return text.strip()


def _parse_evidence(content_text: str, rule: dict):
    """Return (extracted_evidence, parse_error) from raw model output text."""
    required = required_evidence_fields(rule)
    text = _strip_json_fences(content_text)
    candidates = [text]
    start, end = text.find("{"), text.rfind("}")
    if start != -1 and end > start:
        candidates.append(text[start:end + 1])
    for candidate in candidates:
        try:
            parsed = json.loads(candidate)
        except ValueError:
            continue
        if isinstance(parsed, dict):
            return parsed, None
        return ({"unclear_fields": list(required)},
                f"expected a JSON object, got {type(parsed).__name__}")
    return ({"unclear_fields": list(required)},
            f"model output was not valid JSON: {content_text[:120]!r}")


def verify_evidence(image_path: str, rule: dict,
                    context_text: str = "", client=None) -> dict:
    """Run one image through redaction -> VL extraction -> rule evaluation.

    Returns an auditable trace dict with keys: model, latency_s, usage,
    redaction_counts, extracted_evidence, result, parse_error.
    """
    if client is None:
        client = OpenAI(
            base_url=NEBIUS_BASE_URL,
            api_key=os.environ["NEBIUS_API_KEY"],
        )

    redacted_context, redaction_counts = redact_text(context_text)
    data_url = _image_data_url(image_path)
    prompt = _build_prompt(rule, redacted_context)

    started = time.perf_counter()
    response = client.chat.completions.create(
        model=MODEL_NAME,
        max_tokens=MAX_TOKENS,
        temperature=0.0,
        extra_body={"chat_template_kwargs": {"enable_thinking": False}},
        messages=[{
            "role": "user",
            "content": [
                {"type": "text", "text": prompt},
                {"type": "image_url", "image_url": {"url": data_url}},
            ],
        }],
    )
    latency_s = time.perf_counter() - started

    message = response.choices[0].message
    content_text = _content_to_text(message.content)
    extracted_evidence, parse_error = _parse_evidence(content_text, rule)
    result = evaluate_rule(rule, extracted_evidence)

    return {
        "model": MODEL_NAME,
        "latency_s": latency_s,
        "usage": getattr(response, "usage", None),
        "redaction_counts": redaction_counts,
        "extracted_evidence": extracted_evidence,
        "result": result,
        "parse_error": parse_error,
    }