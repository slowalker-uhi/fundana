"""Stage 6.28 regression: unstable acc model rejection, forward parity, changes helper."""
from __future__ import annotations

import unittest

from fundana import forward
from fundana.metrics import window

R = window.NavRow


class UnstableDistributionModelTest(unittest.TestCase):
    def test_frequent_pseudo_distribution_rejects_model_and_uses_growth(self):
        rows = []
        unit, acc = 1.0, 2.0
        for i in range(30):
            # acc 每步多漂 0.0016，模拟 LOF 特殊复权序列；growth 为两位百分比。
            rows.append(R(f"2026-01-{i+1:02d}", unit, acc, 0.05))
            unit += 0.001
            acc += 0.0026
        w = window.build_window(rows, 365, rows[-1].nav_date, 7, None)
        rets, basis, _ = window.resolve_returns(w, w.anchor_row, {}, precision=True)
        self.assertTrue(w.distribution_model_rejected)
        self.assertEqual(basis, "daily_growth_pct")
        self.assertAlmostEqual(rets[-1], 0.0005, places=12)

    def test_single_real_dividend_still_uses_precise_path(self):
        rows = [R("2026-01-01", 1.0, 1.2, None), R("2026-01-02", 1.0, 1.2, 0.0),
                R("2026-01-03", 0.99, 1.21, 0.0)]
        w = window.build_window(rows, 365, rows[-1].nav_date, 7, None)
        rets, basis, _ = window.resolve_returns(w, w.anchor_row, {}, precision=True)
        self.assertEqual(basis, "unit_nav_total_return")
        self.assertFalse(w.distribution_model_rejected)
        self.assertEqual(w.distribution_inferred_rows, 1)
        self.assertAlmostEqual(rets[-1], 0.01 / 1.0, places=12)


class ForwardParityTest(unittest.TestCase):
    def test_forward_chain_equals_precise_window(self):
        rows = [{"nav_date": "2026-03-27", "unit_nav": 1.0614, "acc_nav": 1.1964, "growth_pct": 0.04},
                {"nav_date": "2026-03-30", "unit_nav": 1.0523, "acc_nav": 1.1973, "growth_pct": 0.08}]
        total, mdd, gap = forward._chain(rows, {})
        self.assertAlmostEqual(total, (1.1973 - 1.1964) / 1.0614 * 100, places=9)
        self.assertGreater(total, 0)
        self.assertEqual(gap, 3)
        self.assertAlmostEqual(mdd, 0.0, places=12)


if __name__ == "__main__":
    unittest.main()
