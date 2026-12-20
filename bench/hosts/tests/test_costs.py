"""List-price estimates use measured clocks and model metadata, never account credentials."""

import unittest

from constants import RATE_DATE
from costs import charge, totals


def quote(name, **changes):
    """Construct one metered task without reading a live plan."""
    row = dict(
        provider=name,
        usage_complete=True,
        model_version="gemini-3.6-flash",
        input=1000,
        output=100,
        cached=500,
        cloud_ms=60001,
        active_ms=1100,
        cleanup_failed=False,
    )
    return charge(dict(row, **changes), RATE_DATE)


class CostTest(unittest.TestCase):
    """Pin each rounding rule, unknown tariffs and spend denominators."""

    def test_per_minute_minimum_and_roundup(self):
        self.assertEqual(quote("browser-use", cloud_ms=1)["hosting"], 0.001)
        self.assertEqual(quote("browser-use")["hosting"], 0.002)

    def test_missing_egress_is_not_free(self):
        bill = quote("browser-use")
        self.assertIsNone(bill["total"])
        self.assertGreater(bill["subtotal"], bill["hosting"])

    def test_per_second_steel(self):
        self.assertEqual(quote("steel")["bill_ms"], 61000)

    def test_browserbase_milliseconds(self):
        self.assertEqual(quote("browserbase")["bill_ms"], 60001)

    def test_kernel_active_headful_memory(self):
        self.assertEqual(quote("kernel")["hosting"], round(2 * 8 * 0.0000166667, 9))

    def test_cached_input_is_not_double_charged(self):
        self.assertEqual(quote("oya")["model"], 0.0007875)

    def test_no_imputed_prices_for_other_models(self):
        self.assertIsNone(quote("oya", model_version="unpriced")["total"])

    def test_lost_release_is_partial(self):
        self.assertIsNone(quote("oya", cleanup_failed=True)["hosting"])

    def test_anchor_adds_its_session_fee_to_hosting_on_a_one_minute_step(self):
        self.assertEqual(quote("anchor", cloud_ms=1)["hosting"], 0.010833333)
        bill = quote("anchor")
        self.assertEqual((bill["bill_ms"], bill["hosting"], bill["feature"]), (120000, 0.011666667, 0))

    def test_anchor_proxyless_egress_is_not_free(self):
        bill = quote("anchor")
        self.assertIsNone(bill["egress"])
        self.assertIsNone(bill["total"])
        self.assertGreater(bill["subtotal"], bill["hosting"])

    def test_anchor_fee_is_not_imputed_on_a_lost_release(self):
        self.assertIsNone(quote("anchor", cleanup_failed=True)["hosting"])

    def test_failed_attempt_cost_in_success_denominator(self):
        row = {"usd": quote("steel")}
        self.assertEqual(totals([row, row], 1)["hosting"], 2 * row["usd"]["hosting"])
        self.assertIsNone(totals([row], 0)["total"])
