# STATUS — feat/e2e-vl-pipeline

Branch: `feat/e2e-vl-pipeline` (branched from `feat/deterministic-verifier` at `77137c6`).

## Summary of changes
- Commit `0721e8f` — `feat: add verified public dataset manifest and status handoff`:
  - `data/dataset_manifest.json`: 7 evaluation cases, all `license_status: VERIFIED` (`inv_01`, `inv_02` — CC0 1.0 Wikimedia Commons, `text+scan`; `dmg_01` — CC0 1.0 Commons, `dmg_02` — US Federal Public Domain / FEMA, `clause+photo`; `hud_52580`, `hud_90105a`, `hud_52641a` — US Federal Public Domain hud.gov, `form+checkbox`), each with `target_rule` and `expected_verdicts` conditions (COMPLIANT / NON_COMPLIANT / INCONCLUSIVE).
- Commit `ec40db7` (feat/eval-dataset-manifest) — `feat: add deterministic self-check gate and cline rules`:
  - `scripts/verify_branch.py`: stdlib-only self-check gate (branch guard, forbidden-path guard against `.env` / `.venv/` / `test.png` / `__pycache__/`, `data/*.json` validation, manifest required-keys check, `STATUS.md` presence, `unittest discover`); exits 1 on failure.
  - `.clinerules`: concise working rules for future Cline tasks.
  - `STATUS.md`: this handoff.

## Validation command outputs (exact)

### Dataset manifest (commit 0721e8f)
```
PS> python -c "import json; print(len(json.load(open('data/dataset_manifest.json', encoding='utf-8'))))"
7
PS> python -m unittest test_pii_redactor.py
..............
----------------------------------------------------------------------
Ran 14 tests in 0.001s

OK
```

### Self-check gate (commit ec40db7 - feat/eval-dataset-manifest)
```
PS> python scripts/verify_branch.py
==================================================================
VERIFY_BRANCH SELF-CHECK - repo: C:\Users\fcuto_qe9639w\clauseproof\clauseproof
==================================================================
[PASS] branch is not main - feat/eval-dataset-manifest
[PASS] forbidden paths not tracked/staged - 10 tracked, 0 staged path(s) clean
[PASS] data/*.json parse cleanly - 1 file(s) checked
[PASS] manifest required keys - 7 case(s) checked
[PASS] STATUS.md exists and non-empty - 1727 byte(s)
[PASS] unittest discover - Ran 14 tests in 0.003s | OK
------------------------------------------------------------------
RESULT: PASS - 6 check(s) passed, 0 warning(s)
```

## Deterministic verification engine (this branch)

This commit — `feat: add deterministic verification engine`:
- `verifier.py`: stdlib-only rule evaluation engine. `evaluate_rule(rule, evidence)`
  returns `{"verdict", "reason_codes", "checks"}` with verdicts computed by code,
  never by LLM opinion. Rule types mapped to the dataset manifest via
  `MANIFEST_CASE_TO_RULE_TYPE`:
  - `invoice_date_and_total` (`inv_01`): invoice date within `[window_start, window_end]`,
    line-item sum vs total within inclusive tolerance, optional signature/stamp flag;
    missing/unreadable evidence -> INCONCLUSIVE.
  - `final_invoice_required` (`inv_02`): rejects pro-forma document types when
    `require_final_invoice` is True (markers: proforma/pro-forma/pro forma/performa)
    plus a required line-item description flag.
  - `visual_condition_check` (`dmg_01`, `dmg_02`): claimed condition vs observation
    status `ok`/`damaged`/`unclear`, honoring the `as_is` waiver flag.
- `test_verifier.py`: 31 unittest cases covering COMPLIANT / NON_COMPLIANT /
  INCONCLUSIVE paths for all three rule types plus edge cases (tolerance boundary,
  missing fields, unclear fields, as_is waiver, unknown rule type, input validation,
  result schema, manifest mapping).

### verifier unit tests (exact)
```
PS> python -m unittest test_verifier.py
...............................
----------------------------------------------------------------------
Ran 31 tests in 0.005s

OK
```

### Self-check gate on this branch (exact)
(Captured before this STATUS update; the byte-count line reflects STATUS.md at capture time.)
```
PS> python scripts/verify_branch.py
==================================================================
VERIFY_BRANCH SELF-CHECK - repo: C:\Users\fcuto_qe9639w\clauseproof\clauseproof
==================================================================
[PASS] branch is not main - feat/deterministic-verifier
[PASS] forbidden paths not tracked/staged - 12 tracked, 0 staged path(s) clean
[PASS] data/*.json parse cleanly - 1 file(s) checked
[PASS] manifest required keys - 7 case(s) checked
[PASS] STATUS.md exists and non-empty - 2347 byte(s)
[PASS] unittest discover - Ran 45 tests in 0.005s | OK
------------------------------------------------------------------
RESULT: PASS - 6 check(s) passed, 0 warning(s)
```

## End-to-end VL pipeline (this branch)

This commit — `feat: add end-to-end VL verification pipeline`:
- `verifier.py` verdict aggregation fixed: a definite FAIL now beats INCONCLUSIVE
  (`FAIL -> NON_COMPLIANT`, else `INCONCLUSIVE -> INCONCLUSIVE`, else `COMPLIANT`).
  Added regression test `test_fail_beats_inconclusive_in_aggregation` proving a
  proven breach is never downgraded by unreadable fields; also exposed
  `required_evidence_fields(rule)` as a public helper used by the pipeline prompt.
- `pipeline.py`: `verify_evidence(image_path, rule, context_text="", client=None)`
  connecting `pii_redactor` -> Nebius Token Factory (`nvidia/Nemotron-3.5-Super-VL`,
  `max_tokens=1500`, `temperature=0.0`, `enable_thinking: False`) -> `verifier.evaluate_rule`:
  - `context_text` is redacted locally BEFORE the prompt is built (raw PII never leaves the machine).
  - Local image encoded as base64 data URL; MIME detected from `.png`/`.jpg`/`.jpeg`/`.webp`.
  - Defensive extraction: `str` or list-of-parts `message.content`, ```json fences stripped,
    brace-span fallback; parse failure -> `unclear_fields` evidence -> INCONCLUSIVE, never crashes.
  - No strict JSON schema with `maxItems` (known loop risk).
  - Auditable trace: `model`, `latency_s`, `usage`, `redaction_counts`, `extracted_evidence`,
    `result`, `parse_error`.
- `test_pipeline.py`: 8 unittest cases with `unittest.mock` (zero real API calls).

### pipeline + verifier unit tests (exact)
```
PS> python -m unittest test_verifier test_pipeline
........................................
----------------------------------------------------------------------
Ran 40 tests in 0.030s

OK
```

### Self-check gate on this branch (exact)
(Captured before this STATUS update; the byte-count line reflects STATUS.md at capture time.)
```
PS> python scripts/verify_branch.py
==================================================================
VERIFY_BRANCH SELF-CHECK - repo: C:\Users\fcuto_qe9639w\clauseproof\clauseproof
==================================================================
[PASS] branch is not main - feat/e2e-vl-pipeline
[PASS] forbidden paths not tracked/staged - 14 tracked, 0 staged path(s) clean
[PASS] data/*.json parse cleanly - 1 file(s) checked
[PASS] manifest required keys - 7 case(s) checked
[PASS] STATUS.md exists and non-empty - 4729 byte(s)
[PASS] unittest discover - Ran 54 tests in 0.028s | OK
------------------------------------------------------------------
RESULT: PASS - 6 check(s) passed, 0 warning(s)
```

## Open items / blockers
None.