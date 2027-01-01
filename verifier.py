"""Deterministic verification engine for ClauseProof (stdlib only).

Separates VL evidence extraction (performed later by the vision model) from
Python rule evaluation: `evaluate_rule(rule, evidence)` computes verdicts by
CODE, never by free-form LLM opinion.

Rule schema:
    rule = {
        "type": "invoice_date_and_total" | "final_invoice_required"
              | "visual_condition_check" | "cross_doc_consistency",
        "parameters": {...},                 # rule-specific knobs
        "required_evidence_fields": [...],   # optional; evaluator has defaults
    }
Evidence schema (produced later by the VL step):
    evidence = {
        "<field>": value,        # absent or None means missing
        "unclear_fields": [...], # fields the VL could not read reliably
    }

Result schema:
    {
        "verdict": "COMPLIANT" | "NON_COMPLIANT" | "INCONCLUSIVE",
        "reason_codes": [...],   # sorted, unique
        "checks": [{"name", "status": PASS|FAIL|INCONCLUSIVE,
                    "detail", "reason_codes"}],
    }

Semantics:
- Any check FAIL -> verdict NON_COMPLIANT (a definite failure beats
  uncertainty: proven breaches are never downgraded by unreadable fields).
- Else any check INCONCLUSIVE -> verdict INCONCLUSIVE (missing/unreadable
  evidence; the engine never guesses).
- Otherwise -> COMPLIANT.
- Unknown rule types and non-dict inputs return INCONCLUSIVE (never raise), so
  evaluation runs stay deterministic and auditable.

Accepted date formats, in order: ISO YYYY-MM-DD, DD/MM/YYYY, DD.MM.YYYY,
YYYY/MM/DD (DD/MM preferred for Brazilian contracts). Numbers: int/float, or
strings with optional currency symbols; when both '.' and ',' appear, '.' is
a thousands separator and ',' the decimal separator (BR style); a lone ','
is treated as decimal separator.
"""

from __future__ import annotations

import datetime
import re

VERDICT_COMPLIANT = "COMPLIANT"
VERDICT_NON_COMPLIANT = "NON_COMPLIANT"
VERDICT_INCONCLUSIVE = "INCONCLUSIVE"

VALID_OBSERVATION_STATUSES = ("ok", "damaged", "unclear")
DEFAULT_PROFORMA_MARKERS = ("proforma", "pro-forma", "pro forma", "performa")
DEFAULT_TOTAL_TOLERANCE = 0.01

DATE_FORMATS = ("%Y-%m-%d", "%d/%m/%Y", "%d.%m.%Y", "%Y/%m/%d")

MANIFEST_CASE_TO_RULE_TYPE = {
    "inv_01": "invoice_date_and_total",
    "inv_02": "final_invoice_required",
    "dmg_01": "visual_condition_check",
    "dmg_02": "visual_condition_check",
    "hud_52641a": "cross_doc_consistency",
}

_DEFAULT_REQUIRED_EVIDENCE = {
    "invoice_date_and_total": ["invoice_date", "total", "line_items"],
    "final_invoice_required": ["document_type"],
    "visual_condition_check": ["observation_status"],
    "cross_doc_consistency": [
        "base_party_name", "base_address",
        "base_effective_date", "base_expiration_date",
        "doc_party_name", "doc_address",
        "doc_effective_date", "doc_expiration_date",
    ],
}


def _check(name: str, status: str, detail: str, reason_codes) -> dict:
    return {"name": name, "status": status, "detail": detail,
            "reason_codes": list(reason_codes)}


def _missing_required(rule: dict, evidence: dict) -> list:
    unclear_raw = evidence.get("unclear_fields")
    unclear = unclear_raw if isinstance(unclear_raw, list) else []
    return [field for field in required_evidence_fields(rule)
            if evidence.get(field) is None or field in unclear]


def _to_number(value):
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        text = (value.strip().replace("R$", "").replace("US$", "")
                .replace("$", "").replace(" ", ""))
        if not text:
            return None
        if "," in text:
            text = text.replace(".", "").replace(",", ".")
        try:
            return float(text)
        except ValueError:
            return None
    return None


def _parse_date(value):
    if isinstance(value, datetime.datetime):
        return value.date()
    if isinstance(value, datetime.date):
        return value
    if not isinstance(value, str):
        return None
    text = value.strip()
    for fmt in DATE_FORMATS:
        try:
            return datetime.datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    return None


def _normalize_text(value) -> str:
    """Normalize free text for deterministic comparison: lowercase, punctuation
    stripped to spaces, whitespace collapsed."""
    if not isinstance(value, str):
        return ""
    text = re.sub(r"[^\w\s]", " ", value.casefold())
    return " ".join(text.split())


def _aggregate(checks: list) -> str:
    """FAIL beats INCONCLUSIVE: proven breaches are never downgraded."""
    statuses = [check["status"] for check in checks]
    if any(status == "FAIL" for status in statuses):
        return VERDICT_NON_COMPLIANT
    if any(status == "INCONCLUSIVE" for status in statuses):
        return VERDICT_INCONCLUSIVE
    return VERDICT_COMPLIANT


def required_evidence_fields(rule: dict) -> list:
    """Public view of the evidence fields a rule needs (defaults applied)."""
    required = rule.get("required_evidence_fields")
    if not isinstance(required, list) or not required:
        return list(_DEFAULT_REQUIRED_EVIDENCE.get(rule.get("type"), []))
    return list(required)


def _eval_invoice_date_and_total(rule: dict, evidence: dict) -> list:
    params = rule.get("parameters") or {}
    checks = []

    missing = _missing_required(rule, evidence)
    if missing:
        checks.append(_check(
            "required_evidence", "INCONCLUSIVE",
            "missing/unreadable: " + ", ".join(missing),
            ["MISSING_REQUIRED_EVIDENCE"],
        ))
        return checks

    window_start = _parse_date(params.get("window_start"))
    window_end = _parse_date(params.get("window_end"))
    bad_params = [name for name, value in
                  (("window_start", window_start), ("window_end", window_end))
                  if value is None]
    if bad_params:
        checks.append(_check(
            "rule_parameters", "INCONCLUSIVE",
            "missing/unparseable rule parameter(s): " + ", ".join(bad_params),
            ["MISSING_RULE_PARAMETER:" + name for name in bad_params],
        ))
        return checks

    invoice_date = _parse_date(evidence.get("invoice_date"))
    if invoice_date is None:
        checks.append(_check(
            "date_within_window", "INCONCLUSIVE",
            f"unparseable invoice_date: {evidence.get('invoice_date')!r}",
            ["UNPARSEABLE_DATE"],
        ))
    else:
        within = window_start <= invoice_date <= window_end
        checks.append(_check(
            "date_within_window", "PASS" if within else "FAIL",
            f"invoice_date {invoice_date.isoformat()} vs window "
            f"[{window_start.isoformat()}, {window_end.isoformat()}]",
            ["DATE_WITHIN_WINDOW"] if within else ["DATE_OUTSIDE_WINDOW"],
        ))

    total = _to_number(evidence.get("total"))
    tolerance = _to_number(params.get("total_tolerance"))
    tolerance = DEFAULT_TOTAL_TOLERANCE if tolerance is None else tolerance
    if total is None:
        checks.append(_check("line_items_match_total", "INCONCLUSIVE",
                             "unreadable total", ["UNREADABLE_TOTAL"]))
    else:
        line_items = evidence.get("line_items")
        if not isinstance(line_items, list) or not line_items:
            checks.append(_check("line_items_match_total", "INCONCLUSIVE",
                                 "no readable line items", ["NO_LINE_ITEMS"]))
        else:
            amounts, unreadable = [], []
            for index, item in enumerate(line_items):
                amount = _to_number(item.get("amount")) if isinstance(item, dict) else None
                if amount is None:
                    unreadable.append(index)
                else:
                    amounts.append(amount)
            if unreadable:
                checks.append(_check(
                    "line_items_match_total", "INCONCLUSIVE",
                    "unreadable amount(s) at index(es): " + ", ".join(map(str, unreadable)),
                    ["UNREADABLE_LINE_ITEM_AMOUNT"],
                ))
            else:
                line_sum = sum(amounts)
                within_tolerance = abs(line_sum - total) <= tolerance
                checks.append(_check(
                    "line_items_match_total",
                    "PASS" if within_tolerance else "FAIL",
                    f"sum {line_sum:.2f} vs total {total:.2f} (tolerance {tolerance:.2f})",
                    ["LINE_ITEMS_MATCH_TOTAL"] if within_tolerance else ["TOTAL_MISMATCH"],
                ))

    if bool(params.get("require_signature_or_stamp", False)):
        flag = evidence.get("signature_or_stamp")
        if flag is None:
            checks.append(_check("signature_or_stamp", "INCONCLUSIVE",
                                 "signature/stamp flag missing",
                                 ["SIGNATURE_OR_STAMP_UNREADABLE"]))
        elif flag:
            checks.append(_check("signature_or_stamp", "PASS",
                                 "signature/stamp present",
                                 ["SIGNATURE_OR_STAMP_PRESENT"]))
        else:
            checks.append(_check("signature_or_stamp", "FAIL",
                                 "signature/stamp required but absent",
                                 ["SIGNATURE_OR_STAMP_MISSING"]))

    return checks


def _eval_final_invoice_required(rule: dict, evidence: dict) -> list:
    params = rule.get("parameters") or {}
    checks = []

    missing = _missing_required(rule, evidence)
    if missing:
        checks.append(_check(
            "required_evidence", "INCONCLUSIVE",
            "missing/unreadable: " + ", ".join(missing),
            ["MISSING_REQUIRED_EVIDENCE"],
        ))
        return checks

    document_type = evidence.get("document_type")
    if not isinstance(document_type, str) or not document_type.strip():
        checks.append(_check(
            "final_invoice_required", "INCONCLUSIVE",
            f"unreadable document_type: {document_type!r}",
            ["UNREADABLE_DOCUMENT_TYPE"],
        ))
    else:
        require_final = bool(params.get("require_final_invoice", True))
        markers = params.get("proforma_markers") or DEFAULT_PROFORMA_MARKERS
        normalized = " ".join(document_type.casefold().split())
        is_proforma = any(marker in normalized for marker in markers)
        if require_final and is_proforma:
            checks.append(_check(
                "final_invoice_required", "FAIL",
                f"document_type {document_type!r} is a pro-forma while a "
                "final invoice is required",
                ["PROFORMA_INVOICE_NOT_FINAL"],
            ))
        else:
            checks.append(_check(
                "final_invoice_required", "PASS",
                f"document_type {document_type!r} accepted",
                ["FINAL_INVOICE_PRESENT" if require_final
                 else "FINAL_INVOICE_NOT_REQUIRED"],
            ))

    if bool(params.get("require_line_item_description", True)):
        flag = evidence.get("line_items_have_descriptions")
        if flag is None:
            checks.append(_check("line_item_descriptions", "INCONCLUSIVE",
                                 "line_items_have_descriptions flag missing",
                                 ["LINE_ITEM_DESCRIPTION_UNREADABLE"]))
        elif flag:
            checks.append(_check("line_item_descriptions", "PASS",
                                 "line item descriptions present",
                                 ["LINE_ITEM_DESCRIPTIONS_PRESENT"]))
        else:
            checks.append(_check("line_item_descriptions", "FAIL",
                                 "line item descriptions required but absent",
                                 ["LINE_ITEM_DESCRIPTION_MISSING"]))

    return checks


def _eval_visual_condition_check(rule: dict, evidence: dict) -> list:
    params = rule.get("parameters") or {}
    checks = []

    missing = _missing_required(rule, evidence)
    if missing:
        checks.append(_check(
            "required_evidence", "INCONCLUSIVE",
            "missing/unreadable: " + ", ".join(missing),
            ["MISSING_REQUIRED_EVIDENCE"],
        ))
        return checks

    claimed = params.get("claimed_condition")
    if not isinstance(claimed, str) or not claimed.strip():
        checks.append(_check(
            "rule_parameters", "INCONCLUSIVE",
            "missing rule parameter: claimed_condition",
            ["MISSING_RULE_PARAMETER:claimed_condition"],
        ))
        return checks

    status = evidence.get("observation_status")
    normalized = status.strip().casefold() if isinstance(status, str) else None
    if normalized not in VALID_OBSERVATION_STATUSES:
        checks.append(_check(
            "observed_condition", "INCONCLUSIVE",
            f"unknown observation_status: {status!r}",
            ["UNKNOWN_OBSERVATION_STATUS"],
        ))
    elif normalized == "unclear":
        checks.append(_check("observed_condition", "INCONCLUSIVE",
                             f"observation of {claimed!r} is unclear",
                             ["OBSERVATION_UNCLEAR"]))
    elif normalized == "damaged" and not bool(params.get("as_is", False)):
        checks.append(_check(
            "observed_condition", "FAIL",
            f"claimed condition {claimed!r} contradicted by visible damage",
            ["CONDITION_DAMAGED"],
        ))
    elif normalized == "damaged":
        checks.append(_check(
            "observed_condition", "PASS",
            f"damage observed but the as-is waiver covers {claimed!r}",
            ["AS_IS_WAIVER_APPLIED"],
        ))
    else:
        checks.append(_check(
            "observed_condition", "PASS",
            f"observed status ok is consistent with {claimed!r}",
            ["CONDITION_OK"],
        ))

    return checks


def _eval_cross_doc_consistency(rule: dict, evidence: dict) -> list:
    """Compare a base document with an addendum/invoice (mapped to hud_52641a).

    Checks normalized party name and property/entity address equality, plus
    effective/expiration date alignment (exact match by default; either check
    can be disabled via `require_effective_match` / `require_expiration_match`).
    Missing, unclear or unparseable fields yield INCONCLUSIVE, never a guess.
    """
    params = rule.get("parameters") or {}
    checks = []

    missing = _missing_required(rule, evidence)
    if missing:
        checks.append(_check(
            "required_evidence", "INCONCLUSIVE",
            "missing/unreadable: " + ", ".join(missing),
            ["MISSING_REQUIRED_EVIDENCE"],
        ))
        return checks

    base_party = _normalize_text(evidence.get("base_party_name"))
    doc_party = _normalize_text(evidence.get("doc_party_name"))
    if base_party and doc_party:
        party_match = base_party == doc_party
        checks.append(_check(
            "party_name_match", "PASS" if party_match else "FAIL",
            f"base {base_party!r} vs doc {doc_party!r}",
            ["PARTY_NAME_MATCH"] if party_match else ["PARTY_NAME_MISMATCH"],
        ))
    else:
        checks.append(_check("party_name_match", "INCONCLUSIVE",
                             "unreadable party name(s)",
                             ["UNREADABLE_PARTY_NAME"]))

    base_address = _normalize_text(evidence.get("base_address"))
    doc_address = _normalize_text(evidence.get("doc_address"))
    if base_address and doc_address:
        address_match = base_address == doc_address
        checks.append(_check(
            "address_match", "PASS" if address_match else "FAIL",
            f"base {base_address!r} vs doc {doc_address!r}",
            ["ADDRESS_MATCH"] if address_match else ["ADDRESS_MISMATCH"],
        ))
    else:
        checks.append(_check("address_match", "INCONCLUSIVE",
                             "unreadable address(es)",
                             ["UNREADABLE_ADDRESS"]))

    alignments = (
        ("effective_date_alignment", "require_effective_match",
         "base_effective_date", "doc_effective_date",
         "EFFECTIVE_DATE_ALIGNED", "EFFECTIVE_DATE_MISMATCH"),
        ("expiration_date_alignment", "require_expiration_match",
         "base_expiration_date", "doc_expiration_date",
         "EXPIRATION_DATE_ALIGNED", "EXPIRATION_DATE_MISMATCH"),
    )
    for name, param, base_field, doc_field, pass_code, fail_code in alignments:
        if not bool(params.get(param, True)):
            continue
        base_date = _parse_date(evidence.get(base_field))
        doc_date = _parse_date(evidence.get(doc_field))
        if base_date is None or doc_date is None:
            checks.append(_check(name, "INCONCLUSIVE",
                                 f"unparseable {base_field} or {doc_field}",
                                 ["UNPARSEABLE_DATE"]))
        else:
            aligned = base_date == doc_date
            checks.append(_check(
                name, "PASS" if aligned else "FAIL",
                f"base {base_date.isoformat()} vs doc {doc_date.isoformat()}",
                [pass_code] if aligned else [fail_code],
            ))

    return checks


RULE_EVALUATORS = {
    "invoice_date_and_total": _eval_invoice_date_and_total,
    "final_invoice_required": _eval_final_invoice_required,
    "visual_condition_check": _eval_visual_condition_check,
    "cross_doc_consistency": _eval_cross_doc_consistency,
}


def evaluate_rule(rule: dict, evidence: dict) -> dict:
    """Evaluate `rule` against `evidence`; see module docstring for schemas."""
    if not isinstance(rule, dict) or not isinstance(evidence, dict):
        return {
            "verdict": VERDICT_INCONCLUSIVE,
            "reason_codes": ["INVALID_INPUT"],
            "checks": [_check("input_validation", "INCONCLUSIVE",
                              "rule and evidence must be dicts",
                              ["INVALID_INPUT"])],
        }
    evaluator = RULE_EVALUATORS.get(rule.get("type"))
    if evaluator is None:
        return {
            "verdict": VERDICT_INCONCLUSIVE,
            "reason_codes": ["UNKNOWN_RULE_TYPE"],
            "checks": [_check("rule_type", "INCONCLUSIVE",
                              f"unknown rule type: {rule.get('type')!r}",
                              ["UNKNOWN_RULE_TYPE"])],
        }
    checks = evaluator(rule, evidence)
    reason_codes = sorted({code for check in checks
                           for code in check["reason_codes"]})
    return {"verdict": _aggregate(checks),
            "reason_codes": reason_codes,
            "checks": checks}