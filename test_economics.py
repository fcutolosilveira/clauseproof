"""Unit tests for the transparent unit economics module (stdlib unittest only)."""

import unittest

from economics import DEFAULTS, MEASURED_MAX_TOTAL_TOKENS, compute_unit_economics


class TestUnitEconomics(unittest.TestCase):
    def test_defaults_and_inference_cost(self):
        economics = compute_unit_economics()
        # 3 docs x (2500 x 0.30 + 150 x 0.90) / 1e6 = 3 x 0.000885 = 0.002655
        self.assertAlmostEqual(economics["inference_cost_per_draw_usd"],
                               0.002655, places=6)
        for key in ("monthly_inference_cost_usd", "monthly_revenue_usd",
                    "gross_margin_usd", "gross_margin_pct",
                    "analyst_hours_saved", "estimated_labor_savings_usd",
                    "customer_net_roi_multiple", "break_even_draws",
                    "provenance_tags"):
            self.assertIn(key, economics)

    def test_monthly_math_identity(self):
        economics = compute_unit_economics()
        self.assertAlmostEqual(economics["monthly_inference_cost_usd"],
                               0.27, places=2)
        self.assertAlmostEqual(economics["monthly_revenue_usd"], 599.00,
                               places=2)
        self.assertAlmostEqual(economics["gross_margin_usd"], 598.73,
                               places=2)
        self.assertTrue(0.0 < economics["gross_margin_pct"] <= 1.0)
        self.assertAlmostEqual(economics["customer_net_roi_multiple"], 1.5025,
                               places=4)

    def test_zero_draws_edge_case(self):
        economics = compute_unit_economics({"monthly_draws": 0})
        self.assertEqual(economics["monthly_inference_cost_usd"], 0.0)
        self.assertEqual(economics["monthly_revenue_usd"], 199.0)
        self.assertEqual(economics["gross_margin_usd"], 199.0)
        self.assertEqual(economics["analyst_hours_saved"], 0.0)
        self.assertEqual(economics["estimated_labor_savings_usd"], 0.0)
        self.assertEqual(economics["customer_net_roi_multiple"], 0.0)
        self.assertEqual(economics["break_even_draws"], 40)

    def test_provenance_tags_present_and_binary(self):
        economics = compute_unit_economics()
        tags = economics["provenance_tags"]
        self.assertTrue(tags)
        for tag in tags.values():
            self.assertIn(tag, {"VERIFIED", "ASSUMED"})
        self.assertEqual(tags["nebius_pricing_usd_per_million"], "VERIFIED")
        self.assertEqual(tags["measured_total_tokens_per_verification"],
                         "VERIFIED")
        self.assertEqual(tags["tokens_in_per_doc"], "ASSUMED")

    def test_params_override_scale_outputs(self):
        economics = compute_unit_economics({"monthly_draws": 200})
        self.assertAlmostEqual(economics["analyst_hours_saved"], 40.0,
                               places=2)
        self.assertAlmostEqual(economics["estimated_labor_savings_usd"],
                               1800.0, places=2)

    def test_break_even_draws_and_never_break_even(self):
        economics = compute_unit_economics()
        self.assertEqual(economics["break_even_draws"], 40)
        never = compute_unit_economics({"analyst_hourly_usd": 10.0})
        self.assertIsNone(never["break_even_draws"])

    def test_measured_range_covers_assumed_tokens(self):
        assumed_total_per_doc = (DEFAULTS["tokens_in_per_doc"]
                                 + DEFAULTS["tokens_out_per_doc"])
        self.assertLessEqual(assumed_total_per_doc, MEASURED_MAX_TOTAL_TOKENS)

    def test_non_dict_params_rejected(self):
        with self.assertRaises(TypeError):
            compute_unit_economics("nope")  # type: ignore[arg-type]


if __name__ == "__main__":
    unittest.main()