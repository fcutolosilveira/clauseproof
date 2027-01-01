"""Transparent unit economics for the ClauseProof construction pay-app gate.

Pure stdlib module modeling a General Contractor's monthly draw-verification
economics. Every number is traceable to either a VERIFIED source or an
ASSUMED, configurable input with documented conservative defaults:

VERIFIED inputs (fixed in this module):
- Nebius Token Factory published pricing for nvidia/Nemotron-3.5-Super-VL:
  $0.30 per million input tokens, $0.90 per million output tokens.
- ClauseProof's measured live smoke-test range: 1,347-3,596 total tokens per
  single-image verification (recorded verbatim in STATUS.md).

ASSUMED inputs (configurable via params, documented defaults):
- monthly_draws=100, docs_per_draw=3, tokens_in_per_doc=2500,
  tokens_out_per_doc=150, manual_minutes_saved_per_clean_draw=12,
  analyst_hourly_usd=45.0, price_per_draw_usd=4.0, platform_fee_usd=199.0.
"""

from __future__ import annotations

import math

NEBIUS_INPUT_USD_PER_MILLION = 0.30   # VERIFIED: Token Factory published price
NEBIUS_OUTPUT_USD_PER_MILLION = 0.90  # VERIFIED: Token Factory published price
MEASURED_MIN_TOTAL_TOKENS = 1347      # VERIFIED: live smoke-test runs
MEASURED_MAX_TOTAL_TOKENS = 3596      # VERIFIED: live smoke-test runs

DEFAULTS = {
    "monthly_draws": 100,
    "docs_per_draw": 3,
    "tokens_in_per_doc": 2500,
    "tokens_out_per_doc": 150,
    "manual_minutes_saved_per_clean_draw": 12,
    "analyst_hourly_usd": 45.0,
    "price_per_draw_usd": 4.0,
    "platform_fee_usd": 199.0,
}

PROVENANCE_TAGS = {
    "nebius_pricing_usd_per_million": "VERIFIED",
    "measured_total_tokens_per_verification": "VERIFIED",
    "monthly_draws": "ASSUMED",
    "docs_per_draw": "ASSUMED",
    "tokens_in_per_doc": "ASSUMED",
    "tokens_out_per_doc": "ASSUMED",
    "manual_minutes_saved_per_clean_draw": "ASSUMED",
    "analyst_hourly_usd": "ASSUMED",
    "price_per_draw_usd": "ASSUMED",
    "platform_fee_usd": "ASSUMED",
    "inference_cost_per_draw_usd": "ASSUMED",
    "monthly_inference_cost_usd": "ASSUMED",
    "monthly_revenue_usd": "ASSUMED",
    "gross_margin_usd": "ASSUMED",
    "gross_margin_pct": "ASSUMED",
    "analyst_hours_saved": "ASSUMED",
    "estimated_labor_savings_usd": "ASSUMED",
    "customer_net_roi_multiple": "ASSUMED",
    "break_even_draws": "ASSUMED",
}


def compute_unit_economics(params: dict | None = None) -> dict:
    """Compute the monthly draw-verification economics; see module docstring."""
    if params is not None and not isinstance(params, dict):
        raise TypeError(f"params must be a dict or None, got {type(params).__name__}")

    config = dict(DEFAULTS)
    if params:
        config.update(params)

    per_doc_cost = (
        config["tokens_in_per_doc"] / 1_000_000 * NEBIUS_INPUT_USD_PER_MILLION
        + config["tokens_out_per_doc"] / 1_000_000 * NEBIUS_OUTPUT_USD_PER_MILLION)
    inference_per_draw = round(per_doc_cost * config["docs_per_draw"], 6)
    monthly_inference = round(inference_per_draw * config["monthly_draws"], 2)
    monthly_revenue = round(config["monthly_draws"] * config["price_per_draw_usd"]
                            + config["platform_fee_usd"], 2)
    gross_margin = round(monthly_revenue - monthly_inference, 2)
    gross_margin_pct = (round(gross_margin / monthly_revenue, 4)
                        if monthly_revenue > 0 else 0.0)
    hours_saved = round(config["monthly_draws"]
                        * config["manual_minutes_saved_per_clean_draw"] / 60.0, 2)
    labor_savings = round(hours_saved * config["analyst_hourly_usd"], 2)
    roi = (round(labor_savings / monthly_revenue, 4)
           if monthly_revenue > 0 else 0.0)

    net_savings_per_draw = (
        config["analyst_hourly_usd"]
        * (config["manual_minutes_saved_per_clean_draw"] / 60.0)
        - config["price_per_draw_usd"])
    if net_savings_per_draw > 0:
        break_even = int(math.ceil(
            config["platform_fee_usd"] / net_savings_per_draw - 1e-9))
    else:
        break_even = None

    return {
        "inference_cost_per_draw_usd": inference_per_draw,
        "monthly_inference_cost_usd": monthly_inference,
        "monthly_revenue_usd": monthly_revenue,
        "gross_margin_usd": gross_margin,
        "gross_margin_pct": gross_margin_pct,
        "analyst_hours_saved": hours_saved,
        "estimated_labor_savings_usd": labor_savings,
        "customer_net_roi_multiple": roi,
        "break_even_draws": break_even,
        "provenance_tags": dict(PROVENANCE_TAGS),
        "verified_inputs": {
            "nebius_pricing_usd_per_million": {
                "input": NEBIUS_INPUT_USD_PER_MILLION,
                "output": NEBIUS_OUTPUT_USD_PER_MILLION,
            },
            "measured_total_tokens_per_single_image_verification": {
                "min": MEASURED_MIN_TOTAL_TOKENS,
                "max": MEASURED_MAX_TOTAL_TOKENS,
            },
            "source": ("Nebius Token Factory published pricing; ClauseProof "
                       "live smoke test (recorded verbatim in STATUS.md)"),
        },
        "params_used": config,
        "assumption_notes": [
            ("Per-doc token assumption (2,500 in + 150 out = 2,650) stays "
             "under the VERIFIED measured max total of 3,596 tokens for a "
             "single-image verification."),
            ("analyst_hours_saved treats every draw as clean (upper bound on "
             "labor savings); no measured clean-draw rate exists yet."),
            ("customer_net_roi_multiple = estimated labor savings divided by "
             "the customer's monthly cost (per-draw price x draws + platform "
             "fee)."),
            ("break_even_draws = monthly draws at which labor savings first "
             "cover the customer's monthly cost; None when per-draw labor "
             "savings never exceed the per-draw price."),
        ],
    }