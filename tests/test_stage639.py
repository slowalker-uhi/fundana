# -*- coding: utf-8 -*-
"""Stage 6.39 回归：动态 v2 费用/收益链/硬门/PIT 严格路径。"""
from __future__ import annotations

import json
import sqlite3
import unittest
from unittest import mock

from fundana.fees.model import net_return_decimal
from fundana.metrics import pit as MP
from fundana.screen import dynamic_enhanced as D


def _cand(**kw):
    base = {
        "fcode": "A", "name": "样本A", "style_code": "bond_secondary_enhanced",
        "family_id": "F", "cost_1y_pct": 0.5, "dynamic_passed": True,
        "manager_tenure_min_days": 2000,
        "history_3y_ok": True, "scale_pit_ok": True,
        "absolute_mdd_ok": True, "absolute_mdd_limit_pct": 8.0,
        "mdd_pct": 3.0,
    }
    base.update(kw)
    return base


class DynamicV2FeeAndGateTest(unittest.TestCase):
    def test_recurring_fee_is_not_subtracted_twice(self):
        row = {"recurring_fee_pct": 0.4, "purchase_fee_pct": 0.08,
               "redemption_1y_pct": 0.05}
        fees = D._fee_breakdown(row)
        self.assertAlmostEqual(fees["transaction_cost_pct"], 0.13)
        self.assertAlmostEqual(fees["cost_1y_pct"], 0.53)
        expected = round(100.0 * net_return_decimal(5.0, 0.08, 0.05), 6)
        self.assertAlmostEqual(expected, 4.863609, places=4)
        self.assertLess(expected, 5.0)
        self.assertGreater(expected, 5.0 - 0.53)

    def test_missing_redemption_or_purchase_is_missing_not_zero(self):
        for row in ({"recurring_fee_pct": 0.4, "purchase_fee_pct": 0.08,
                     "redemption_1y_pct": None},
                    {"recurring_fee_pct": 0.4, "purchase_fee_pct": None,
                     "max_sub_fee_pct": None, "redemption_1y_pct": 0.0}):
            fees = D._fee_breakdown(row)
            self.assertIsNone(fees["transaction_cost_pct"])
            self.assertIn("purchase_fee_pct" if row.get("purchase_fee_pct") is None
                          else "redemption_1y_pct", fees["missing"])

    def test_history_and_absolute_mdd_are_independent_hard_gates(self):
        conn = sqlite3.connect(":memory:")
        cands = [
            _cand(fcode="H", history_3y_ok=False),
            _cand(fcode="M", absolute_mdd_ok=False, mdd_pct=11.57),
            _cand(fcode="OK"),
        ]
        D._replay_downstream(conn, cands, "2026-12-21")
        by = {c["fcode"]: c for c in cands}
        self.assertEqual(by["H"]["stage"], "history_3y_blocked")
        self.assertEqual(by["M"]["stage"], "absolute_mdd_blocked")
        self.assertTrue(by["H"]["hard_gate_blocked"])
        self.assertTrue(by["M"]["hard_gate_blocked"])
        # OK reaches risk/holdings; in-memory DB has no risk tables -> error is
        # expected unless risk facts are supplied.
        self.assertIn(by["OK"]["stage"], ("risk_error", "downstream_qualified"))
        conn.close()

    def test_holdings_no_data_is_not_qualified_and_violation_wins_overlap(self):
        conn = sqlite3.connect(":memory:")
        cands = [_cand(fcode="ND"), _cand(fcode="V")]
        def fake_risk(code, **kw):
            if code == "ND":
                return {"summary": {"blocked": False, "blocked_flags": [], "status": "unknown"},
                        "holdings_eligibility": {
                            "state": "holdings_no_data", "qualified": False,
                            "label": "无持仓数据", "unknown_constraints": [],
                            "violated_constraints": [], "limited_constraints": [],
                            "constraints": []}}
            return {"summary": {"blocked": True, "blocked_flags": ["top1"], "status": "block"},
                    "holdings_eligibility": {
                        "state": "holdings_violation", "qualified": False,
                        "label": "已知超限", "unknown_constraints": [],
                        "violated_constraints": ["top1"], "limited_constraints": [],
                        "constraints": []}}
        with mock.patch.object(D, "_risk_facts", side_effect=lambda conn, c, a: {
                "risk": fake_risk(c["fcode"]), "source": "test"}):
            D._replay_downstream(conn, cands, "2026-12-21")
        by = {c["fcode"]: c for c in cands}
        self.assertEqual(by["ND"]["stage"], "holdings_no_data")
        self.assertTrue(by["ND"]["hard_gate_blocked"])
        self.assertEqual(by["V"]["stage"], "holdings_violation")
        self.assertTrue(by["V"]["risk_blocked"])
        self.assertTrue(by["V"]["risk_holdings_overlap_violation"])
        conn.close()

    def test_manager_uses_frozen_tenure_not_current_profile(self):
        conn = sqlite3.connect(":memory:")
        cands = [_cand(fcode="A", manager_tenure_min_days=200, _row={
            "manager_tenure_min_days": 200, "reason_codes_json": "[]"})]
        D._replay_downstream(conn, cands, "2026-12-21")
        self.assertEqual(cands[0]["stage"], "manager_blocked")
        self.assertTrue(any("manager_tenure_below" in x for x in cands[0]["manager_reasons"]))
        self.assertEqual(cands[0]["manager_evidence"]["career_source"], "unavailable_frozen")
        conn.close()

    def test_qualified_family_folds_to_one_research_candidate(self):
        cands = [
            _cand(fcode="A1", family_id="F", cost_1y_pct=0.6, stage="downstream_qualified"),
            _cand(fcode="A2", family_id="F", cost_1y_pct=0.4, stage="downstream_qualified"),
            _cand(fcode="B1", family_id="G", cost_1y_pct=0.5, stage="holdings_pending"),
        ]
        D._fold_qualified(cands)
        by = {c["fcode"]: c for c in cands}
        self.assertEqual(by["A2"]["stage"], "research_candidate")
        self.assertEqual(by["A1"]["stage"], "family_folded")
        self.assertEqual(by["B1"]["stage"], "holdings_pending")


class StrictPitTest(unittest.TestCase):
    def _conn(self):
        c = sqlite3.connect(":memory:")
        c.row_factory = sqlite3.Row
        c.executescript("""
        CREATE TABLE fund_metric_snapshot (
          fcode TEXT, as_of TEXT, period_days INTEGER, formula_contract TEXT,
          start_date TEXT, end_date TEXT, n_obs INTEGER, years REAL,
          annual_dec REAL, vol_dec REAL, mdd_dec REAL, sharpe REAL, sortino REAL,
          calmar_dec REAL, positive_ratio_pct REAL, non_negative_ratio_pct REAL,
          flat_ratio_pct REAL, computed_at TEXT);
        CREATE TABLE fund_metric_daily (
          fcode TEXT, as_of TEXT, period_days INTEGER, formula_contract TEXT,
          n_obs INTEGER, years REAL, total_return_pct REAL, annual_dec REAL,
          vol_dec REAL, sharpe REAL, sortino REAL, calmar_dec REAL, mdd_dec REAL,
          non_negative_ratio_pct REAL, fee_pct REAL, undefined INTEGER,
          computed_at TEXT, positive_ratio_pct REAL, flat_ratio_pct REAL,
          end_date TEXT);
        CREATE TABLE fund_metric (
          fcode TEXT, period_days INTEGER, formula_contract TEXT, end_date TEXT,
          computed_at TEXT, positive_ratio_pct REAL, flat_ratio_pct REAL,
          total_return_pct REAL, annual_dec REAL, vol_dec REAL, sharpe REAL,
          sortino REAL, calmar_dec REAL, mdd_dec REAL, non_negative_ratio_pct REAL);
        """)
        c.execute("INSERT INTO fund_metric_daily VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                  ("A", "2026-12-18", 365, "c", 240, 1.0, 5.0, 0.05, 0.02, 1.0,
                   2.0, 2.0, 0.02, 80.0, 0.5, 0, "2026-12-18T08:00:00", 55.0, 20.0,
                   "2026-12-18"))
        c.execute("INSERT INTO fund_metric_daily VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                  ("A", "2026-12-18", 1095, "c", 600, 3.0, 10.0, 0.10, 0.03, 1.0,
                   2.0, 2.0, 0.03, 80.0, 0.5, 1, "2026-12-18T08:00:00", 55.0, 20.0,
                   "2026-12-18"))
        # Latest table has a 1095 row computed after the decision time.
        c.execute("INSERT INTO fund_metric(fcode, period_days, formula_contract, end_date,"
                  " computed_at, positive_ratio_pct, flat_ratio_pct) VALUES(?,?,?,?,?,?,?)",
                  ("A", 1095, "c", "2026-12-18", "2026-12-19T08:00:00", 60.0, 15.0))
        c.commit()
        return c

    def test_strict_resolve_does_not_backfill_posthoc_rows(self):
        c = self._conn()
        metrics, meta = MP.resolve(c, "2026-12-18", "c", mode="strict",
                                   decision_at="2026-12-18T09:00:00")
        self.assertNotIn(1095, metrics["A"])
        self.assertEqual(meta["posthoc_unavailable_rows"], 1)
        self.assertEqual(meta["filled_rows"], 0)
        self.assertEqual(meta["mode"], "strict")
        # If the decision time is after the latest row computation, it is proven
        # available and may be filled.
        metrics2, meta2 = MP.resolve(c, "2026-12-18", "c", mode="strict",
                                     decision_at="2026-12-20T09:00:00")
        self.assertIn(1095, metrics2["A"])
        self.assertEqual(meta2["filled_rows"], 1)
        c.close()


if __name__ == "__main__":
    unittest.main()
