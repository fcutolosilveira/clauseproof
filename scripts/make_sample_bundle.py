"""Generate the zero-PII offline demo bundle for ClauseProof.

Writes `data/sample_audit_bundle.json` and `data/sample_rule.json` from a
SYNTHETIC visual_condition_check case (watertight ceiling / damaged ->
NON_COMPLIANT), built deterministically with audit_bundle.build_audit_bundle
using a FIXED timestamp so the committed JSON is byte-stable.

No API key and no network access are required. The bundle contains no real
image (the image_sha256 is a digest of a synthetic placeholder) and no PII -
digests only, matching the audit-bundle privacy guarantees. The script
self-verifies the written files offline and prints the result.
"""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from audit_bundle import build_audit_bundle, verify_audit_bundle  # noqa: E402
from verifier import evaluate_rule  # noqa: E402

FIXED_TIMESTAMP_UTC = "2027-01-02T00:00:00+00:00"
CONTEXT = ("Lease covenant: the leased premises must remain watertight; "
           "the landlord must repair any active ceiling leaks.")
IMAGE_SHA = hashlib.sha256(b"clauseproof-synthetic-demo-image").hexdigest()

RULE = {
    "type": "visual_condition_check",
    "parameters": {"claimed_condition": "watertight_ceiling", "as_is": False},
}


def _synthetic_trace():
    return {
        "model": "synthetic-offline-example",
        "latency_s": 0.0,
        "redaction_counts": {"email": 0, "phone": 0, "cpf": 0, "cnpj": 0, "ssn": 0},
        "extracted_evidence": {
            "observation_status": "damaged",
            "observation_note": ("Synthetic example: visible ceiling damage "
                                 "recorded for offline demo purposes."),
        },
        "result": evaluate_rule(RULE, {"observation_status": "damaged"}),
        "parse_error": None,
        "image_sha256": IMAGE_SHA,
        "redacted_context_sha256": hashlib.sha256(CONTEXT.encode("utf-8")).hexdigest(),
        "injection_flags": [],
    }


def main() -> int:
    trace = _synthetic_trace()
    bundle = build_audit_bundle(trace, RULE, redacted_context=CONTEXT,
                                image_sha256=IMAGE_SHA,
                                timestamp_utc=FIXED_TIMESTAMP_UTC)

    data_dir = ROOT / "data"
    data_dir.mkdir(exist_ok=True)
    bundle_path = data_dir / "sample_audit_bundle.json"
    rule_path = data_dir / "sample_rule.json"
    bundle_path.write_text(json.dumps(bundle, indent=2, sort_keys=True) + "\n",
                           encoding="utf-8")
    rule_path.write_text(json.dumps(RULE, indent=2, sort_keys=True) + "\n",
                         encoding="utf-8")

    loaded_bundle = json.loads(bundle_path.read_text(encoding="utf-8"))
    loaded_rule = json.loads(rule_path.read_text(encoding="utf-8"))
    report = verify_audit_bundle(loaded_bundle, loaded_rule)
    assert report["integrity_ok"], report
    assert report["replay_match"], report
    assert report["replayed_verdict"] == "NON_COMPLIANT", report
    print(f"wrote {bundle_path.name} and {rule_path.name}")
    print(f"integrity_ok={report['integrity_ok']} "
          f"replay_match={report['replay_match']} "
          f"replayed_verdict={report['replayed_verdict']} "
          f"bundle_sha256={bundle['bundle_sha256']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())