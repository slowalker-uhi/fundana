# -*- coding: utf-8 -*-
"""Stage 6.36 回归：报价缺口上限、推断分红证据、重放费用语义、冻结/当前可购分离、策略契约成熟度。"""
from __future__ import annotations

import sqlite3
import unittest
from datetime import date

from fundana import strategy_evidence as se
from fundana.api import server as server_mod
from fundana.fees import model
from fundana.metrics import pit as metric_pit
from fundana.screen import pit as screen_pit

from tests.test_stage635 import _business_days, _modern_conn, _seed_fee


class QuoteEvidenceTest(unittest.TestCase):
    def _series_conn(self, days=270, gap=None, inferred_at=None):
        conn = _modern_conn()
        _seed_fee(conn)
        seq = _business_days(date(2026, 12, 18), days)
        for i, d in enumerate(seq):
            if gap and gap[0] <= i < gap[1]:
                continue
            unit = round(1.0 + 0.0002 * i, 4)
            acc = round(unit + (0.002 if inferred_at is not None and i >= inferred_at else 0.0), 4)
            conn.execute(
                "INSERT INTO fund_nav_daily VALUES('X',?,?,?,?,?)",
                (d.isoformat(), unit, acc, 0.02, "provider_dated"))
        conn.commit()
        return conn

    def test_quote_respects_production_gap_cap(self):
        conn = self._series_conn(days=270, gap=(120, 143))
        strict = model.quote(conn, "X", 10000, 365, formula_contract="fundana-risk-2026.12.6",
                             max_gap_days=14)
        self.assertIsNone(strict.nav_return_pct)
        self.assertIn("nav_return_window_unavailable", strict.reasons)
        loose = model.quote(conn, "X", 10000, 365, formula_contract="fundana-risk-2026.12.6")
        self.assertIsNotNone(loose.nav_return_pct)
        conn.close()

    def test_inferred_dividend_is_partial_not_confirmed(self):
        conn = self._series_conn(days=240, inferred_at=230)
        q = model.quote(conn, "X", 10000, 365, formula_contract="fundana-risk-2026.12.6")
        self.assertIsNotNone(q.nav_return_pct)
        self.assertEqual(q.nav_return_evidence, "partial")
        self.assertTrue(any(r.startswith("nav_return_distribution_inferred:")
                            for r in q.reasons))
        conn.close()


class ReplayCostSemanticsTest(unittest.TestCase):
    def _row(self, **overrides):
        row = {
            "fcode": "010053", "identity_status": "ok", "estab_date": "2020-01-01",
            "company_name": "测试", "family_id": "测试家族", "asset_scale_billion": 10.0,
            "share_scale_billion": 2.0, "recurring_fee_pct": 0.9,
            "purchase_fee_pct": None, "max_sub_fee_pct": None, "max_red_fee_pct": None,
            "has_discount": 0, "manager_tenure_min_days": 100, "effective_days": None,
            "lockup_type": None, "buyable_state": "confirmed_yes",
            "purchase_status": "开放申购", "nav_points": 500, "freshness_days": 0,
            "gap_max_days": 3, "style_code": "bond_pure", "metric_flags_json": "[]",
            "metric_json": "{}", "pcts_json": "{}", "reason_codes_json": "[]",
            "layer_reached": "L4", "as_of": "2026-12-18",
        }
        row.update(overrides)
        return row

    def test_missing_tier_and_listed_fee_is_unknown_in_replay(self):
        cand = screen_pit._candidate(self._row())
        self.assertIsNone(cand["cost_1y_pct"])
        self.assertIsNone(cand["purchase_fee_pct"])

    def test_listed_fee_uses_listed_price_when_snapshot_fee_missing(self):
        cand = screen_pit._candidate(self._row(max_sub_fee_pct=0.8, recurring_fee_pct=0.4))
        self.assertAlmostEqual(cand["purchase_fee_pct"], 0.8, places=6)
        self.assertAlmostEqual(cand["cost_1y_pct"], 1.2, places=4)


class BuyableSeparationTest(unittest.TestCase):
    def test_frozen_state_is_not_overwritten_by_live_state(self):
        conn = sqlite3.connect(":memory:")
        conn.row_factory = sqlite3.Row
        conn.execute("CREATE TABLE fund_buyable_daily (fcode TEXT, business_date TEXT,"
                     " buyable_state TEXT, purchase_status TEXT)")
        conn.execute("INSERT INTO fund_buyable_daily VALUES('010803','2026-12-20',"
                     "'confirmed_no','暂停申购')")
        rows = [{"fcode": "010803", "buyable_state": "confirmed_yes",
                 "purchase_status": "限大额", "input_as_of": "2026-12-18"}]
        server_mod.Handler._attach_buyable(conn, rows)
        self.assertEqual(rows[0]["buyable_state"], "confirmed_yes")
        self.assertEqual(rows[0]["buyable_label"], "限大额")
        self.assertEqual(rows[0]["buyable_source"], "frozen_input")
        self.assertEqual(rows[0]["current_buyable_state"], "confirmed_no")
        self.assertEqual(rows[0]["current_buyable_label"], "不可申购")
        self.assertEqual(rows[0]["current_buyable_as_of"], "2026-12-20")
        conn.close()


class StrategyContractScopeTest(unittest.TestCase):
    def test_current_contract_maturity_excludes_old_contract_cohorts(self):
        conn = sqlite3.connect(":memory:")
        conn.row_factory = sqlite3.Row
        conn.executescript("""
        CREATE TABLE forward_cohort(cohort_id TEXT PRIMARY KEY, formula_contract TEXT);
        CREATE TABLE forward_observation(cohort_id TEXT, fcode TEXT, horizon_days INTEGER,
                                         status TEXT);
        """)
        for cid in ("old1", "old2"):
            conn.execute("INSERT INTO forward_cohort VALUES(?, 'old-contract')", (cid,))
            conn.execute("INSERT INTO forward_observation VALUES(?, 'X', 30, 'matured')", (cid,))
        conn.execute("INSERT INTO forward_cohort VALUES('new1', 'current-contract')")
        conn.execute("INSERT INTO forward_observation VALUES('new1', 'X', 365, 'not_ready')")
        conn.commit()
        snap = se.snapshot(conn, formula_contract="current-contract")
        self.assertEqual(snap["evidence_level"], se.LEVEL_1)
        self.assertEqual(snap["research"]["matured_cohorts"], 0)
        self.assertEqual(snap["research"]["all_matured_cohorts"], 2)
        self.assertEqual(snap["research"]["matured_scope"], "formula_contract")
        conn.close()


class PitFillProvenanceTest(unittest.TestCase):
    def test_fill_meta_keeps_period_breakdown_and_undefined_count(self):
        conn = sqlite3.connect(":memory:")
        conn.row_factory = sqlite3.Row
        conn.executescript("""
        CREATE TABLE fund_metric_daily(fcode TEXT, period_days INTEGER, as_of TEXT,
          formula_contract TEXT, n_obs INTEGER, years REAL, total_return_pct REAL,
          annual_dec REAL, vol_dec REAL, sharpe REAL, sortino REAL, calmar_dec REAL,
          mdd_dec REAL, non_negative_ratio_pct REAL, fee_pct REAL, undefined INTEGER,
          computed_at TEXT, positive_ratio_pct REAL, flat_ratio_pct REAL, end_date TEXT);
        CREATE TABLE fund_metric(fcode TEXT, period_days INTEGER, formula_contract TEXT,
          n_obs INTEGER, years REAL, total_return_pct REAL, annual_dec REAL, vol_dec REAL,
          sharpe REAL, sortino REAL, calmar_dec REAL, mdd_dec REAL,
          non_negative_ratio_pct REAL, positive_ratio_pct REAL, flat_ratio_pct REAL,
          end_date TEXT, computed_at TEXT);
        """)
        conn.execute("INSERT INTO fund_metric_daily(fcode,period_days,as_of,formula_contract,"
                     "n_obs,years,total_return_pct,annual_dec,undefined,computed_at,end_date)"
                     " VALUES('X',365,'2026-12-18','C',250,1.0,3.0,3.0,0,'2026-12-18','2026-12-18')")
        conn.execute("INSERT INTO fund_metric_daily(fcode,period_days,as_of,formula_contract,"
                     "n_obs,years,total_return_pct,annual_dec,undefined,computed_at,end_date)"
                     " VALUES('X',90,'2026-12-18','C',60,0.25,NULL,NULL,1,'2026-12-18','2026-12-18')")
        conn.execute("INSERT INTO fund_metric(fcode,period_days,formula_contract,n_obs,years,"
                     "total_return_pct,annual_dec,end_date,computed_at) VALUES('X',7,'C',5,0.02,0.2,0.2,'2026-12-18','2026-12-18')")
        conn.execute("INSERT INTO fund_metric(fcode,period_days,formula_contract,n_obs,years,"
                     "total_return_pct,annual_dec,end_date,computed_at) VALUES('X',90,'C',60,0.25,1.0,1.0,'2026-12-18','2026-12-18')")
        conn.commit()
        metrics, meta = metric_pit.load_as_of(conn, "2026-12-18", "C")
        self.assertIn(7, metrics["X"])
        self.assertEqual(meta["daily_undefined_rows"], 1)
        self.assertEqual(meta["filled_periods"].get("7"), 1)
        conn.close()


if __name__ == "__main__":
    unittest.main()
