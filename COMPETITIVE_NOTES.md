# COMPETITIVE_NOTES — verified landscape (Nebius AI Builder Hackathon)

Verified as of 2027-01-01. Facts below are limited to what was observed on
public submission pages at verification time. Update this file (with a new
verification date) before designing features that touch these areas.

## Verified adjacent submissions

| Submission | Verified scope | Nearest overlap with ClauseProof |
| --- | --- | --- |
| AI4 Gate for Documents | SHA-256 + Ed25519 approval of VL extractions | Evidence integrity; we ship SHA-256 bundle + offline replay, Ed25519 signing not yet implemented |
| EveryPage | 3-read deterministic consensus on messy scans | Determinism; consensus by read repetition, not code-based rule evaluation |
| Move-out Witness | Move-in vs move-out property photo comparison | Visual condition evidence; single narrow use case |
| SpecLens | DevSecOps / architecture diagram auditor | Document/diagram auditing; different domain |
| SpecTrace | DevSecOps / architecture diagram auditor; lists SLA/legal as future work | Document/diagram auditing; their SLA/legal roadmap may enter our whitespace |
| Switchproof | Slice-based deterministic release gate on Token Factory | Deterministic gating on the same platform |

## ClauseProof open whitespace (no competitor found combining all three)

1. Local PII redaction BEFORE sending anything to the cloud VL API
   (`pii_redactor.py` runs before every Nebius Token Factory call).
2. Multi-document / cross-page contract-vs-evidence verification.
3. Pure deterministic Python rule engine returning only
   `COMPLIANT` / `NON_COMPLIANT` / `INCONCLUSIVE` (`verifier.py`).

## Quality bars to match or beat

- Offline-verifiable audit bundle (SHA-256 + replay without API key):
  MATCHED by `audit_bundle.py` (`bundle_sha256` over canonical sorted-keys
  JSON + `verify_audit_bundle` replay; no API key required). Remaining gap vs
  AI4 Gate: no Ed25519 signatures yet.
- Adversarial per-slice evaluation (conflicting clauses, outdated attachments,
  prompt injection inside documents, partial/visual PII): NOT YET COVERED -
  the current dataset has 7 VERIFIED clean cases; adversarial slices are open
  work per `VALIDATION_CHECKLIST.md`.