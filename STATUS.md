# STATUS — feat/live-eval-runner

Branch: `feat/live-eval-runner` (branched from `feat/e2e-vl-pipeline` at `a47fb04`).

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

## Deterministic verification engine (branch feat/deterministic-verifier)

Commit `77137c6` — `feat: add deterministic verification engine`:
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

### Self-check gate (branch feat/deterministic-verifier) (exact)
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

## End-to-end VL pipeline (branch feat/e2e-vl-pipeline)

Commit `a47fb04` — `feat: add end-to-end VL verification pipeline`:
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

### Self-check gate (branch feat/e2e-vl-pipeline) (exact)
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

## Live evaluation runner (this branch)

This commit — `feat: add live evaluation runner`:
- `.gitignore` now ignores `data/samples/` so downloaded binary images stay local.
- `scripts/run_live_eval.py`: resolves direct image URLs for `inv_02`, `dmg_01`, `dmg_02`
  from `data/dataset_manifest.json` via the Wikimedia Commons API
  (`action=query&prop=imageinfo&iiprop=url`, User-Agent `ClauseProofEval/0.1 (hackathon evaluation)`),
  downloads them into `data/samples/` (reused when present; JPEG long side capped to ~1280px
  ONLY when Pillow is available - Pillow is NOT installed in this venv, so originals were
  saved as-is), then runs the end-to-end pipeline against 3 expected verdicts plus one
  as-is-waiver control. Downloads retry with exponential backoff (2/4/8s) on HTTP 429/5xx.
  Every printed line is scrubbed so the API key value and any sk- token can never appear.

### Live evaluation output (exact)
```
Pillow available: False (JPEG long side capped to 1280px only when available)
Querying https://commons.wikimedia.org/w/api.php for: ['File:Eden_Mall_water_damage.jpg', 'File:Performa_invoice.jpg', 'File:Superdome_Roof_Damage.jpg']
sample dmg_01: https://upload.wikimedia.org/wikipedia/commons/0/03/Eden_Mall_water_damage.jpg?utm_source=commons.wikimedia.org&utm_campaign=imageinfo&utm_content=original
  -> reused existing dmg_01.jpg
sample dmg_02: https://upload.wikimedia.org/wikipedia/commons/4/44/Superdome_Roof_Damage.jpg?utm_source=commons.wikimedia.org&utm_campaign=imageinfo&utm_content=original
  -> reused existing dmg_02.jpg
sample inv_02: https://upload.wikimedia.org/wikipedia/commons/f/f2/Performa_invoice.jpg?utm_source=commons.wikimedia.org&utm_campaign=imageinfo&utm_content=original
  -> downloaded 65527 bytes; saved as-is (Pillow cap not applied)
--- RUN 1/4: inv_02 [final-invoice-required] rule=final_invoice_required ---
expected: NON_COMPLIANT (PROFORMA_INVOICE_NOT_FINAL)
actual:   NON_COMPLIANT (verdict PASS, reason PASS)
reason_codes: ['LINE_ITEM_DESCRIPTION_UNREADABLE', 'PROFORMA_INVOICE_NOT_FINAL']
latency_s: 1.80 | usage: CompletionUsage(completion_tokens=20, prompt_tokens=1229, total_tokens=1249, completion_tokens_details=CompletionTokensDetails(accepted_prediction_tokens=None, audio_tokens=None, reasoning_tokens=0, rejected_prediction_tokens=None, text_tokens=None), prompt_tokens_details=PromptTokensDetails(audio_tokens=None, cache_write_tokens=None, cached_tokens=0, image_tokens=None, text_tokens=None, created_cache_tokens=0, multimodal_tokens={'image': 1122})) | parse_error: None
extracted_evidence: {"document_type": "PROFORMA INVOICE", "unclear_fields": []}
redaction_counts: {'email': 0, 'phone': 0, 'cpf': 0, 'cnpj': 0, 'ssn': 0}
--- RUN 2/4: dmg_01 [watertight-ceiling] rule=visual_condition_check ---
expected: NON_COMPLIANT (CONDITION_DAMAGED)
actual:   INCONCLUSIVE (verdict FAIL, reason FAIL)
reason_codes: ['UNKNOWN_OBSERVATION_STATUS']
latency_s: 3.33 | usage: CompletionUsage(completion_tokens=22, prompt_tokens=3410, total_tokens=3432, completion_tokens_details=CompletionTokensDetails(accepted_prediction_tokens=None, audio_tokens=None, reasoning_tokens=0, rejected_prediction_tokens=None, text_tokens=None), prompt_tokens_details=PromptTokensDetails(audio_tokens=None, cache_write_tokens=None, cached_tokens=0, image_tokens=None, text_tokens=None, created_cache_tokens=0, multimodal_tokens={'image': 3302})) | parse_error: None
extracted_evidence: {"observation_status": "non_compliant", "unclear_fields": []}
redaction_counts: {'email': 0, 'phone': 0, 'cpf': 0, 'cnpj': 0, 'ssn': 0}
--- RUN 3/4: dmg_02 [intact-roof] rule=visual_condition_check ---
expected: NON_COMPLIANT (CONDITION_DAMAGED)
actual:   INCONCLUSIVE (verdict FAIL, reason FAIL)
reason_codes: ['MISSING_REQUIRED_EVIDENCE']
latency_s: 2.99 | usage: CompletionUsage(completion_tokens=22, prompt_tokens=3171, total_tokens=3193, completion_tokens_details=CompletionTokensDetails(accepted_prediction_tokens=None, audio_tokens=None, reasoning_tokens=0, rejected_prediction_tokens=None, text_tokens=None), prompt_tokens_details=PromptTokensDetails(audio_tokens=None, cache_write_tokens=None, cached_tokens=0, image_tokens=None, text_tokens=None, created_cache_tokens=0, multimodal_tokens={'image': 3071})) | parse_error: None
extracted_evidence: {"observation_status": null, "unclear_fields": ["observation_status"]}
redaction_counts: {'email': 0, 'phone': 0, 'cpf': 0, 'cnpj': 0, 'ssn': 0}
--- RUN 4/4: dmg_01 [CONTROL-as-is-waiver] rule=visual_condition_check ---
expected: COMPLIANT (AS_IS_WAIVER_APPLIED)
actual:   INCONCLUSIVE (verdict FAIL, reason FAIL)
reason_codes: ['UNKNOWN_OBSERVATION_STATUS']
latency_s: 3.23 | usage: CompletionUsage(completion_tokens=22, prompt_tokens=3410, total_tokens=3432, completion_tokens_details=CompletionTokensDetails(accepted_prediction_tokens=None, audio_tokens=None, reasoning_tokens=0, rejected_prediction_tokens=None, text_tokens=None), prompt_tokens_details=PromptTokensDetails(audio_tokens=None, cache_write_tokens=None, cached_tokens=0, image_tokens=None, text_tokens=None, created_cache_tokens=0, multimodal_tokens={'image': 3302})) | parse_error: None
extracted_evidence: {"observation_status": "non_compliant", "unclear_fields": []}
redaction_counts: {'email': 0, 'phone': 0, 'cpf': 0, 'cnpj': 0, 'ssn': 0}
======================================================================
  inv_02 [final-invoice-required]: PASS
  dmg_01 [watertight-ceiling]: FAIL
  dmg_02 [intact-roof]: FAIL
  dmg_01 [CONTROL-as-is-waiver]: FAIL
TALLY: 1/4 expectations met
Done (report tool; always exits 0).
```

### Honest run notes (no failures hidden)
- Bring-up: the first attempt failed with `ModuleNotFoundError: pipeline` (the
  script ran with `scripts/` on sys.path instead of the repo root) and the second
  attempt hit a Wikimedia HTTP 429 rate limit on the third download; both fixed in
  the script (ROOT-anchored sys.path and cwd-independent paths; retry with 2/4/8s
  backoff on 429/5xx). The output above is the successful final run.
- RUN 1 (inv_02): PASS end-to-end - the model read the header and returned
  document_type "PROFORMA INVOICE"; the deterministic layer rejected it. Side note:
  reason_codes also contains LINE_ITEM_DESCRIPTION_UNREADABLE because the pipeline
  prompt only requests `required_evidence_fields` (document_type) and never asks
  for the conditional `line_items_have_descriptions` flag (see open items).
- RUN 2 (dmg_01): model returned observation_status "non_compliant" instead of the
  expected vocabulary (ok/damaged/unclear) -> UNKNOWN_OBSERVATION_STATUS ->
  INCONCLUSIVE. The prompt does not constrain value vocabulary yet (open item).
- RUN 3 (dmg_02): model honestly returned null for observation_status with
  unclear_fields populated -> MISSING_REQUIRED_EVIDENCE -> INCONCLUSIVE. The
  defensive INCONCLUSIVE path worked exactly as designed (no crash, no guess).
- RUN 4 (CONTROL, as_is=True): identical extraction to RUN 2 (temperature=0.0 with
  identical prompt/image -> identical model output); UNKNOWN_OBSERVATION_STATUS
  again -> INCONCLUSIVE -> FAIL.
- Overall: 1/4 expectations met. The plumbing (Commons fetch, base64 upload,
  parsing, deterministic verdicts, trace, secret scrubbing) works; the model-side
  evidence vocabulary needs prompt-level constraints.

### Self-check gate (branch feat/live-eval-runner) (exact)
(Captured before this STATUS update; the byte-count line reflects STATUS.md at capture time.)
```
PS> python scripts/verify_branch.py
==================================================================
VERIFY_BRANCH SELF-CHECK - repo: C:\Users\fcuto_qe9639w\clauseproof\clauseproof
==================================================================
[PASS] branch is not main - feat/live-eval-runner
[PASS] forbidden paths not tracked/staged - 16 tracked, 0 staged path(s) clean
[PASS] data/*.json parse cleanly - 1 file(s) checked
[PASS] manifest required keys - 7 case(s) checked
[PASS] STATUS.md exists and non-empty - 7302 byte(s)
[PASS] unittest discover - Ran 54 tests in 0.097s | OK
------------------------------------------------------------------
RESULT: PASS - 6 check(s) passed, 0 warning(s)
```

## Open items / blockers
- pipeline prompt does not enumerate allowed values per evidence field (e.g.
  observation_status should be constrained to ok/damaged/unclear); until then,
  vision cases can yield UNKNOWN_OBSERVATION_STATUS -> INCONCLUSIVE.
- pipeline prompt does not request conditional evidence fields such as
  `line_items_have_descriptions`, causing LINE_ITEM_DESCRIPTION_UNREADABLE.
- Pillow is not installed in the venv: samples were saved at original size (no
  1280px cap); install Pillow or rely on the documented as-is fallback.
- None of these are correctness bugs in the deterministic layer; they are
  model-output shaping improvements for a future commit.