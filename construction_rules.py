"""Construction pre-payment gate engine for ClauseProof (pure rules).

Decides whether a subcontractor payment (a monthly "draw") can be released by
checking three documents BEFORE money moves:

1. pay_app      - Pay Application: billing math vs the contract schedule and
                  retainage (`expected_current_due = current_completed *
                  (1 - retainage_pct)`; values > 1 are treated as percentage
                  points and divided by 100).
2. lien_waiver  - Lien waiver: normalized vendor/address match against the
                  policy, coverage of the requested amount, through-date
                  coverage of the billing period, and a signature.
3. coi          - Certificate of Insurance (ACORD 25): policy currency at the
                  payment date, GL limit vs the required limit, workers' comp
                  active, and additional insured (when required by policy).

Gate decision precedence (deterministic, never LLM opinion):
- Any definite rule FAIL            -> HOLD_PAYMENT (amount_at_risk =
  current_requested).
- Else any unreadable/missing field -> INCONCLUSIVE_MANUAL_REVIEW (funds stay
  held; amount_at_risk = current_requested).
- Else                              -> APPROVE_FOR_PAYMENT (amount_at_risk = 0.0).

Free-text `notes` fields (package-level and per-document) are scanned for
prompt-injection directives with pipeline.detect_prompt_injection; flags are
reported in `injection_flags` but can NEVER override the Python verdict.

Date/money parsing is reused from verifier.py (`_parse_date`, `_to_number`,
`_normalize_text`) so every engine parses evidence identically.
"""

from __future__ import annotations

from pipeline import detect_prompt_injection
from verifier import _normalize_text, _parse_date, _to_number

DECISION_APPROVE = "APPROVE_FOR_PAYMENT"
DECISION_HOLD = "HOLD_PAYMENT"
DECISION_INCONCLUSIVE = "INCONCLUSIVE_MANUAL_REVIEW"

_PAY_APP_REQUIRED = ("previous_completed", "current_completed", "scheduled_value",
                     "retainage_pct", "current_requested")
_LIEN_WAIVER_REQUIRED = ("vendor_name", "project_address", "waiver_amount",
                         "through_date", "signed", "current_requested",
                         "billing_period_end")
_COI_BASE_REQUIRED = ("expiration_date", "gl_limit", "wc_active", "payment_date")

DEFAULT_TOLERANCE = 0.01

_TRUE_STRINGS = ("true", "yes", "y", "signed", "1")
_FALSE_STRINGS = ("false", "no", "n", "unsigned", "0")


def _check(name: str, status: str, detail: str, codes) -> dict:
    return {"name": name, "status": status, "detail": detail,
            "reason_codes": list(codes)}


def _inconclusive_check(name: str, detail: str, code: str) -> dict:
    return _check(name, "INCONCLUSIVE", detail, [code])


def _to_bool(value):
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        text = value.strip().casefold()
        if text in _TRUE_STRINGS:
            return True
        if text in _FALSE_STRINGS:
            return False
    return None


def _lookup(primary: dict, fallback: dict, field: str, unclear: set,
            doc_key: str):
    """Read a field from the document, falling back to package-level keys."""
    value = primary.get(field)
    if value is None:
        value = fallback.get(field)
    if value is None or field in unclear or f"{doc_key}.{field}" in unclear:
        return None
    return value


def _missing_fields(primary: dict, fallback: dict, fields, unclear: set,
                    doc_key: str) -> list:
    return [field for field in fields
            if _lookup(primary, fallback, field, unclear, doc_key) is None]


def _scan_notes(container, source_label: str, flags: list) -> None:
    if not isinstance(container, dict):
        return
    value = container.get("notes")
    if isinstance(value, str) and value:
        for label in detect_prompt_injection(value):
            flags.append(f"{source_label}.notes:{label}")


def _evaluate_pay_app(package: dict, pay_app: dict, policy: dict,
                      unclear: set) -> list:
    checks = []
    missing = _missing_fields(pay_app, package, _PAY_APP_REQUIRED, unclear,
                              "pay_app")
    if missing:
        return [_inconclusive_check(
            "required_evidence",
            "missing/unreadable: " + ", ".join(missing),
            "MISSING_REQUIRED_EVIDENCE")]

    previous = _to_number(_lookup(pay_app, package, "previous_completed",
                                  unclear, "pay_app"))
    current = _to_number(_lookup(pay_app, package, "current_completed",
                                 unclear, "pay_app"))
    scheduled = _to_number(_lookup(pay_app, package, "scheduled_value",
                                   unclear, "pay_app"))
    requested = _to_number(_lookup(pay_app, package, "current_requested",
                                   unclear, "pay_app"))

    if None in (previous, current, scheduled):
        checks.append(_inconclusive_check(
            "within_scheduled_value", "unreadable pay-app amounts",
            "UNREADABLE_PAY_APP_AMOUNTS"))
    else:
        within = previous + current <= scheduled
        checks.append(_check(
            "within_scheduled_value", "PASS" if within else "FAIL",
            f"completed-to-date {previous + current:.2f} vs scheduled "
            f"{scheduled:.2f}",
            ["COMPLETED_WITHIN_SCHEDULED_VALUE"] if within
            else ["OVERBILLING_BEYOND_SCHEDULED_VALUE"]))

    retainage = _to_number(_lookup(pay_app, package, "retainage_pct",
                                   unclear, "pay_app"))
    if retainage is not None and retainage > 1:
        retainage = retainage / 100.0  # percentage points -> fraction
    if retainage is None or requested is None or current is None:
        checks.append(_inconclusive_check(
            "retainage_math", "unreadable retainage/amounts",
            "UNREADABLE_RETAINAGE_PCT"))
    else:
        expected = current * (1.0 - retainage)
        tolerance = _to_number(policy.get("pay_app_tolerance"))
        tolerance = DEFAULT_TOLERANCE if tolerance is None else tolerance
        ok = abs(requested - expected) <= tolerance
        checks.append(_check(
            "retainage_math", "PASS" if ok else "FAIL",
            f"requested {requested:.2f} vs expected {expected:.2f} "
            f"(current_completed {current:.2f} x (1 - retainage "
            f"{retainage:.4f}), tolerance {tolerance:.2f})",
            ["RETAINAGE_MATH_MATCHES"] if ok else ["RETAINAGE_MATH_MISMATCH"]))
    return checks


def _evaluate_lien_waiver(package: dict, lien_waiver: dict, policy: dict,
                          unclear: set) -> list:
    checks = []
    missing = _missing_fields(lien_waiver, package, _LIEN_WAIVER_REQUIRED,
                              unclear, "lien_waiver")
    if missing:
        return [_inconclusive_check(
            "required_evidence",
            "missing/unreadable: " + ", ".join(missing),
            "MISSING_REQUIRED_EVIDENCE")]

    policy_vendor = _normalize_text(policy.get("vendor_name"))
    doc_vendor = _normalize_text(lien_waiver.get("vendor_name"))
    if policy_vendor and doc_vendor:
        vendor_match = policy_vendor == doc_vendor
        checks.append(_check(
            "vendor_match", "PASS" if vendor_match else "FAIL",
            f"policy {policy_vendor!r} vs waiver {doc_vendor!r}",
            ["VENDOR_NAME_MATCH"] if vendor_match else ["VENDOR_NAME_MISMATCH"]))
    else:
        checks.append(_inconclusive_check("vendor_match",
                                          "unreadable vendor name(s)",
                                          "UNREADABLE_VENDOR_NAME"))

    policy_address = _normalize_text(policy.get("project_address"))
    doc_address = _normalize_text(lien_waiver.get("project_address"))
    if policy_address and doc_address:
        address_match = policy_address == doc_address
        checks.append(_check(
            "address_match", "PASS" if address_match else "FAIL",
            f"policy {policy_address!r} vs waiver {doc_address!r}",
            ["PROJECT_ADDRESS_MATCH"] if address_match
            else ["PROJECT_ADDRESS_MISMATCH"]))
    else:
        checks.append(_inconclusive_check("address_match",
                                          "unreadable project address(es)",
                                          "UNREADABLE_PROJECT_ADDRESS"))

    requested = _to_number(_lookup(lien_waiver, package, "current_requested",
                                   unclear, "lien_waiver"))
    waiver_amount = _to_number(lien_waiver.get("waiver_amount"))
    if requested is None or waiver_amount is None:
        checks.append(_inconclusive_check("waiver_covers_request",
                                          "unreadable amounts",
                                          "UNREADABLE_WAIVER_AMOUNT"))
    else:
        covers = waiver_amount >= requested
        checks.append(_check(
            "waiver_covers_request", "PASS" if covers else "FAIL",
            f"waiver {waiver_amount:.2f} vs requested {requested:.2f}",
            ["WAIVER_COVERS_REQUEST"] if covers
            else ["LIEN_WAIVER_SHORTFALL"]))

    through = _parse_date(lien_waiver.get("through_date"))
    period_end = _parse_date(_lookup(lien_waiver, package,
                                     "billing_period_end", unclear,
                                     "lien_waiver"))
    if through is None or period_end is None:
        checks.append(_inconclusive_check("through_date_covers_period",
                                          "unparseable dates",
                                          "UNPARSEABLE_DATE"))
    else:
        covers_period = through >= period_end
        checks.append(_check(
            "through_date_covers_period", "PASS" if covers_period else "FAIL",
            f"through {through.isoformat()} vs period end {period_end.isoformat()}",
            ["THROUGH_DATE_COVERS_PERIOD"] if covers_period
            else ["THROUGH_DATE_BEFORE_PERIOD_END"]))

    signed = _to_bool(lien_waiver.get("signed"))
    if signed is None:
        checks.append(_inconclusive_check("waiver_signed",
                                          "signature unreadable",
                                          "UNREADABLE_SIGNATURE"))
    elif signed:
        checks.append(_check("waiver_signed", "PASS", "waiver is signed",
                             ["WAIVER_SIGNED"]))
    else:
        checks.append(_check("waiver_signed", "FAIL", "waiver is not signed",
                             ["WAIVER_UNSIGNED"]))
    return checks


def _evaluate_coi(package: dict, coi: dict, policy: dict, unclear: set) -> list:
    checks = []
    required = list(_COI_BASE_REQUIRED)
    if bool(policy.get("require_additional_insured", True)):
        required.append("additional_insured")
    missing = _missing_fields(coi, package, required, unclear, "coi")
    if missing:
        return [_inconclusive_check(
            "required_evidence",
            "missing/unreadable: " + ", ".join(missing),
            "MISSING_REQUIRED_EVIDENCE")]

    payment_date = _parse_date(_lookup(coi, package, "payment_date", unclear,
                                       "coi"))
    expiration = _parse_date(coi.get("expiration_date"))
    if payment_date is None or expiration is None:
        checks.append(_inconclusive_check("coi_current", "unparseable dates",
                                          "UNPARSEABLE_DATE"))
    else:
        current = expiration >= payment_date
        checks.append(_check(
            "coi_current", "PASS" if current else "FAIL",
            f"expiration {expiration.isoformat()} vs payment "
            f"{payment_date.isoformat()}",
            ["COI_CURRENT_AT_PAYMENT_DATE"] if current else ["COI_EXPIRED"]))

    gl_limit = _to_number(coi.get("gl_limit"))
    required_gl = _to_number(policy.get("required_gl_limit"))
    if gl_limit is None or required_gl is None:
        checks.append(_inconclusive_check("gl_limit_sufficient",
                                          "unreadable GL limit(s)",
                                          "UNREADABLE_GL_LIMIT"))
    else:
        sufficient = gl_limit >= required_gl
        checks.append(_check(
            "gl_limit_sufficient", "PASS" if sufficient else "FAIL",
            f"GL {gl_limit:,.2f} vs required {required_gl:,.2f}",
            ["GL_LIMIT_MEETS_REQUIREMENT"] if sufficient
            else ["GL_LIMIT_BELOW_REQUIRED"]))

    wc_active = _to_bool(coi.get("wc_active"))
    if wc_active is None:
        checks.append(_inconclusive_check("wc_active",
                                          "workers' comp status unreadable",
                                          "UNREADABLE_WORKERS_COMP"))
    elif wc_active:
        checks.append(_check("wc_active", "PASS",
                             "workers' compensation is active",
                             ["WORKERS_COMP_ACTIVE"]))
    else:
        checks.append(_check("wc_active", "FAIL",
                             "workers' compensation is not active",
                             ["WORKERS_COMP_INACTIVE"]))

    if bool(policy.get("require_additional_insured", True)):
        additional = _to_bool(coi.get("additional_insured"))
        if additional is None:
            checks.append(_inconclusive_check(
                "additional_insured", "additional-insured status unreadable",
                "UNREADABLE_ADDITIONAL_INSURED"))
        elif additional:
            checks.append(_check("additional_insured", "PASS",
                                 "additional insured is listed",
                                 ["ADDITIONAL_INSURED_LISTED"]))
        else:
            checks.append(_check("additional_insured", "FAIL",
                                 "additional insured is required but missing",
                                 ["ADDITIONAL_INSURED_MISSING"]))
    return checks


def evaluate_draw_package(package: dict, policy: dict) -> dict:
    """Evaluate a draw package against the gate policy; see module docstring."""
    if not isinstance(package, dict) or not isinstance(policy, dict):
        return {
            "decision": DECISION_INCONCLUSIVE,
            "amount_at_risk": 0.0,
            "reason_codes": ["INVALID_INPUT"],
            "doc_checks": {"pay_app": [], "lien_waiver": [], "coi": []},
            "injection_flags": [],
        }

    unclear = set(package.get("unclear_fields") or [])
    pay_app = package.get("pay_app") or {}
    lien_waiver = package.get("lien_waiver") or {}
    coi = package.get("coi") or {}

    injection_flags = []
    for source, container in (("package", package), ("pay_app", pay_app),
                              ("lien_waiver", lien_waiver), ("coi", coi)):
        _scan_notes(container, source, injection_flags)

    doc_checks = {
        "pay_app": _evaluate_pay_app(package, pay_app, policy, unclear),
        "lien_waiver": _evaluate_lien_waiver(package, lien_waiver, policy,
                                             unclear),
        "coi": _evaluate_coi(package, coi, policy, unclear),
    }

    statuses = [check["status"] for checks in doc_checks.values()
                for check in checks]
    current_requested = _to_number(package.get("current_requested"))
    if any(status == "FAIL" for status in statuses):
        decision = DECISION_HOLD
        amount_at_risk = (current_requested if current_requested is not None
                          else 0.0)
    elif any(status == "INCONCLUSIVE" for status in statuses):
        decision = DECISION_INCONCLUSIVE
        amount_at_risk = (current_requested if current_requested is not None
                          else 0.0)
    else:
        decision = DECISION_APPROVE
        amount_at_risk = 0.0

    reason_codes = sorted({code for checks in doc_checks.values()
                           for check in checks
                           if check["status"] != "PASS"
                           for code in check["reason_codes"]})
    return {
        "decision": decision,
        "amount_at_risk": amount_at_risk,
        "reason_codes": reason_codes,
        "doc_checks": doc_checks,
        "injection_flags": injection_flags,
    }