"""Stage 6.18 F-118 / D-117B：节假日表覆盖度 + 到期义务缺口必须可复核。"""
import unittest
from datetime import date

from fundana import cn_calendar, coverage_policy, labels, ops_health


class CalendarCoverageTest(unittest.TestCase):
    def test_2026_is_official(self):
        self.assertTrue(cn_calendar.is_official(date(2026, 6, 1)))
        self.assertFalse(cn_calendar.is_holiday(date(2026, 6, 1)))

    def test_unregistered_year_is_flagged_not_silently_assumed(self):
        cov = cn_calendar.coverage(start=date(2026, 12, 13), days=400)
        self.assertEqual(cov["status"], "warn")
        self.assertIn(2027, cov["derived_years"])
        self.assertIn(2028, cov["missing_years"])
        self.assertEqual(cov["first_missing"], "2028-01-01")
        self.assertIsNotNone(cov["missing_days"])
        self.assertIn("2028", cov["detail"])
        # 完全未登记年份按工作日近似（只为调度不漏跑）
        self.assertTrue(cn_calendar.is_trading_day(date(2028, 1, 3)))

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


class CalendarUnknownBlocksTest(unittest.TestCase):
    """D-123（Stage 6.19）：日历未知即阻断，不得用"工作日=交易日"的回退规则放行。"""

    def _rows(self, n=100, covered=97):
        return [{"in_pool": 1, "due": 1, "nav_on_date": 1 if i < covered else 0,
                 "evidence_kind": "proven", "schedule_class": coverage_policy.DAILY,
                 "expected_on_date": 1, "usable": 1, "overdue_candidate": 0,
                 "overdue": 0, "verified": 1, "pool": "should_disclose",
                 "pool_reason": "included", "excluded_reason": None, "obs": 30,
                 "last_nav_date": "2026-12-10", "due_basis": "calendar",
                 "weekly_stale": 0, "evidence_level": "verified_disclosed",
                 "median_gap_td": 1, "median_gap_natural": 1, "share_le3_td": 1.0,
                 "share_4_7_td": 0.0, "first_nav_date": "2024-01-01"}
                for i in range(n)]

    def test_calendar_state_official(self):
        st = coverage_policy.calendar_state("2026-12-11")
        self.assertTrue(st["official"])
        self.assertEqual(st["state"], "official")

    def test_calendar_state_unknown_for_unregistered_year(self):
        st = coverage_policy.calendar_state("2028-03-01")
        self.assertFalse(st["official"])
        self.assertEqual(st["state"], "unknown")
        self.assertIn("2028", st["reason"])

    def test_unknown_year_blocks_even_when_coverage_passes(self):
        out = coverage_policy.summarize(self._rows(covered=100), "2028-03-01", "2028-03-01")
        self.assertTrue(out["due_attainment"]["pass"])
        self.assertIn(coverage_policy.BLOCK_CALENDAR_UNKNOWN, out["blocked_by"])
        self.assertFalse(out["qualified"])
        self.assertEqual(out["calendar"]["state"], "unknown")

    def test_official_year_does_not_block(self):
        out = coverage_policy.summarize(self._rows(covered=100), "2026-12-11", "2026-12-11")
        self.assertNotIn(coverage_policy.BLOCK_CALENDAR_UNKNOWN, out["blocked_by"])
        self.assertEqual(out["calendar"]["state"], "official")

    def test_caller_reported_unknown_blocks(self):
        out = coverage_policy.summarize(self._rows(covered=100), "2026-12-11", "2026-12-11",
                                        calendar_official=False)
        self.assertIn(coverage_policy.BLOCK_CALENDAR_UNKNOWN, out["blocked_by"])


class StrictObligationSemanticsTest(unittest.TestCase):
    """D-122（Stage 6.19）：宽限期未到期不得当已到期。"""

    def _row(self, **kw):
        base = {"in_pool": 1, "due": 1, "nav_on_date": 1, "evidence_kind": "proven",
                "schedule_class": coverage_policy.DAILY, "expected_on_date": 1,
                "usable": 1, "overdue_candidate": 0, "overdue": 0, "verified": 1,
                "pool": "should_disclose", "pool_reason": "included",
                "excluded_reason": None, "obs": 30, "last_nav_date": "2026-12-10",
                "due_basis": "calendar", "weekly_stale": 0,
                "evidence_level": "verified_disclosed", "median_gap_td": 1,
                "median_gap_natural": 1, "share_le3_td": 1.0, "share_4_7_td": 0.0,
                "first_nav_date": "2024-01-01"}
        base.update(kw)
        return base

    def test_grace_pending_is_not_in_strict_denominator(self):
        rows = [self._row() for _ in range(100)]
        rows += [self._row(due=0, nav_on_date=0, expected_on_date=0, usable=0,
                           verified=0, pool="pending", pool_reason="grace_new_fund",
                           due_basis="not_due_calendar", evidence_level="lifecycle_pending",
                           obs=0, last_nav_date=None, first_nav_date=None)
                 for _ in range(5)]
        out = coverage_policy.summarize(rows, "2026-12-11", "2026-12-11")
        self.assertEqual(out["due_strict"]["denominator"], 100)
        self.assertEqual(out["grace_not_due"]["count"], 5)
        self.assertTrue(out["due_strict"]["pass"])
        self.assertNotIn(coverage_policy.BLOCK_DUE_STRICT, out["blocked_by"])

    def test_unknown_lifecycle_stays_in_strict_denominator(self):
        rows = [self._row() for _ in range(100)]
        rows += [self._row(due=0, nav_on_date=0, expected_on_date=0, usable=0,
                           verified=0, pool="unknown", pool_reason="unknown_lifecycle",
                           due_basis="not_due_calendar", evidence_level="unknown_schedule",
                           obs=0, last_nav_date=None, first_nav_date=None)
                 for _ in range(4)]
        out = coverage_policy.summarize(rows, "2026-12-11", "2026-12-11")
        self.assertEqual(out["due_strict"]["denominator"], 104)
        self.assertEqual(out["due_strict"]["covered"], 100)
        self.assertEqual(out["grace_not_due"]["count"], 0)
        self.assertFalse(out["due_strict"]["pass"])

    def test_strict_reasons_do_not_include_grace(self):
        self.assertNotIn("grace_new_fund", coverage_policy.STRICT_REASONS)
        self.assertIn("unknown_lifecycle", coverage_policy.STRICT_REASONS)


class LabelTest(unittest.TestCase):
    def test_holdings_gate_layer_has_label(self):
        self.assertEqual(labels.LAYER_LABELS.get("L8H"), "持仓证据不足")


class DerivedCalendar2027Test(unittest.TestCase):
    """2027 无交易所官方通知时，使用国务院放假通知 + 周末休市规则推导（state=derived）。"""

    def test_2027_source_is_derived_not_official(self):
        self.assertEqual(cn_calendar.calendar_source(date(2027, 1, 4)), "derived")
        self.assertFalse(cn_calendar.is_official(date(2027, 1, 4)))
        self.assertTrue(cn_calendar.is_known(date(2027, 1, 4)))
        self.assertEqual(cn_calendar.trading_day_state(date(2027, 1, 4)), cn_calendar.TRADING)
        self.assertEqual(cn_calendar.trading_day_state(date(2027, 1, 1)), cn_calendar.CLOSED)

    def test_2027_holiday_and_weekend_rules(self):
        closed = ["2027-01-01", "2027-02-05", "2027-02-08", "2027-02-12",
                  "2027-04-05", "2027-05-03", "2027-05-05", "2027-06-09",
                  "2027-09-15", "2027-10-01", "2027-10-07"]
        for s in closed:
            self.assertEqual(cn_calendar.trading_day_state(date.fromisoformat(s)),
                             cn_calendar.CLOSED, s)
        # 调休上班的周末仍不开市（周末休市规则）
        for s in ["2027-01-31", "2027-02-14", "2027-05-08", "2027-09-26", "2027-10-09"]:
            self.assertEqual(cn_calendar.trading_day_state(date.fromisoformat(s)),
                             cn_calendar.CLOSED, s)
        for s in ["2027-01-04", "2027-02-15", "2027-05-06", "2027-10-08", "2027-12-31"]:
            self.assertEqual(cn_calendar.trading_day_state(date.fromisoformat(s)),
                             cn_calendar.TRADING, s)

    def test_coverage_accepts_2027_derived_and_2028_unknown(self):
        cov = cn_calendar.coverage(start=date(2026, 12, 23), days=370)
        self.assertEqual(cov["status"], "ok")
        self.assertIn(2027, cov["derived_years"])
        self.assertNotIn(2027, cov["missing_years"])
        cov2 = cn_calendar.coverage(start=date(2026, 12, 23), days=400)
        self.assertEqual(cov2["missing_years"], [2028])
        self.assertEqual(cov2["first_missing"], "2028-01-01")

    def test_calendar_state_derived_usable(self):
        st = coverage_policy.calendar_state("2027-01-04")
        self.assertFalse(st["official"])
        self.assertTrue(st["usable"])
        self.assertEqual(st["state"], "derived")
        self.assertIsNone(st["code"])
        self.assertIn("国务院", st["detail"])
        out = coverage_policy.summarize(CalendarUnknownBlocksTest()._rows(100),
                                        "2027-01-04", "2027-01-04")
        self.assertNotIn(coverage_policy.BLOCK_CALENDAR_UNKNOWN, out["blocked_by"])
        self.assertEqual(out["calendar"]["state"], "derived")

    def test_expected_business_day_uses_derived(self):
        exp = ops_health._expected_business_day(date(2027, 1, 5))
        self.assertEqual(exp["state"], "derived")
        self.assertEqual(exp["date"], date(2027, 1, 4))
        self.assertIsNone(exp["code"])


if __name__ == "__main__":
    unittest.main()
