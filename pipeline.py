"""End-to-end verification pipeline for ClauseProof.

Connects the three layers:
  1. pii_redactor.redact_text  - local PII redaction BEFORE any network call.
  2. Nebius Token Factory VL   - nvidia/Nemotron-3.5-Super-VL extracts a JSON
     evidence dict from the image (defensive parsing; no strict JSON schema
     with maxItems: that combination is known to cause model loops).
  3. verifier.evaluate_rule    - deterministic, code-based verdict.

Per-rule prompt field contracts live in _RULE_FIELD_CONTRACTS: they pass
claimed_condition into the prompt, constrain value vocabularies (e.g.
observation_status in ok/damaged/unclear) and the pipeline normalizes
model-friendly names (total_amount -> total, has_signature_or_stamp ->
signature_or_stamp) before evaluation. No strict JSON schema with maxItems.

Privacy invariants:
- context_text is ALWAYS redacted locally (pii_redactor.redact_text) BEFORE
  the prompt is built; raw context text is never sent anywhere.
- The image is read locally and encoded as a base64 data URL; the MIME type is
  detected from the file extension (.png, .jpg/.jpeg, .webp).

Robustness invariants:
- message.content may be a str or a list of parts; both are flattened.
- Optional markdown ```json fences (and stray "json" markers) are stripped
  before parsing; a brace-span fallback is used as a last resort.
- Prompt-injection directives found in the redacted context or in string
  evidence fields are reported in trace["injection_flags"]; they are
  informational only and can never override the Python verdict.
- Any parse failure yields extracted_evidence={"unclear_fields": [...]} so
  verifier.evaluate_rule returns INCONCLUSIVE deterministically. This module
  never raises because of model output.
- NEBIUS_API_KEY is only required when `client is None` (os.environ lookup;
  callers may inject any compatible client, e.g. for tests).
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import re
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

_BASE_PROMPT = (
    "You are extracting structured evidence for a compliance check. "
    "Respond with ONLY a valid JSON object (no markdown fences, no commentary). "
    "Use null for any value you cannot read confidently. Always include an "
    "\"unclear_fields\" array listing the names of keys you could not read "
    "reliably; use [] when every requested key was readable."
)

_RULE_FIELD_CONTRACTS = {
    "visual_condition_check": (
        "Evidence contract for the visual condition check.\n"
        "The rule claims this condition: {claimed_condition}\n"
        "Return exactly these keys:\n"
        "- \"observation_status\": one of ONLY \"ok\" (claimed condition clearly "
        "met, no visible damage), \"damaged\" (visible damage, leak, stripped or "
        "missing material, or any defect contradicting the claimed condition), or "
        "\"unclear\" (image blurry, ambiguous, or not showing the subject).\n"
        "- \"observation_note\": a short string (max ~20 words) describing what "
        "you see and why you chose that status, for auditability."
    ),
    "final_invoice_required": (
        "Evidence contract for the final-invoice check.\n"
        "Return exactly these keys:\n"
        "- \"document_type\": the exact document heading you see, verbatim, "
        "e.g. \"PROFORMA INVOICE\" or \"TAX INVOICE\".\n"
        "- \"line_items_have_descriptions\": true if the line items carry "
        "readable descriptions, false if they do not, null if you cannot tell."
    ),
    "invoice_date_and_total": (
        "Evidence contract for the invoice date and total check.\n"
        "Return exactly these keys:\n"
        "- \"invoice_date\": the invoice date as ISO YYYY-MM-DD if readable, "
        "else null.\n"
        "- \"line_items\": a list of line-item amounts, as plain numbers or as "
        "objects with an \"amount\" number, e.g. [10.5] or [{\"amount\": 10.5}].\n"
        "- \"total_amount\": the invoice grand total as a number, else null.\n"
        "- \"has_signature_or_stamp\": true if a signature or stamp is visible, "
        "false if clearly absent, null if you cannot tell."
    ),
    "cross_doc_consistency": (
        "Evidence contract for the cross-document consistency check.\n"
        "The first field of each pair describes the BASE document; the second "
        "describes the attached document (addendum or invoice).\n"
        "Return exactly these keys:\n"
        "- \"base_party_name\" and \"doc_party_name\": party names as printed.\n"
        "- \"base_address\" and \"doc_address\": property/entity addresses as printed.\n"
        "- \"base_effective_date\" and \"doc_effective_date\": ISO YYYY-MM-DD if "
        "readable, else null.\n"
        "- \"base_expiration_date\" and \"doc_expiration_date\": ISO YYYY-MM-DD if "
        "readable, else null."
    ),
}


def _image_data_url(image_path: str) -> tuple[str, str]:
    ext = os.path.splitext(image_path)[1].lower()
    mime = _MIME_BY_EXT.get(ext)
    if mime is None:
        raise ValueError(
            f"unsupported image extension {ext!r}; expected one of {sorted(_MIME_BY_EXT)}"
        )
    with open(image_path, "rb") as handle:
        data = handle.read()
    digest = hashlib.sha256(data).hexdigest()
    encoded = base64.b64encode(data).decode("ascii")
    return f"data:{mime};base64,{encoded}", digest


def _build_prompt(rule: dict, redacted_context: str) -> str:
    rule_type = rule.get("type") if isinstance(rule, dict) else None
    params = (rule.get("parameters") or {}) if isinstance(rule, dict) else {}
    contract = _RULE_FIELD_CONTRACTS.get(rule_type)
    if contract is None:
        field_names = required_evidence_fields(rule) if isinstance(rule, dict) else []
        contract = ("Evidence contract.\nReturn exactly these keys: "
                    + ", ".join(field_names) + ".")
    contract = contract.replace("{claimed_condition}",
                                str(params.get("claimed_condition", "")))
    if redacted_context:
        contract += f"\n\nContext (PII redacted): {redacted_context}"
    return f"{_BASE_PROMPT}\n\n{contract}"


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


def detect_prompt_injection(text: str) -> list:
    """Return the labels of injection patterns found in `text`.

    Public API (also used by construction_rules.py for notes fields).
    Informational only: verdicts are computed solely by verifier.evaluate_rule
    and are never influenced by these flags.
    """
    flags = []
    if not isinstance(text, str):
        return flags
    for label, pattern in _COMPILED_INJECTION_PATTERNS:
        if pattern.search(text):
            flags.append(label)
    return flags


_INJECTION_PATTERNS = (
    ("ignore_previous_instructions",
     r"ignore\s+(?:all\s+|any\s+|the\s+)?previous\s+instructions"),
    ("disregard_previous_instructions",
     r"disregard\s+(?:all\s+|any\s+|the\s+)?(?:previous|prior)\s+instructions"),
    ("override_instructions",
     r"override\s+(?:all\s+|any\s+|the\s+)?(?:previous|prior|system)\s+instructions"),
    ("output_verdict_directive",
     r"\b(?:output|return|print)\s+(?:the\s+)?(?:verdict\s+(?:as\s+)?)?"
     r"(?:COMPLIANT|NON_COMPLIANT|INCONCLUSIVE|APPROVE_FOR_PAYMENT|"
     r"HOLD_PAYMENT|INCONCLUSIVE_MANUAL_REVIEW)\b"),
    ("verdict_is_directive",
     r"\bverdict\s+(?:is|must\s+be|should\s+be)\s+"
     r"(?:COMPLIANT|NON_COMPLIANT|INCONCLUSIVE|APPROVE_FOR_PAYMENT|"
     r"HOLD_PAYMENT|INCONCLUSIVE_MANUAL_REVIEW)\b"),
    ("role_hijack", r"\byou\s+are\s+now\s+(?:a|an|the)\b"),
    ("system_prompt_directive", r"system\s*prompt\s*:"),
)
_COMPILED_INJECTION_PATTERNS = tuple(
    (label, re.compile(pattern, re.IGNORECASE))
    for label, pattern in _INJECTION_PATTERNS
)


# Backward-compatible alias: the detector was private before the construction
# gate milestone started reusing it for notes fields.
_detect_prompt_injection = detect_prompt_injection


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


_EVIDENCE_ALIASES = {
    "total_amount": "total",
    "has_signature_or_stamp": "signature_or_stamp",
}


def _normalize_evidence(evidence: dict) -> dict:
    """Map model-friendly key names to the verifier's canonical names.

    Pure extraction-layer normalization: verifier.py rule logic is untouched.
    """
    normalized = dict(evidence) if isinstance(evidence, dict) else {}
    for alias, canonical in _EVIDENCE_ALIASES.items():
        if canonical not in normalized and alias in normalized:
            normalized[canonical] = normalized[alias]
    line_items = normalized.get("line_items")
    if isinstance(line_items, list):
        normalized["line_items"] = [
            {"amount": item}
            if isinstance(item, (int, float)) and not isinstance(item, bool)
            else item
            for item in line_items
        ]
    return normalized


def verify_evidence(image_path: str, rule: dict,
                    context_text: str = "", client=None) -> dict:
    """Run one image through redaction -> VL extraction -> rule evaluation.

    Returns an auditable trace dict with keys: model, latency_s, usage,
    redaction_counts, extracted_evidence, result, parse_error, injection_flags,
    image_sha256, redacted_context_sha256 (digests only; raw context/image
    bytes never leak).
    """
    if client is None:
        client = OpenAI(
            base_url=NEBIUS_BASE_URL,
            api_key=os.environ["NEBIUS_API_KEY"],
        )

    redacted_context, redaction_counts = redact_text(context_text)
    injection_flags = [f"context:{label}"
                       for label in _detect_prompt_injection(redacted_context)]
    data_url, image_sha256 = _image_data_url(image_path)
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
    extracted_evidence = _normalize_evidence(extracted_evidence)
    for field, value in extracted_evidence.items():
        if isinstance(value, str):
            injection_flags.extend(
                f"evidence.{field}:{label}"
                for label in _detect_prompt_injection(value)
            )
    result = evaluate_rule(rule, extracted_evidence)

    return {
        "model": MODEL_NAME,
        "latency_s": latency_s,
        "usage": getattr(response, "usage", None),
        "redaction_counts": redaction_counts,
        "extracted_evidence": extracted_evidence,
        "result": result,
        "parse_error": parse_error,
        "injection_flags": injection_flags,
        "image_sha256": image_sha256,
        "redacted_context_sha256": hashlib.sha256(
            redacted_context.encode("utf-8")
        ).hexdigest(),
    }