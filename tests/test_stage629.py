"""Stage 6.29 定向回归：真实分红基金不被误拒、排序与快照一致、日报计数、证据卡。

只测纯逻辑与最小内存库，不连生产库、不访问网络。
"""
from __future__ import annotations

import json
import sqlite3
import unittest
from datetime import date, timedelta

from fundana import daily_report, forward
from fundana.api import insights, sorting
from fundana.metrics import tail, window

R = window.NavRow


class _Cfg:
    def __init__(self, contract="fundana-risk-2026.12.5"):
        self._d = {"risk": {"formula_contract": contract}}

    def get(self, section, key, default=None):
        return (self._d.get(section) or {}).get(key, default)


class RealDividendFundNotRejectedTest(unittest.TestCase):
    """010803/472007/008875 类：acc = unit + 阶梯式累计分红，不能被当成伪分配拒绝。"""

    def test_stepwise_dividend_fund_keeps_precise_path(self):
        rows = []
        s = date(2026, 1, 1)
        unit, cum = 1.0, 0.0
        dividends = []
        for i in range(220):
            if i and i % 25 == 0:
                div = 0.01
                unit = round(unit - div, 4)
                cum = round(cum + div, 4)
                dividends.append(i)
            unit = round(unit * (1.0 + (0.0004 if i % 2 else -0.0003)), 4)
            rows.append(R((s + timedelta(days=i)).isoformat(), unit,
                          round(unit + cum, 4), None))
        w = window.build_window(rows, 365, rows[-1].nav_date, 7, None)
        rets, basis, _ = window.resolve_returns(w, w.anchor_row, {}, precision=True)
        self.assertFalse(w.distribution_model_rejected)
        self.assertEqual(basis, "unit_nav_total_return")
        self.assertEqual(w.distribution_inferred_rows, len(dividends))
        # 独立复算：分红按除息日净值再投资（与生产事件式等价）
        shares = 1.0
        for i in range(1, len(rows)):
            if i % 25 == 0:
                shares *= 1.0 + 0.01 / rows[i].unit_nav
        ref = shares * rows[-1].unit_nav / rows[0].unit_nav
        wealth = 1.0
        for x in rets:
            wealth *= 1.0 + x
        self.assertAlmostEqual(wealth, ref, places=9)

    def test_drifting_acc_is_still_rejected(self):
        rows = []
        s = date(2026, 1, 1)
        unit, acc = 1.0, 1.6
        for i in range(220):
            rows.append(R((s + timedelta(days=i)).isoformat(), unit, acc, 0.05))
            unit += 0.001
            acc += 0.0026
        w = window.build_window(rows, 365, rows[-1].nav_date, 7, None)
        rets, basis, _ = window.resolve_returns(w, w.anchor_row, {}, precision=True)
        self.assertTrue(w.distribution_model_rejected)
        self.assertEqual(basis, "daily_growth_pct")
        self.assertEqual(len(rets), 219)


class RankingSortAfterSnapshotTest(unittest.TestCase):
    def test_sort_rows_desc_nulls_last_tiebreak_rank(self):
        rows = [
            {"fcode": "A", "rank": 1, "ret_1y_pct": 7.5},
            {"fcode": "B", "rank": 2, "ret_1y_pct": 8.8},
            {"fcode": "C", "rank": 3, "ret_1y_pct": None},
            {"fcode": "D", "rank": 4, "ret_1y_pct": 8.8},
        ]
        out = sorting.sort_rows(rows, [("ret_1y", "desc")])
        self.assertEqual([r["fcode"] for r in out], ["B", "D", "A", "C"])

    def test_sort_rows_multi_key_and_rank_asc(self):
        rows = [
            {"fcode": "A", "rank": 2, "annual_1y": 5.0, "sharpe_1y": 2.0},
            {"fcode": "B", "rank": 1, "annual_1y": 5.0, "sharpe_1y": 1.0},
            {"fcode": "C", "rank": 3, "annual_1y": 6.0, "sharpe_1y": 0.5},
        ]
        out = sorting.sort_rows(rows, [("annual_1y", "desc"), ("sharpe", "asc")])
        self.assertEqual([r["fcode"] for r in out], ["C", "B", "A"])


class ForwardAndTailUnconfirmedTest(unittest.TestCase):
    ROWS = [
        {"nav_date": "2026-10-08", "unit_nav": 1.004, "acc_nav": 1.004, "growth_pct": None},
        {"nav_date": "2026-10-09", "unit_nav": 3.2275, "acc_nav": 3.2275, "growth_pct": 221.46},
        {"nav_date": "2026-10-12", "unit_nav": 3.2288, "acc_nav": 3.2288, "growth_pct": 0.04},
    ]

    def test_forward_chain_refuses_unconfirmed_step(self):
        meta = {}
        total, mdd, _gap = forward._chain(self.ROWS, {}, meta)
        self.assertIsNone(total)
        self.assertIsNone(mdd)
        self.assertGreaterEqual(meta.get("unconfirmed_steps", 0), 1)

    def test_tail_returns_null_when_unconfirmed(self):
        start = date(2023, 1, 1)
        rows = []
        for i in range(1100):
            unit = 1.0 + 0.0001 * (i % 5)
            if i == 700:
                unit = 3.2
            rows.append(R((start + timedelta(days=i)).isoformat(), unit, unit, None))
        res = tail.compute(rows, rows[-1].nav_date, precision=True)
        self.assertIsNone(res["mdd_dec"])
        self.assertEqual(res["completeness"], 0.0)
        self.assertTrue(any(r.startswith("unconfirmed_steps:") for r in res["undefined_reasons"]))


class DailyReportCountsTest(unittest.TestCase):
    def setUp(self):
        self.conn = sqlite3.connect(":memory:")
        self.conn.row_factory = sqlite3.Row
        self.conn.execute(
            "CREATE TABLE fund_metric_daily(as_of TEXT, formula_contract TEXT, fcode TEXT,"
            " period_days INTEGER, total_return_pct REAL, end_date TEXT)")
        self.conn.execute(
            "CREATE TABLE run_context_v2(context_id TEXT, run_id TEXT, business_date TEXT,"
            " nav_as_of TEXT, metric_as_of TEXT, coverage_as_of TEXT,"
            " coverage_evidence_json TEXT)")
        rows = [
            ("2026-12-15", "fundana-risk-2026.12.5", "F1", 365, 5.0, "2026-12-15"),
            ("2026-12-15", "fundana-risk-2026.12.5", "F1", 30, 1.0, "2026-12-15"),
            ("2026-12-15", "fundana-risk-2026.12.5", "F2", 365, 4.0, "2026-12-11"),
            ("2026-12-15", "fundana-risk-2026.12.5", "F3", 365, None, "2026-12-15"),
            ("2026-12-15", "fundana-risk-2026.12.5", "F3", 30, 0.5, "2026-12-15"),
            ("2026-12-15", "fundana-risk-2026.12.4", "F4", 30, 1.2, "2026-12-15"),
        ]
        self.conn.executemany("INSERT INTO fund_metric_daily VALUES(?,?,?,?,?,?)", rows)
        self.conn.commit()

    def test_metric_counts_distinguish_records_and_values(self):
        info = daily_report._metric_of_run(
            self.conn, _Cfg(), {"as_of": "2026-12-15"}, [])
        self.assertEqual(info["metric_date"], "2026-12-15")
        self.assertEqual(info["record_count"], 3)
        self.assertEqual(info["any_period_count"], 3)
        self.assertEqual(info["one_year_count"], 2)
        self.assertEqual(info["one_year_as_of_count"], 1)
        self.assertEqual(info["one_year_stale_count"], 1)

    def test_missing_context_does_not_fall_back_to_latest(self):
        self.assertIsNone(daily_report._coverage(self.conn, _Cfg(), "missing-context"))


class ReturnBasisCardTest(unittest.TestCase):
    def setUp(self):
        c = sqlite3.connect(":memory:")
        c.row_factory = sqlite3.Row
        c.execute(
            "CREATE TABLE fund_metric(fcode TEXT, period_days INTEGER, formula_contract TEXT,"
            " total_return_pct REAL, annual_dec REAL, mdd_dec REAL, n_obs INTEGER,"
            " start_date TEXT, end_date TEXT, undefined_reasons_json TEXT,"
            " return_basis TEXT, basis_quality TEXT, return_evidence TEXT,"
            " unconfirmed_steps INTEGER, dropped_obs INTEGER, event_rows INTEGER,"
            " events_applied INTEGER, return_span_days INTEGER)")
        c.execute(
            "CREATE TABLE fund_corporate_action(fcode TEXT, ex_date TEXT, event_type TEXT,"
            " cash_per_unit REAL, split_factor REAL, verification_status TEXT,"
            " source TEXT, unit_basis TEXT, note TEXT)")
        c.execute("CREATE TABLE fund_nav_daily(fcode TEXT, nav_date TEXT, unit_nav REAL)")
        rows = [
            ("X", 365, "c", 3.5, 3.5, 0.004, 241, "2025-12-15", "2026-12-15",
             json.dumps(["distribution_inferred_rows:3"]), "unit_nav_total_return",
             "primary", "confirmed", 0, 0, 3, 0, 365),
            ("X", 1095, "c", 10.0, 3.2, 0.012, 726, "2023-12-15", "2026-12-15",
             json.dumps(["distribution_model_rejected"]), "daily_growth_pct",
             "primary", "confirmed", 0, 0, 0, 0, 1095),
            ("X", 1825, "c", None, None, None, 1212, "2021-12-15", "2026-12-15",
             json.dumps(["unconfirmed_steps:1"]), "unit_nav_total_return",
             "primary", "unconfirmed", 1, 0, 0, 0, 1825),
        ]
        c.executemany(
            "INSERT INTO fund_metric VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", rows)
        c.execute("INSERT INTO fund_corporate_action VALUES(?,?,?,?,?,?,?,?,?)",
                  ("X", "2026-09-30", "dividend", 1.0, None, "VENDOR_CONSISTENT",
                   "em_pzd", "post_split", "分红"))
        for d in ("2026-12-11", "2026-12-15"):
            c.execute("INSERT INTO fund_nav_daily VALUES(?,?,?)", ("X", d, 1.0))
        c.commit()
        self.conn = c

    def test_status_labels_and_gap(self):
        card = insights.return_basis_card(self.conn, "X", None, "c")
        by = {p["period_days"]: p for p in card["periods"]}
        self.assertEqual(by[365]["status_label"], "部分口径")
        self.assertEqual(by[1095]["status_label"], "降级")
        self.assertEqual(by[1825]["status_label"], "不出数")
        self.assertEqual(by[365]["status_tone"], "warn")
        self.assertEqual(len(card["events"]), 1)
        self.assertEqual(card["gap_summary"]["count"], 1)
        self.assertEqual(card["gap_summary"]["missing_trade_days"], 1)


if __name__ == "__main__":
    unittest.main()
