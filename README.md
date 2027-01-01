# ClauseProof: Pre-Payment & Compliance Gate for Construction

ClauseProof is a **pre-payment and compliance gate for construction draws**:
before a subcontractor payment (a monthly "draw") is released, the platform
checks the three documents that matter - the **Pay Application**, the
**Lien Waiver**, and the **Certificate of Insurance (ACORD 25 / COI)** - with
pure Python rules and holds the exact dollar amount at risk until every
deficiency is resolved.

Under the hood it is also a deterministic, privacy-first contract-verification
engine: local PII redaction, a vision-language (VL) extraction step on the
Nebius Token Factory, and a pure Python rule engine that computes
audit-grade verdicts - never LLM opinion.

## Try the construction gate without an API key

The demo app ships with 3 synthetic, zero-PII draw packages (regenerate with
`python scripts/make_construction_samples.py`):

- `pkg_clean_approve` -> `APPROVE_FOR_PAYMENT`
- `pkg_hold_deficiencies` (expired COI + lien waiver shortfall + retainage
  math mismatch) -> `HOLD_PAYMENT` ($81,500.00 held)
- `pkg_inconclusive_missing` (missing COI expiration + unreadable signature)
  -> `INCONCLUSIVE_MANUAL_REVIEW` ($81,000.00 held)

**Live demo (Streamlit Community Cloud):** https://hl3nrernqbscimcyyy8ahg.streamlit.app/

Run locally:

```powershell
pip install -r requirements.txt
streamlit run app.py    # open the "Construction Pay-App Gate" tab
```

Each run shows the 3-document check cards (Pay App / Lien Waiver / COI), the
gate banner, the exact dollar amount held at risk, reason codes, an
interactive unit-economics panel that tags every number `VERIFIED` vs
`ASSUMED`, and a downloadable SHA-256 audit summary of the gate decision.

## Why ClauseProof is different

Most "document AI" demos wrap a single prompt around an LLM and ask it for a
verdict. ClauseProof deliberately separates the pipeline into three auditable
layers:

1. **Local PII redaction** (`pii_redactor.py`, stdlib only): emails, phone
   numbers, CPF/CNPJ and SSN patterns are masked with `[EMAIL_REDACTED]`,
   `[PHONE_REDACTED]`, `[ID_REDACTED]` BEFORE any text leaves the machine.
2. **Vision-language extraction** (Nebius Token Factory,
   `nvidia/Nemotron-3.5-Super-VL`): the model only extracts structured JSON
   evidence under per-rule field contracts; it never decides the verdict.
3. **Deterministic Python verification** (`verifier.py`, stdlib only): rules
   are evaluated by code, returning only `COMPLIANT`, `NON_COMPLIANT`, or
   `INCONCLUSIVE`. Missing or unreadable evidence yields `INCONCLUSIVE` - the
   engine never guesses, and a definite failure (`FAIL`) always beats
   uncertainty.

That separation is what makes results replayable, auditable, and free from
"LLM opinion": the same evidence always produces the same verdict, and every
run ships an offline-verifiable SHA-256 audit bundle.

## Architecture

```
local PII redactor
      |
      v   (redacted text + image; raw PII never leaves the machine)
Nebius Token Factory / nvidia/Nemotron-3.5-Super-VL
      |   (structured JSON evidence only; never verdicts)
      v
deterministic verifier.py
      |   (pure Python rules -> COMPLIANT / NON_COMPLIANT / INCONCLUSIVE)
      v
SHA-256 offline audit bundle
          (verify_audit_bundle -> integrity + deterministic replay, no API key)
```

## Unit economics (transparent)

`economics.py` models the monthly draw-verification business and tags every
input `VERIFIED` or `ASSUMED` (`compute_unit_economics` returns a
`provenance_tags` map):

- VERIFIED: Nebius Token Factory published pricing for
  `nvidia/Nemotron-3.5-Super-VL` ($0.30/M input, $0.90/M output) and our
  measured smoke-test token range (1,347-3,596 total tokens per
  single-image verification, recorded verbatim in `STATUS.md`).
- ASSUMED (configurable): monthly_draws=100, docs_per_draw=3,
  tokens_in_per_doc=2,500, tokens_out_per_doc=150,
  manual_minutes_saved_per_clean_draw=12, analyst_hourly_usd=$45,
  price_per_draw_usd=$4, platform_fee_usd=$199.

With the defaults: inference cost ~$0.0027/draw, ~$599 monthly revenue,
~99.9% gross margin, ~20 analyst-hours saved/month (~$900), customer net ROI
~1.50x, break-even at ~40 draws/month. Interactive sliders live in the
"Construction Pay-App Gate" tab; the technical engine is `construction_rules.py`.

## Direct Nebius Token Factory integration

ClauseProof calls Nebius directly - no third-party router, no proxy:

```python
client = OpenAI(
    base_url="https://api.tokenfactory.nebius.com/v1/",
    api_key=os.environ["NEBIUS_API_KEY"],
)
client.chat.completions.create(
    model="nvidia/Nemotron-3.5-Super-VL",
    max_tokens=1500,
    temperature=0.0,
    extra_body={"chat_template_kwargs": {"enable_thinking": False}},
    ...
)
```

No strict JSON schema with `maxItems` is used (known loop risk); extraction is
defensive (string or list-of-parts content, markdown fences stripped, parse
failure -> `unclear_fields` -> deterministic `INCONCLUSIVE`).

## Verified evaluation results (honest)

- **Live prompt-contract ablation** (3 CC0/public-domain images,
  temperature 0.0, recorded verbatim in `STATUS.md`):
  - BEFORE prompt field contracts: **1/4** expectations met.
  - AFTER (current prompt contracts): **4/4** expectations met - `inv_02`
    pro-forma rejected, `dmg_01`/`dmg_02` damaged, and the as-is-waiver
    control correctly flipped to `COMPLIANT` via the rule parameter alone.
  - Measured on the recorded live runs: BEFORE latencies **1.80-3.33 s** with
    **1,249-3,432** total tokens per run; AFTER latencies **1.86-3.64 s** with
    **1,347-3,596** total tokens per run. One sample per case: treat this as a
    smoke result, not a statistical claim.
- **116 stdlib unit + adversarial tests** (zero API calls;
  `python -m unittest discover -s . -p "test_*.py"`): cross-document
  consistency, prompt-injection (in context AND inside model output),
  tamper-detection, tolerance boundaries, offline audit-bundle replay.
- Prompt-injection directives are flagged into `injection_flags` and can never
  override the deterministic verdict.

## Verified watermark-free dataset (`data/dataset_manifest.json`)

| Case | Source | License | Modality |
| --- | --- | --- | --- |
| inv_01 | Invoice 01 (Wikimedia Commons) | CC0 1.0 | text+scan |
| inv_02 | Performa invoice (Wikimedia Commons) | CC0 1.0 | text+scan |
| dmg_01 | Eden Mall water damage (Wikimedia Commons) | CC0 1.0 | clause+photo |
| dmg_02 | Superdome Roof Damage (FEMA) | US Federal Public Domain | clause+photo |
| hud_52580 | HUD-52580 Inspection Checklist (hud.gov) | US Federal Public Domain | form+checkbox |
| hud_90105a | HUD-90105-A Model Lease (hud.gov) | US Federal Public Domain | form+checkbox |
| hud_52641a | HUD-52641-A Tenancy Addendum (hud.gov) | US Federal Public Domain | form+checkbox |

All entries carry `license_status: VERIFIED` with per-case verification notes
in `data/dataset_manifest.json`.

## Limitations (honest)

- **Small live sample size:** the live ablation is 4 runs on 3 images at
  temperature 0.0 - a smoke result, not a statistical evaluation. Precision /
  recall over a 10-15 case adversarial dataset is open work (see
  `VALIDATION_CHECKLIST.md`).
- **Regex-only text PII redaction:** `pii_redactor.py` masks emails, phones,
  CPF/CNPJ and SSN patterns in text. Visual PII (faces, signatures,
  handwritten data inside images) is NOT redacted yet - future work before
  production use.
- **SHA-256 integrity only:** audit bundles are tamper-evident but not signed;
  Ed25519 signatures (matching the AI4 Gate quality bar, see
  `COMPETITIVE_NOTES.md`) are future work.
- **Pillow optional:** live samples are saved at original size when Pillow is
  not installed (the ~1280px cap applies only when it is).
- **Synthetic construction fixtures:** the 3 demo draw packages are synthetic
  zero-PII fixtures (deterministic, SHA-256-verified via
  `data/construction_demo_packages.json`); real field samples are pending
  expansion of the dataset.

## Run it locally

```powershell
# 1. Configure (NEBIUS_API_KEY is read from the environment; never commit .env)
copy .env.example .env      # then set NEBIUS_API_KEY=...
pip install -r requirements.txt

# 2. Demo UI: Tab 1 calls the live API; Tab 2 needs NO API key
#    Live demo: https://hl3nrernqbscimcyyy8ahg.streamlit.app/
streamlit run app.py

# 3. Offline verification without any API key
python scripts/make_sample_bundle.py
# writes data/sample_audit_bundle.json + data/sample_rule.json and verifies
# them offline (SHA-256 integrity + deterministic replay, NON_COMPLIANT);
# also available via Tab 2's "Load built-in example bundle" button.

# 4. Repo self-check gate (branch/PII/JSON/manifest/tests)
python scripts/verify_branch.py
```

CI runs the same stdlib tests and `py_compile app.py` on push and
pull_request (Python 3.12, `.github/workflows/ci.yml`).

## License

MIT - see the root `LICENSE` file.
