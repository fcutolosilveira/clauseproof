"""Offline-verifiable audit bundles for ClauseProof (stdlib only).

`build_audit_bundle` packs one pipeline run into a canonical JSON bundle whose
integrity can be verified offline with `verify_audit_bundle`:

- Integrity: `bundle_sha256` is the SHA-256 of the canonical (sorted-keys,
  compact separators, ensure_ascii) JSON of every bundle field EXCEPT
  `bundle_sha256` itself. Any later tampering with evidence, verdicts, digests,
  or any added field breaks it.
- Deterministic replay: `verify_audit_bundle(bundle, rule)` re-runs
  `verifier.evaluate_rule(rule, bundle["extracted_evidence"])` and compares the
  replayed verdict with the stored one; with `rule` omitted it verifies
  integrity only. The rule dict itself is not stored in the bundle (only its
  `rule_sha256` digest), so callers must keep the rule they evaluated.

Privacy: the bundle NEVER contains raw context text (redacted or not) or image
bytes - only SHA-256 digests. `build_audit_bundle` whitelists exactly the
fields listed below (plus optional `injection_flags` when present in the
trace) and ignores any other keys, so raw text cannot leak even if a future
trace carries it.
"""

from __future__ import annotations

import datetime
import hashlib
import json

import verifier

ENGINE_VERSION = "0.1.0"

_BUNDLE_FIELDS = (
    "engine_version",
    "timestamp_utc",
    "input_digests",
    "redaction_counts",
    "extracted_evidence",
    "result",
    "model",
    "latency_s",
    "parse_error",
)


def _canonical_json(payload) -> str:
    return json.dumps(payload, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=True, default=str)


def _sha256_hex_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _sha256_hex_mapping(mapping) -> str:
    return hashlib.sha256(_canonical_json(mapping).encode("utf-8")).hexdigest()


def build_audit_bundle(trace: dict, rule: dict,
                       redacted_context: str = "", image_sha256: str = "",
                       timestamp_utc: str | None = None) -> dict:
    """Build a canonical, JSON-serializable, offline-verifiable audit bundle.

    Only whitelisted trace fields are copied; raw context text is never stored
    (only its SHA-256 digest). `image_sha256` falls back to
    `trace["image_sha256"]`, and the context digest falls back to
    `trace["redacted_context_sha256"]`, when the caller omits them.
    `timestamp_utc` overrides the automatic UTC timestamp so reproducible
    (byte-stable) sample bundles can be generated for offline demos.
    """
    if not isinstance(trace, dict):
        raise TypeError(f"trace must be a dict, got {type(trace).__name__}")
    if not isinstance(rule, dict):
        raise TypeError(f"rule must be a dict, got {type(rule).__name__}")

    context_sha = (_sha256_hex_text(redacted_context) if redacted_context
                   else trace.get("redacted_context_sha256", ""))
    image_sha = image_sha256 or trace.get("image_sha256", "")

    bundle = {
        "engine_version": ENGINE_VERSION,
        "timestamp_utc": timestamp_utc or datetime.datetime.now(
            datetime.timezone.utc).isoformat(),
        "input_digests": {
            "redacted_context_sha256": context_sha,
            "image_sha256": image_sha,
            "rule_sha256": _sha256_hex_mapping(rule),
        },
        "redaction_counts": trace.get("redaction_counts", {}),
        "extracted_evidence": trace.get("extracted_evidence", {}),
        "result": trace.get("result", {}),
        "model": trace.get("model", ""),
        "latency_s": trace.get("latency_s", 0.0),
        "parse_error": trace.get("parse_error"),
    }
    if "injection_flags" in trace:
        bundle["injection_flags"] = trace["injection_flags"]
    bundle["bundle_sha256"] = _sha256_hex_mapping(bundle)
    return bundle


def verify_audit_bundle(bundle: dict, rule: dict | None = None) -> dict:
    """Verify bundle integrity offline and optionally replay the rule verdict.

    Returns {"integrity_ok", "replay_match", "expected_verdict",
    "replayed_verdict", "errors"}. `replay_match` is None when `rule` is
    omitted (integrity-only mode). Replay still runs even when integrity
    failed, so auditors can see both facts.
    """
    errors: list[str] = []
    if not isinstance(bundle, dict):
        return {
            "integrity_ok": False,
            "replay_match": None,
            "expected_verdict": "",
            "replayed_verdict": None,
            "errors": ["bundle must be a dict"],
        }

    for field in _BUNDLE_FIELDS:
        if field not in bundle:
            errors.append(f"missing field: {field}")

    payload = {key: value for key, value in bundle.items()
               if key != "bundle_sha256"}
    expected_sha = _sha256_hex_mapping(payload)
    stored_sha = bundle.get("bundle_sha256", "")
    integrity_ok = expected_sha == stored_sha
    if not integrity_ok:
        errors.append(
            f"bundle_sha256 mismatch: stored {stored_sha!r} "
            f"!= recomputed {expected_sha!r}"
        )

    stored_result = bundle.get("result")
    expected_verdict = (stored_result.get("verdict", "")
                        if isinstance(stored_result, dict) else "")

    replay_match = None
    replayed_verdict = None
    if rule is not None:
        replayed = verifier.evaluate_rule(rule,
                                          bundle.get("extracted_evidence", {}))
        replayed_verdict = replayed["verdict"]
        replay_match = replayed_verdict == expected_verdict
        if not replay_match:
            errors.append(
                f"replay mismatch: replayed {replayed_verdict!r} "
                f"!= stored {expected_verdict!r}"
            )

    return {
        "integrity_ok": integrity_ok,
        "replay_match": replay_match,
        "expected_verdict": expected_verdict,
        "replayed_verdict": replayed_verdict,
        "errors": errors,
    }