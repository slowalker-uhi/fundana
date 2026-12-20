# -*- coding: utf-8 -*-
"""Stage 6.34 回归：分红去重、成本口径统一、日期诊断完整、备份有界轮换。"""
from __future__ import annotations

import json
import sqlite3
import unittest

from fundana.api import insights
from fundana.fees import holding, model
from fundana.metrics import totalreturn as tr
from fundana.publish import builder, gate
from fundana.validate import cross


class DividendDedupeTest(unittest.TestCase):
    def _conn(self, rows):
        conn = sqlite3.connect(":memory:")
        conn.row_factory = sqlite3.Row
        conn.execute(
            "CREATE TABLE fund_nav_daily(fcode TEXT, nav_date TEXT, unit_nav REAL,"
            " acc_nav REAL, growth_pct REAL)")
        conn.execute(
            "CREATE TABLE fund_corporate_action(event_id TEXT, fcode TEXT, event_type TEXT,"
            " ex_date TEXT, cash_per_unit REAL, split_factor REAL, verification_status TEXT)")
        conn.execute("INSERT INTO fund_nav_daily VALUES('X','2026-07-06',1.0531,1.1481,0.03)")
        conn.execute("INSERT INTO fund_nav_daily VALUES('X','2026-07-07',1.0252,1.1482,0.01)")
        conn.executemany(
            "INSERT INTO fund_corporate_action VALUES(?,?,?,?,?,?,?)", rows)
        conn.commit()
        return conn

    def test_same_amount_from_two_sources_is_counted_once(self):
        conn = self._conn([
            ("e1", "X", "dividend", "2026-07-07", 0.028, 1.0, "VENDOR_DECLARED"),
            ("e2", "X", "dividend", "2026-07-07", 0.028, 1.0, "VENDOR_CONSISTENT"),
        ])
        meta: dict[str, int] = {}
        ev = tr.load_events(conn, "X", "2026-07-01", "2026-07-31", meta=meta)
        self.assertAlmostEqual(ev["2026-07-07"][0], 0.028, places=6)
        self.assertEqual(meta.get("deduped_dividend_sources"), 1)
        conn.close()

    def test_distinct_amounts_same_day_still_add(self):
        conn = self._conn([
            ("e1", "X", "dividend", "2026-07-07", 0.01, 1.0, "VENDOR_DECLARED"),
            ("e2", "X", "dividend", "2026-07-07", 0.02, 1.0, "VENDOR_CONSISTENT"),
        ])
        ev = tr.load_events(conn, "X", "2026-07-01", "2026-07-31")
        self.assertAlmostEqual(ev["2026-07-07"][0], 0.03, places=6)
        conn.close()


class CostConsistencyTest(unittest.TestCase):
    def test_unbounded_fixed_purchase_tier_not_assumed(self):
        tiers = [model.Tier(tier_no=1, amount_lo_cny=None, amount_hi_cny=None,
                            rate_pct=None, discount_pct=None, fixed_cny=1000.0)]
        self.assertIsNone(model.pick_purchase(tiers, 10000.0))
        bounded = [model.Tier(tier_no=1, amount_lo_cny=0.0, amount_hi_cny=1000000.0,
                              rate_pct=0.8, discount_pct=0.4, fixed_cny=None)]
        got = model.pick_purchase(bounded, 10000.0)
        self.assertEqual(got.discount_pct, 0.4)

    def test_compare_cost_uses_same_purchase_fee_as_engine(self):
        profile = {"recurring_fee_pct": 0.63, "max_sub_fee_pct": 0.8,
                   "has_discount": 1}
        prof = insights._cost_profile(profile, None, 0.4)
        self.assertAlmostEqual(prof["365"]["total_pct"], 1.03, places=4)
        # 无申购费档且无挂牌价 → 成本未知，不按 0 或一折估算
        missing = {"recurring_fee_pct": 0.9, "max_sub_fee_pct": None,
                   "has_discount": 0}
        self.assertIsNone(insights._cost_profile(missing, None, None))

    def test_builder_cost_reads_snapshot_purchase_fee(self):
        row = {"recurring_fee_pct": 0.63, "max_sub_fee_pct": 0.8,
               "has_discount": 1, "purchase_fee_pct": 0.4}
        self.assertAlmostEqual(builder._cost(row, 365), 1.03, places=4)
        row_missing = {"recurring_fee_pct": 0.9, "max_sub_fee_pct": None,
                       "has_discount": 0, "purchase_fee_pct": None}
        self.assertIsNone(builder._cost(row_missing, 365))


class CrossSummaryDiagnosticsTest(unittest.TestCase):
    def test_diagnostics_include_non_target_and_undetermined(self):
        conn = sqlite3.connect(":memory:")
        conn.row_factory = sqlite3.Row
        conn.execute(
            "CREATE TABLE validation_batch(batch_id TEXT, business_date TEXT,"
            " nav_as_of TEXT, kind TEXT, started_at TEXT, detail_json TEXT)")
        conn.execute(
            "CREATE TABLE nav_cross_check(business_date TEXT, batch_id TEXT, fcode TEXT,"
            " field TEXT, status TEXT, source_a TEXT, source_b TEXT, pair_kind TEXT,"
            " basis TEXT, date_class TEXT, date_a TEXT, date_b TEXT)")
        conn.execute(
            "INSERT INTO validation_batch VALUES('b1','2026-12-18','2026-12-18',"
            "'daily','2026-12-18T22:52:00',NULL)")
        rows = [
            ("unit_nav", "pass", "same_day"),
            ("unit_nav", "undetermined", "undetermined"),
            ("unit_nav", "non_target_date", "non_target_date"),
            ("unit_nav", "date_shift", "date_shift_suspected"),
            ("nav_date", "pass", "same_day"),
            ("nav_date", "soft_lag", "date_lag"),
        ]
        for field, status, dc in rows:
            conn.execute(
                "INSERT INTO nav_cross_check VALUES('2026-12-18','b1','X',?,?,"
                "'src_a','src_b','same_source','same_day',?,'2026-12-18','2026-12-18')",
                (field, status, dc))
        conn.commit()
        out = cross.summarize(conn, batch_id="b1")
        self.assertEqual(out["comparable"], 1)
        self.assertEqual(out["mismatch"], 0)
        self.assertEqual(out["date_issue"], 2)
        self.assertEqual(out["date_buckets"].get("undetermined"), 1)
        self.assertEqual(out["date_buckets"].get("non_target_date"), 1)
        self.assertEqual(out["date_buckets"].get("date_shift"), 1)
        conn.close()


class CoverageWordingTest(unittest.TestCase):
    def test_gate_reports_strict_due_not_ordinary_due(self):
        pol = {
            "policy_version": "coverage-policy-2026.12.1", "mode": "active_pilot",
            "target_date": "2026-12-18", "qualified": True,
            "verified_due_covered": 8351, "due_universe_size": 8429,
            "due_attainment": {"covered": 8351, "denominator": 8429},
            "due_strict": {"covered": 8351, "denominator": 8486,
                           "threshold_pct": 97.0},
            "exact_date_coverage": {"num": 8455, "den": 8770, "pct": 96.4082},
            "legacy_coverage_90": {"pct": 96.4082},
        }
        ctx = {"pools_json": json.dumps({"coverage_policy": pol}),
               "effective_basis": "due_strict"}
        chk = gate.coverage_policy_check(ctx)
        self.assertEqual(chk["status"], "pass")
        self.assertIn("严格到期 8351/8486 = 98.41%", chk["detail"])
        self.assertIn("普通到期 8351/8429（仅对照）", chk["detail"])


if __name__ == "__main__":
    unittest.main()
