# STATUS — feat/eval-dataset-manifest

Branch: `feat/eval-dataset-manifest` (created from `main` at `ae60458`; includes commit `0721e8f` plus this self-check-gate commit).

## Summary of changes
- Commit `0721e8f` — `feat: add verified public dataset manifest and status handoff`:
  - `data/dataset_manifest.json`: 7 evaluation cases, all `license_status: VERIFIED` (`inv_01`, `inv_02` — CC0 1.0 Wikimedia Commons, `text+scan`; `dmg_01` — CC0 1.0 Commons, `dmg_02` — US Federal Public Domain / FEMA, `clause+photo`; `hud_52580`, `hud_90105a`, `hud_52641a` — US Federal Public Domain hud.gov, `form+checkbox`), each with `target_rule` and `expected_verdicts` conditions (COMPLIANT / NON_COMPLIANT / INCONCLUSIVE).
- This commit — `feat: add deterministic self-check gate and cline rules`:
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

### Self-check gate (this commit)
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

## Open items / blockers
None.