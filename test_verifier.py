"""Unit tests for verifier.evaluate_rule (Python built-in unittest only)."""

import unittest

from verifier import MANIFEST_CASE_TO_RULE_TYPE, evaluate_rule


def make_rule(rule_type, params=None, required=None):
    rule = {"type": rule_type}
    if params is not None:
        rule["parameters"] = params
    if required is not None:
        rule["required_evidence_fields"] = required
    return rule


class TestInvoiceDateAndTotal(unittest.TestCase):
    def setUp(self):
        self.rule = make_rule(
            "invoice_date_and_total",
            params={
                "window_start": "2024-01-01",
                "window_end": "2024-12-31",
                "total_tolerance": 0.01,
                "require_signature_or_stamp": True,
            },
            required=["invoice_date", "total", "line_items", "signature_or_stamp"],
        )

    def _evidence(self, **overrides):
        evidence = {
            "invoice_date": "2024-06-15",
            "total": 100.0,
            "line_items": [{"description": "svc", "amount": 40.0},
                           {"description": "parts", "amount": 60.0}],
            "signature_or_stamp": True,
        }
        evidence.update(overrides)
        return evidence

    def test_compliant_path(self):
        result = evaluate_rule(self.rule, self._evidence())
        self.assertEqual(result["verdict"], "COMPLIANT")
        self.assertIn("DATE_WITHIN_WINDOW", result["reason_codes"])
        self.assertIn("LINE_ITEMS_MATCH_TOTAL", result["reason_codes"])
        self.assertEqual([c["status"] for c in result["checks"]], ["PASS"] * 3)

    def test_date_outside_window_is_non_compliant(self):
        result = evaluate_rule(self.rule, self._evidence(invoice_date="2025-02-01"))
        self.assertEqual(result["verdict"], "NON_COMPLIANT")
        self.assertIn("DATE_OUTSIDE_WINDOW", result["reason_codes"])

    def test_total_mismatch_is_non_compliant(self):
        result = evaluate_rule(
            self.rule,
            self._evidence(line_items=[{"amount": 40.0}, {"amount": 61.0}]),
        )
        self.assertEqual(result["verdict"], "NON_COMPLIANT")
        self.assertIn("TOTAL_MISMATCH", result["reason_codes"])

    def test_signature_missing_is_inconclusive(self):
        result = evaluate_rule(self.rule, self._evidence(signature_or_stamp=None))
        self.assertEqual(result["verdict"], "INCONCLUSIVE")
        self.assertIn("MISSING_REQUIRED_EVIDENCE", result["reason_codes"])
        self.assertEqual(result["checks"][0]["name"], "required_evidence")

    def test_signature_false_is_non_compliant(self):
        result = evaluate_rule(self.rule, self._evidence(signature_or_stamp=False))
        self.assertEqual(result["verdict"], "NON_COMPLIANT")
        self.assertIn("SIGNATURE_OR_STAMP_MISSING", result["reason_codes"])

    def test_tolerance_boundary_is_inclusive(self):
        result = evaluate_rule(
            self.rule,
            self._evidence(line_items=[{"amount": 40.0}, {"amount": 60.01}]),
        )
        self.assertEqual(result["verdict"], "COMPLIANT")

    def test_tolerance_boundary_exceeded_fails(self):
        result = evaluate_rule(
            self.rule,
            self._evidence(line_items=[{"amount": 40.0}, {"amount": 60.02}]),
        )
        self.assertEqual(result["verdict"], "NON_COMPLIANT")

    def test_missing_date_is_inconclusive(self):
        result = evaluate_rule(self.rule, self._evidence(invoice_date=None))
        self.assertEqual(result["verdict"], "INCONCLUSIVE")
        self.assertIn("MISSING_REQUIRED_EVIDENCE", result["reason_codes"])

    def test_unclear_field_is_inconclusive(self):
        result = evaluate_rule(self.rule, self._evidence(unclear_fields=["total"]))
        self.assertEqual(result["verdict"], "INCONCLUSIVE")
        self.assertIn("MISSING_REQUIRED_EVIDENCE", result["reason_codes"])

    def test_fail_beats_inconclusive_in_aggregation(self):
        rule = make_rule(
            "invoice_date_and_total",
            params={"window_start": "2024-01-01", "window_end": "2024-12-31"},
        )
        evidence = {
            "invoice_date": "2025-02-01",
            "total": 100.0,
            "line_items": [{"amount": "N/A"}],
        }
        result = evaluate_rule(rule, evidence)
        self.assertEqual(result["verdict"], "NON_COMPLIANT")
        self.assertIn("DATE_OUTSIDE_WINDOW", result["reason_codes"])
        self.assertIn("UNREADABLE_LINE_ITEM_AMOUNT", result["reason_codes"])

    def test_unparseable_date_is_inconclusive(self):
        result = evaluate_rule(self.rule, self._evidence(invoice_date="June 15"))
        self.assertEqual(result["verdict"], "INCONCLUSIVE")
        self.assertIn("UNPARSEABLE_DATE", result["reason_codes"])

    def test_missing_rule_parameter_is_inconclusive(self):
        rule = make_rule("invoice_date_and_total", params={"window_end": "2024-12-31"})
        result = evaluate_rule(rule, self._evidence())
        self.assertEqual(result["verdict"], "INCONCLUSIVE")
        self.assertIn("MISSING_RULE_PARAMETER:window_start", result["reason_codes"])

    def test_string_amounts_are_parsed(self):
        result = evaluate_rule(
            self.rule,
            self._evidence(total="100.00",
                           line_items=[{"amount": "40.00"}, {"amount": "60.00"}]),
        )
        self.assertEqual(result["verdict"], "COMPLIANT")


class TestFinalInvoiceRequired(unittest.TestCase):
    def setUp(self):
        self.rule = make_rule(
            "final_invoice_required",
            params={"require_final_invoice": True, "require_line_item_description": True},
        )

    def test_compliant_final_invoice(self):
        evidence = {"document_type": "Final Tax Invoice",
                    "line_items_have_descriptions": True}
        result = evaluate_rule(self.rule, evidence)
        self.assertEqual(result["verdict"], "COMPLIANT")
        self.assertIn("FINAL_INVOICE_PRESENT", result["reason_codes"])
        self.assertIn("LINE_ITEM_DESCRIPTIONS_PRESENT", result["reason_codes"])

    def test_proforma_rejected_when_final_required(self):
        evidence = {"document_type": "PROFORMA", "line_items_have_descriptions": True}
        result = evaluate_rule(self.rule, evidence)
        self.assertEqual(result["verdict"], "NON_COMPLIANT")
        self.assertIn("PROFORMA_INVOICE_NOT_FINAL", result["reason_codes"])

    def test_performa_spelling_rejected(self):
        evidence = {"document_type": "performa invoice",
                    "line_items_have_descriptions": True}
        result = evaluate_rule(self.rule, evidence)
        self.assertEqual(result["verdict"], "NON_COMPLIANT")
        self.assertIn("PROFORMA_INVOICE_NOT_FINAL", result["reason_codes"])

    def test_proforma_allowed_when_final_not_required(self):
        rule = make_rule("final_invoice_required", params={"require_final_invoice": False})
        evidence = {"document_type": "proforma", "line_items_have_descriptions": True}
        result = evaluate_rule(rule, evidence)
        self.assertEqual(result["verdict"], "COMPLIANT")
        self.assertIn("FINAL_INVOICE_NOT_REQUIRED", result["reason_codes"])

    def test_missing_descriptions_flag_is_inconclusive(self):
        evidence = {"document_type": "final tax invoice",
                    "line_items_have_descriptions": None}
        result = evaluate_rule(self.rule, evidence)
        self.assertEqual(result["verdict"], "INCONCLUSIVE")
        self.assertIn("LINE_ITEM_DESCRIPTION_UNREADABLE", result["reason_codes"])

    def test_descriptions_false_is_non_compliant(self):
        evidence = {"document_type": "final tax invoice",
                    "line_items_have_descriptions": False}
        result = evaluate_rule(self.rule, evidence)
        self.assertEqual(result["verdict"], "NON_COMPLIANT")
        self.assertIn("LINE_ITEM_DESCRIPTION_MISSING", result["reason_codes"])

    def test_missing_document_type_is_inconclusive(self):
        result = evaluate_rule(self.rule, {"line_items_have_descriptions": True})
        self.assertEqual(result["verdict"], "INCONCLUSIVE")
        self.assertIn("MISSING_REQUIRED_EVIDENCE", result["reason_codes"])


class TestVisualConditionCheck(unittest.TestCase):
    def setUp(self):
        self.rule = make_rule(
            "visual_condition_check",
            params={"claimed_condition": "watertight_ceiling"},
        )

    def test_condition_ok_is_compliant(self):
        result = evaluate_rule(self.rule, {"observation_status": "ok"})
        self.assertEqual(result["verdict"], "COMPLIANT")
        self.assertIn("CONDITION_OK", result["reason_codes"])

    def test_damage_is_non_compliant(self):
        result = evaluate_rule(self.rule, {"observation_status": "damaged"})
        self.assertEqual(result["verdict"], "NON_COMPLIANT")
        self.assertIn("CONDITION_DAMAGED", result["reason_codes"])

    def test_damage_is_case_insensitive(self):
        result = evaluate_rule(self.rule, {"observation_status": "DAMAGED"})
        self.assertEqual(result["verdict"], "NON_COMPLIANT")

    def test_as_is_waiver_yields_compliant(self):
        rule = make_rule("visual_condition_check",
                         params={"claimed_condition": "intact_roof", "as_is": True})
        result = evaluate_rule(rule, {"observation_status": "damaged"})
        self.assertEqual(result["verdict"], "COMPLIANT")
        self.assertIn("AS_IS_WAIVER_APPLIED", result["reason_codes"])

    def test_unclear_is_inconclusive(self):
        result = evaluate_rule(self.rule, {"observation_status": "unclear"})
        self.assertEqual(result["verdict"], "INCONCLUSIVE")
        self.assertIn("OBSERVATION_UNCLEAR", result["reason_codes"])

    def test_missing_observation_is_inconclusive(self):
        result = evaluate_rule(self.rule, {})
        self.assertEqual(result["verdict"], "INCONCLUSIVE")
        self.assertIn("MISSING_REQUIRED_EVIDENCE", result["reason_codes"])

    def test_unknown_status_is_inconclusive(self):
        result = evaluate_rule(self.rule, {"observation_status": "partly_broken"})
        self.assertEqual(result["verdict"], "INCONCLUSIVE")
        self.assertIn("UNKNOWN_OBSERVATION_STATUS", result["reason_codes"])

    def test_missing_claimed_condition_is_inconclusive(self):
        rule = make_rule("visual_condition_check", params={})
        result = evaluate_rule(rule, {"observation_status": "ok"})
        self.assertEqual(result["verdict"], "INCONCLUSIVE")
        self.assertIn("MISSING_RULE_PARAMETER:claimed_condition", result["reason_codes"])


class TestDispatchAndSchema(unittest.TestCase):
    def test_unknown_rule_type_is_inconclusive(self):
        result = evaluate_rule({"type": "not_a_rule"}, {})
        self.assertEqual(result["verdict"], "INCONCLUSIVE")
        self.assertIn("UNKNOWN_RULE_TYPE", result["reason_codes"])

    def test_non_dict_inputs_are_inconclusive(self):
        result = evaluate_rule(None, {})
        self.assertEqual(result["verdict"], "INCONCLUSIVE")
        self.assertIn("INVALID_INPUT", result["reason_codes"])

    def test_result_schema_is_stable(self):
        result = evaluate_rule(
            make_rule("visual_condition_check",
                      params={"claimed_condition": "watertight_ceiling"}),
            {"observation_status": "ok"},
        )
        self.assertEqual(set(result.keys()), {"verdict", "reason_codes", "checks"})
        self.assertEqual(set(result["checks"][0].keys()),
                         {"name", "status", "detail", "reason_codes"})
        self.assertEqual(result["verdict"], "COMPLIANT")
        self.assertEqual(result["reason_codes"], ["CONDITION_OK"])

    def test_manifest_mapping_covers_dataset_cases(self):
        self.assertEqual(MANIFEST_CASE_TO_RULE_TYPE["inv_01"], "invoice_date_and_total")
        self.assertEqual(MANIFEST_CASE_TO_RULE_TYPE["inv_02"], "final_invoice_required")
        self.assertEqual(MANIFEST_CASE_TO_RULE_TYPE["dmg_01"], "visual_condition_check")
        self.assertEqual(MANIFEST_CASE_TO_RULE_TYPE["dmg_02"], "visual_condition_check")
        self.assertEqual(MANIFEST_CASE_TO_RULE_TYPE["hud_52641a"], "cross_doc_consistency")


if __name__ == "__main__":
    unittest.main()