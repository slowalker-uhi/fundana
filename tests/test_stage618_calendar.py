"""Stage 6.18 F-118 / D-117B：节假日表覆盖度 + 到期义务缺口必须可复核。"""
import unittest
from datetime import date

from fundana import cn_calendar, coverage_policy, labels


class CalendarCoverageTest(unittest.TestCase):
    def test_2026_is_official(self):
        self.assertTrue(cn_calendar.is_official(date(2026, 6, 1)))
        self.assertFalse(cn_calendar.is_holiday(date(2026, 6, 1)))

    def test_unregistered_year_is_flagged_not_silently_assumed(self):
        cov = cn_calendar.coverage(start=date(2026, 12, 13), days=400)
        self.assertEqual(cov["status"], "warn")
        self.assertIn(2027, cov["missing_years"])
        self.assertEqual(cov["first_missing"], "2027-01-01")
        self.assertIsNotNone(cov["missing_days"])
        self.assertIn("2027", cov["detail"])
        # 未登记年份仍按工作日回退（不会漏跑），这条行为本身必须被写进状态里，
        # 而不是让调用方以为日历已经官方。
        self.assertTrue(cn_calendar.is_trading_day(date(2027, 1, 1)))

    def test_window_fully_covered_is_ok(self):
        cov = cn_calendar.coverage(start=date(2026, 3, 1), days=30)
        self.assertEqual(cov["status"], "ok")
        self.assertEqual(cov["missing_years"], [])
        self.assertIsNone(cov["first_missing"])


class DueAttainmentTest(unittest.TestCase):
    def _row(self, **kw):
        base = {"in_pool": 1, "due": 1, "nav_on_date": 0, "evidence_kind": "proven",
                "schedule_class": coverage_policy.DAILY, "expected_on_date": 1,
                "usable": 0, "overdue_candidate": 0, "overdue": 0, "verified": 0,
                "pool": "should_disclose", "pool_reason": "included",
                "excluded_reason": None, "obs": 10, "last_nav_date": "2026-12-10",
                "due_basis": "calendar", "weekly_stale": 0, "evidence_level": "x",
                "median_gap_td": 1, "median_gap_natural": 1, "share_le3_td": 1.0,
                "share_4_7_td": 0.0, "first_nav_date": "2024-01-01"}
        base.update(kw)
        return base

    def test_shortfall_is_reported_in_units(self):
        rows = [self._row(nav_on_date=1 if i < 96 else 0) for i in range(100)]
        out = coverage_policy.summarize(rows, "2026-12-11", "2026-12-11")
        att = out["due_attainment"]
        self.assertEqual(att["denominator"], 100)
        self.assertEqual(att["covered"], 96)
        self.assertEqual(att["needed"], 97)
        self.assertEqual(att["shortfall"], 1)
        self.assertFalse(att["pass"])
        self.assertFalse(out["qualified"])

    def test_passing_case_has_zero_shortfall(self):
        rows = [self._row(nav_on_date=1 if i < 97 else 0) for i in range(100)]
        out = coverage_policy.summarize(rows, "2026-12-11", "2026-12-11")
        self.assertEqual(out["due_attainment"]["shortfall"], 0)
        self.assertTrue(out["due_attainment"]["pass"])

    def test_obligation_mix_counts_pool_reasons(self):
        rows = [self._row(pool_reason="included"), self._row(pool_reason="grace_new_fund"),
                self._row(pool_reason="included")]
        out = coverage_policy.summarize(rows, "2026-12-11", "2026-12-11")
        self.assertEqual(out["due_obligation_mix"]["included"], 2)
        self.assertEqual(out["due_obligation_mix"]["grace_new_fund"], 1)

    def test_full_attainment_present(self):
        rows = [self._row() for _ in range(10)]
        out = coverage_policy.summarize(rows, "2026-12-11", "2026-12-11")
        self.assertEqual(out["full_attainment"]["denominator"], 10)
        self.assertEqual(out["full_attainment"]["threshold_pct"], 88.0)


class LabelTest(unittest.TestCase):
    def test_holdings_gate_layer_has_label(self):
        self.assertEqual(labels.LAYER_LABELS.get("L8H"), "持仓证据不足")


if __name__ == "__main__":
    unittest.main()
