"""Unit tests for pipeline.verify_evidence (unittest.mock only, zero real API calls)."""

import os
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock

from pipeline import MODEL_NAME, verify_evidence


def _fake_client(content):
    response = SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content=content))],
        usage=SimpleNamespace(prompt_tokens=10, completion_tokens=20,
                              total_tokens=30),
    )
    client = MagicMock()
    client.chat.completions.create.return_value = response
    return client


class PipelineTestCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.image_path = os.path.join(tmp.name, "scan.png")
        with open(self.image_path, "wb") as handle:
            handle.write(b"\x89PNG\r\n\x1a\nminimal")

    def _visual_rule(self, **params):
        rule = {"type": "visual_condition_check",
                "parameters": {"claimed_condition": "watertight_ceiling"}}
        rule["parameters"].update(params)
        return rule


class TestEndToEnd(PipelineTestCase):
    def test_end_to_end_compliant(self):
        client = _fake_client('{"observation_status": "ok"}')
        trace = verify_evidence(self.image_path, self._visual_rule(),
                                "Clause text", client=client)
        self.assertEqual(trace["result"]["verdict"], "COMPLIANT")
        self.assertEqual(trace["extracted_evidence"], {"observation_status": "ok"})
        self.assertIsNone(trace["parse_error"])
        self.assertEqual(trace["model"], MODEL_NAME)
        self.assertIsInstance(trace["latency_s"], float)
        self.assertEqual(trace["redaction_counts"]["email"], 0)
        self.assertEqual(trace["usage"].total_tokens, 30)

    def test_end_to_end_non_compliant(self):
        rule = {
            "type": "invoice_date_and_total",
            "parameters": {"window_start": "2024-01-01", "window_end": "2024-12-31"},
        }
        content = ('{"invoice_date": "2025-02-01", "total": 100.0, '
                   '"line_items": [{"amount": 40.0}, {"amount": 60.0}]}')
        client = _fake_client(content)
        trace = verify_evidence(self.image_path, rule, "", client=client)
        self.assertEqual(trace["result"]["verdict"], "NON_COMPLIANT")
        self.assertIn("DATE_OUTSIDE_WINDOW", trace["result"]["reason_codes"])
        self.assertIsNone(trace["parse_error"])


class TestRedactionBeforeCall(PipelineTestCase):
    def test_context_pii_is_redacted_before_client_call(self):
        client = _fake_client('{"observation_status": "ok"}')
        context = "Contact: maria.silva@empresa.com.br, CPF 123.456.789-09."
        trace = verify_evidence(self.image_path, self._visual_rule(),
                                context, client=client)
        kwargs = client.chat.completions.create.call_args.kwargs
        prompt_text = kwargs["messages"][0]["content"][0]["text"]
        self.assertNotIn("maria.silva@empresa.com.br", prompt_text)
        self.assertIn("[EMAIL_REDACTED]", prompt_text)
        self.assertNotIn("123.456.789-09", prompt_text)
        self.assertIn("[ID_REDACTED]", prompt_text)
        self.assertEqual(trace["redaction_counts"]["email"], 1)
        self.assertEqual(trace["redaction_counts"]["cpf"], 1)


class TestDefensiveExtraction(PipelineTestCase):
    def test_content_list_of_parts_is_joined(self):
        client = _fake_client([
            {"type": "text", "text": '{"observation_status":'},
            {"type": "text", "text": ' "ok"}'},
            {"type": "other"},
        ])
        trace = verify_evidence(self.image_path, self._visual_rule(),
                                "", client=client)
        self.assertEqual(trace["extracted_evidence"], {"observation_status": "ok"})
        self.assertEqual(trace["result"]["verdict"], "COMPLIANT")
        self.assertIsNone(trace["parse_error"])

    def test_markdown_fenced_json_is_parsed(self):
        client = _fake_client('```json\n{"observation_status": "ok"}\n```')
        trace = verify_evidence(self.image_path, self._visual_rule(),
                                "", client=client)
        self.assertIsNone(trace["parse_error"])
        self.assertEqual(trace["result"]["verdict"], "COMPLIANT")

    def test_malformed_output_is_inconclusive_with_parse_error(self):
        client = _fake_client("I cannot read this document clearly.")
        trace = verify_evidence(self.image_path, self._visual_rule(),
                                "", client=client)
        self.assertIsNotNone(trace["parse_error"])
        self.assertIn("unclear_fields", trace["extracted_evidence"])
        self.assertEqual(trace["result"]["verdict"], "INCONCLUSIVE")
        self.assertIn("MISSING_REQUIRED_EVIDENCE",
                      trace["result"]["reason_codes"])


class TestPromptContracts(PipelineTestCase):
    def test_visual_prompt_contains_claimed_condition_and_enum(self):
        client = _fake_client('{"observation_status": "ok"}')
        verify_evidence(self.image_path, self._visual_rule(), "", client=client)
        prompt = (client.chat.completions.create.call_args.kwargs
                  ["messages"][0]["content"][0]["text"])
        self.assertIn("watertight_ceiling", prompt)
        for token in ('"ok"', '"damaged"', '"unclear"'):
            self.assertIn(token, prompt)

    def test_final_invoice_prompt_requests_description_flag(self):
        rule = {"type": "final_invoice_required",
                "parameters": {"require_final_invoice": True}}
        client = _fake_client('{"document_type": "PROFORMA INVOICE", '
                              '"line_items_have_descriptions": true}')
        trace = verify_evidence(self.image_path, rule, "", client=client)
        prompt = (client.chat.completions.create.call_args.kwargs
                  ["messages"][0]["content"][0]["text"])
        self.assertIn("document_type", prompt)
        self.assertIn("line_items_have_descriptions", prompt)
        self.assertEqual(trace["result"]["verdict"], "NON_COMPLIANT")
        self.assertIn("PROFORMA_INVOICE_NOT_FINAL", trace["result"]["reason_codes"])

    def test_total_amount_alias_is_normalized_for_verifier(self):
        rule = {
            "type": "invoice_date_and_total",
            "parameters": {"window_start": "2024-01-01", "window_end": "2024-12-31"},
        }
        content = ('{"invoice_date": "2024-06-15", "total_amount": 100.0, '
                   '"line_items": [40.0, 60.0], "has_signature_or_stamp": true}')
        client = _fake_client(content)
        trace = verify_evidence(self.image_path, rule, "", client=client)
        self.assertEqual(trace["extracted_evidence"]["total"], 100.0)
        self.assertEqual(trace["extracted_evidence"]["signature_or_stamp"], True)
        self.assertEqual(trace["result"]["verdict"], "COMPLIANT")


class TestCallContract(PipelineTestCase):
    def test_call_parameters_and_model_name(self):
        client = _fake_client('{"observation_status": "ok"}')
        verify_evidence(self.image_path, self._visual_rule(), "", client=client)
        kwargs = client.chat.completions.create.call_args.kwargs
        self.assertEqual(kwargs["model"], MODEL_NAME)
        self.assertEqual(kwargs["max_tokens"], 1500)
        self.assertEqual(kwargs["temperature"], 0.0)
        self.assertEqual(kwargs["extra_body"],
                         {"chat_template_kwargs": {"enable_thinking": False}})
        image_part = kwargs["messages"][0]["content"][1]
        self.assertEqual(image_part["type"], "image_url")
        self.assertTrue(image_part["image_url"]["url"].startswith("data:image/png;base64,"))

    def test_unsupported_image_extension_raises(self):
        client = _fake_client('{"observation_status": "ok"}')
        bad_path = self.image_path.replace(".png", ".bmp")
        with open(self.image_path, "rb") as src, open(bad_path, "wb") as dst:
            dst.write(src.read())
        with self.assertRaises(ValueError):
            verify_evidence(bad_path, self._visual_rule(), "", client=client)


if __name__ == "__main__":
    unittest.main()