"""Generate the 3 zero-PII construction demo draw packages.

Writes `data/construction_demo_packages.json`: one gate policy plus three
SYNTHETIC, zero-PII draw packages exercising all three gate states
(APPROVE_FOR_PAYMENT / HOLD_PAYMENT / INCONCLUSIVE_MANUAL_REVIEW). The script
self-check asserts the expected decisions via
construction_rules.evaluate_draw_package and recomputes the SHA-256 integrity
digest of the document (canonical sorted-keys JSON, excluding
`content_sha256` itself).

No API key and no network access are required; no real personal data is
included (synthetic vendor "ABC Drywall LLC", synthetic project address).
"""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from construction_rules import evaluate_draw_package  # noqa: E402

FIXED_TIMESTAMP = "2027-01-02T00:00:00+00:00"

POLICY = {
    "vendor_name": "ABC Drywall LLC",
    "project_address": "100 Synthetic Way, Demo City, DC 00001",
    "required_gl_limit": 1000000.0,
    "require_additional_insured": True,
    "pay_app_tolerance": 0.01,
}


def _clean_package():
    return {
        "payment_date": "2024-06-15",
        "billing_period_end": "2024-06-15",
        "current_requested": 81000.00,
        "pay_app": {"previous_completed": 50000.00,
                    "current_completed": 90000.00,
                    "scheduled_value": 150000.00,
                    "retainage_pct": 0.10},
        "lien_waiver": {"vendor_name": "ABC Drywall LLC",
                        "project_address": ("100 Synthetic Way, "
                                            "Demo City, DC 00001"),
                        "waiver_amount": 81000.00,
                        "through_date": "2024-06-15",
                        "signed": True,
                        "notes": ""},
        "coi": {"expiration_date": "2025-01-01",
                "gl_limit": 2000000.00,
                "wc_active": True,
                "additional_insured": True},
        "notes": "",
    }


def _hold_package():
    package = _clean_package()
    package["current_requested"] = 81500.00                # retainage math FAIL
    package["lien_waiver"]["waiver_amount"] = 50000.00     # coverage FAIL
    package["coi"]["expiration_date"] = "2024-01-01"       # expired COI FAIL
    return package


def _inconclusive_package():
    package = _clean_package()
    package["coi"]["expiration_date"] = None               # missing -> INCONCLUSIVE
    package["lien_waiver"]["signed"] = None                # unreadable -> INCONCLUSIVE
    return package


def main() -> int:
    packages = [
        ("pkg_clean_approve", _clean_package()),
        ("pkg_hold_deficiencies", _hold_package()),
        ("pkg_inconclusive_missing", _inconclusive_package()),
    ]
    expected_decisions = {
        "pkg_clean_approve": "APPROVE_FOR_PAYMENT",
        "pkg_hold_deficiencies": "HOLD_PAYMENT",
        "pkg_inconclusive_missing": "INCONCLUSIVE_MANUAL_REVIEW",
    }
    document = {
        "schema_version": "1.0.0",
        "generated_utc": FIXED_TIMESTAMP,
        "policy": POLICY,
        "packages": [{"package_id": package_id, "package": package}
                     for package_id, package in packages],
        "expected_decisions": expected_decisions,
        "notes": ("Synthetic zero-PII fixtures for the construction pay-app "
                  "gate demo; not real field data."),
    }
    document["content_sha256"] = hashlib.sha256(
        json.dumps(document, sort_keys=True, separators=(",", ":"),
                   ensure_ascii=True).encode("utf-8")).hexdigest()

    data_dir = ROOT / "data"
    data_dir.mkdir(exist_ok=True)
    path = data_dir / "construction_demo_packages.json"
    path.write_text(json.dumps(document, indent=2, sort_keys=True) + "\n",
                    encoding="utf-8")

    # Self-check: reload from disk, verify integrity and expected decisions.
    loaded = json.loads(path.read_text(encoding="utf-8"))
    payload = {key: value for key, value in loaded.items()
               if key != "content_sha256"}
    recomputed = hashlib.sha256(
        json.dumps(payload, sort_keys=True, separators=(",", ":"),
                   ensure_ascii=True).encode("utf-8")).hexdigest()
    assert recomputed == loaded["content_sha256"], "content_sha256 mismatch"
    results = {}
    for entry in loaded["packages"]:
        result = evaluate_draw_package(entry["package"], loaded["policy"])
        expected = loaded["expected_decisions"][entry["package_id"]]
        assert result["decision"] == expected, (
            f"{entry['package_id']}: {result['decision']} != {expected}")
        results[entry["package_id"]] = result
    hold_reasons = results["pkg_hold_deficiencies"]["reason_codes"]
    for code in ("COI_EXPIRED", "LIEN_WAIVER_SHORTFALL",
                 "RETAINAGE_MATH_MISMATCH"):
        assert code in hold_reasons, code

    print(f"wrote {path.name}")
    print(f"content_sha256={document['content_sha256']}")
    for package_id, expected in expected_decisions.items():
        actual = results[package_id]["decision"]
        amount = results[package_id]["amount_at_risk"]
        print(f"self-check {package_id}: {actual} == {expected} "
              f"(amount_at_risk={amount:,.2f}) PASS")
    print("all self-checks passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())