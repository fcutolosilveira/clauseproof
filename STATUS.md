# STATUS — feat/eval-dataset-manifest

Branch: `feat/eval-dataset-manifest` (created from `main` at `ae60458`).

## Summary of changes
- Added `data/dataset_manifest.json` with 7 evaluation cases, all `license_status: VERIFIED`:
  - `inv_01` (Invoice 01), `inv_02` (Performa invoice) — CC0 1.0, Wikimedia Commons, `text+scan`.
  - `dmg_01` (Eden Mall water damage) — CC0 1.0, Wikimedia Commons; `dmg_02` (Superdome Roof Damage) — US Federal Public Domain / FEMA; both `clause+photo`.
  - `hud_52580`, `hud_90105a`, `hud_52641a` — US Federal Public Domain, hud.gov; all `form+checkbox`.
- Every case declares `id`, `name`, `source_url`, `license`, `license_status`, `modality`, `pii_risk`, `target_rule`, and `expected_verdicts` with the conditions for `COMPLIANT` / `NON_COMPLIANT` / `INCONCLUSIVE`, plus a `verification_note` recording how each license was checked on 2026-12-31.
- PII handling: scan/photo cases declare `pii_risk` and require local `pii_redactor.redact_text` before external VL calls. `.env`, `.venv/` and `test.png` were not read or modified.

## Validation command outputs (exact)

### JSON syntax and case count
```
PS> python -c "import pathlib; ..."   # BOM check
BOM: False

PS> python -m json.tool data/dataset_manifest.json > $null
json.tool exit code: 0

PS> python -c "import json; print(len(json.load(open('data/dataset_manifest.json', encoding='utf-8'))))"
7
```

### Unit tests
```
PS> python -m unittest test_pii_redactor.py
..............
----------------------------------------------------------------------
Ran 14 tests in 0.001s

OK
```

## Open items / blockers
None. Manifest is syntactically valid with 7 cases; PII redaction suite passes.