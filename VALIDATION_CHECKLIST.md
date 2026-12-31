# ClauseProof - Validation Checklist

Use this checklist as the auditable quality gate before building features and before final submission.
Status tags: `VERIFIED` (measured/confirmed) | `ASSUMED` (hypothesis pending test).

## 1. Repo & Hackathon Rules Hygiene
- [ ] `VERIFIED`: Public repo with OSI license (`LICENSE`) at root and English `README.md`.
- [ ] `VERIFIED`: `.env`, `.venv/`, and local copyrighted test images (`test.png`) excluded from Git.
- [ ] `ASSUMED`: Direct runtime calls to Nebius Token Factory API (no third-party router).
- [ ] `ASSUMED`: Public hosted demo accessible in incognito mode (no login required) through Apr 9, 2027.
- [ ] `ASSUMED`: Public YouTube demo video under 3 minutes, English audio, no copyrighted music or logos.

## 2. Model Smoke Test (`nvidia/Nemotron-3.5-Super-VL`)
- [ ] `VERIFIED`: Returns readable structured JSON with `enable_thinking: False` and `reasoning_tokens=0` (2.48s smoke test).
- [ ] `ASSUMED`: Full-page extraction completes without truncation at `max_tokens=1500`.
- [ ] `ASSUMED`: Defensive parsing handles `message.content` returned as either `str` or `list`.
- [ ] `ASSUMED`: Latency and token cost per verification logged cleanly; no strict-schema `maxItems` loops.

## 3. Grounded Evaluation Dataset
- [ ] `ASSUMED`: Collect 10-15 real, watermark-free public contract/clause + visual evidence cases.
- [ ] `ASSUMED`: Measure precision, recall, false positives, false negatives, and error slices (no cherry-picking).

## 4. Local Privacy / PII Redaction
- [ ] `ASSUMED`: Mask sensitive IDs (CPF/CNPJ/SSN), emails, addresses, and phone numbers locally before external VL calls.

## 5. Deterministic Verification Engine
- [ ] `ASSUMED`: Strict separation between VL evidence extraction and Python rule evaluation.
- [ ] `ASSUMED`: Output verdict is strictly `COMPLIANT`, `NON_COMPLIANT`, or `INCONCLUSIVE`, computed by deterministic code.

## 6. Anti-Wrapper Benchmark
- [ ] `ASSUMED`: Run identical cases against a raw chat prompt and log where deterministic auditing catches errors raw chat misses.

## 7. Unit Economics & Ethics
- [ ] `ASSUMED`: Estimate real cost per verification using Token Factory pricing and keep model free of ads, data selling, and negative externalities.
