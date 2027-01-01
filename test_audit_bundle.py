"""Unit tests for audit_bundle (Python built-in unittest only)."""

import hashlib
import json
import unittest

from audit_bundle import ENGINE_VERSION, build_audit_bundle, verify_audit_bundle
from verifier import evaluate_rule

RULE = {
    "type": "visual_condition_check",
    "parameters": {"claimed_condition": "watertight_ceiling", "as_is": False},
}

RAW_CONTEXT = ("Contact maria.silva@empresa.com.br or CPF 123.456.789-09 "
               "about the leak.")
IMAGE_SHA = hashlib.sha256(b"fake-image-bytes").hexdigest()


def _canonical(mapping):
    return json.dumps(mapping, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=True, default=str)


def _trace():
    return {
        "model": "nvidia/Nemotron-3.5-Super-VL",
        "latency_s": 1.23,
        "usage": None,
        "redaction_counts": {"email": 1, "phone": 0, "cpf": 1, "cnpj": 0, "ssn": 0},
        "extracted_evidence": {"observation_status": "damaged",
                               "observation_note": "active ceiling leak"},
        "result": evaluate_rule(RULE, {"observation_status": "damaged"}),
        "parse_error": None,
        "image_sha256": IMAGE_SHA,
        "redacted_context_sha256": hashlib.sha256(RAW_CONTEXT.encode("utf-8")).hexdigest(),
    }


class TestBuildAndVerify(unittest.TestCase):
    def setUp(self):
        self.trace = _trace()
        self.bundle = build_audit_bundle(self.trace, RULE,
                                         redacted_context=RAW_CONTEXT,
                                         image_sha256=IMAGE_SHA)

    def test_bundle_schema_and_version(self):
        self.assertEqual(self.bundle["engine_version"], ENGINE_VERSION)
        for key in ("timestamp_utc", "input_digests", "redaction_counts",
                    "extracted_evidence", "result", "model", "latency_s",
                    "parse_error", "bundle_sha256"):
            self.assertIn(key, self.bundle)
        self.assertEqual(self.bundle["input_digests"]["image_sha256"], IMAGE_SHA)
        self.assertEqual(
            self.bundle["input_digests"]["rule_sha256"],
            hashlib.sha256(_canonical(RULE).encode("utf-8")).hexdigest(),
        )

    def test_integrity_ok_and_replay_match(self):
        report = verify_audit_bundle(self.bundle, RULE)
        self.assertTrue(report["integrity_ok"])
        self.assertTrue(report["replay_match"])
        self.assertEqual(report["expected_verdict"], "NON_COMPLIANT")
        self.assertEqual(report["replayed_verdict"], "NON_COMPLIANT")
        self.assertEqual(report["errors"], [])

    def test_integrity_only_when_rule_omitted(self):
        report = verify_audit_bundle(self.bundle)
        self.assertTrue(report["integrity_ok"])
        self.assertIsNone(report["replay_match"])
        self.assertIsNone(report["replayed_verdict"])
        self.assertEqual(report["expected_verdict"], "NON_COMPLIANT")

    def test_tampered_evidence_fails_integrity(self):
        tampered = dict(self.bundle)
        tampered["extracted_evidence"] = dict(self.bundle["extracted_evidence"])
        tampered["extracted_evidence"]["observation_status"] = "ok"
        report = verify_audit_bundle(tampered, RULE)
        self.assertFalse(report["integrity_ok"])
        self.assertFalse(report["replay_match"])
        self.assertTrue(report["errors"])

    def test_tampered_verdict_fails_integrity(self):
        tampered = dict(self.bundle)
        tampered["result"] = dict(self.bundle["result"])
        tampered["result"]["verdict"] = "COMPLIANT"
        report = verify_audit_bundle(tampered, RULE)
        self.assertFalse(report["integrity_ok"])
        self.assertFalse(report["replay_match"])
        self.assertEqual(report["expected_verdict"], "COMPLIANT")
        self.assertEqual(report["replayed_verdict"], "NON_COMPLIANT")

    def test_added_field_breaks_integrity(self):
        tampered = dict(self.bundle)
        tampered["attacker_note"] = "extra"
        report = verify_audit_bundle(tampered, RULE)
        self.assertFalse(report["integrity_ok"])

    def test_missing_field_is_reported(self):
        broken = dict(self.bundle)
        del broken["model"]
        report = verify_audit_bundle(broken, RULE)
        self.assertFalse(report["integrity_ok"])
        self.assertIn("missing field: model", report["errors"])

    def test_bundle_json_serializable(self):
        text = json.dumps(self.bundle, sort_keys=True)
        self.assertIn(ENGINE_VERSION, text)
        self.assertIsInstance(json.loads(text), dict)

    def test_raw_pii_never_appears_in_bundle(self):
        text = json.dumps(self.bundle, sort_keys=True, ensure_ascii=True)
        self.assertNotIn("maria.silva@empresa.com.br", text)
        self.assertNotIn("123.456.789-09", text)
        self.assertNotIn(RAW_CONTEXT, text)
        self.assertEqual(
            self.bundle["input_digests"]["redacted_context_sha256"],
            hashlib.sha256(RAW_CONTEXT.encode("utf-8")).hexdigest(),
        )

    def test_image_sha256_fallback_to_trace(self):
        bundle = build_audit_bundle(self.trace, RULE, redacted_context="")
        self.assertEqual(bundle["input_digests"]["image_sha256"], IMAGE_SHA)
        self.assertEqual(
            bundle["input_digests"]["redacted_context_sha256"],
            hashlib.sha256(RAW_CONTEXT.encode("utf-8")).hexdigest(),
        )

    def test_non_dict_bundle_is_rejected(self):
        report = verify_audit_bundle("not-a-bundle", RULE)
        self.assertFalse(report["integrity_ok"])
        self.assertIsNone(report["replay_match"])
        self.assertEqual(report["errors"], ["bundle must be a dict"])

    def test_non_dict_trace_is_rejected(self):
        with self.assertRaises(TypeError):
            build_audit_bundle(None, RULE)  # type: ignore[arg-type]

    def test_injection_flags_preserved_in_bundle(self):
        trace = _trace()
        trace["injection_flags"] = ["context:ignore_previous_instructions"]
        bundle = build_audit_bundle(trace, RULE,
                                    redacted_context="Lease requires watertight premises.",
                                    image_sha256=IMAGE_SHA)
        self.assertEqual(bundle["injection_flags"],
                         ["context:ignore_previous_instructions"])
        report = verify_audit_bundle(bundle, RULE)
        self.assertTrue(report["integrity_ok"])
        self.assertTrue(report["replay_match"])
        text = json.dumps(bundle, sort_keys=True, ensure_ascii=True)
        self.assertIn("context:ignore_previous_instructions", text)

    def test_fixed_timestamp_is_deterministic(self):
        trace = _trace()
        first = build_audit_bundle(trace, RULE, redacted_context="Lease text.",
                                   image_sha256=IMAGE_SHA,
                                   timestamp_utc="2027-01-02T00:00:00+00:00")
        second = build_audit_bundle(trace, RULE, redacted_context="Lease text.",
                                    image_sha256=IMAGE_SHA,
                                    timestamp_utc="2027-01-02T00:00:00+00:00")
        self.assertEqual(first["bundle_sha256"], second["bundle_sha256"])
        self.assertEqual(json.dumps(first, sort_keys=True),
                         json.dumps(second, sort_keys=True))


if __name__ == "__main__":
    unittest.main()