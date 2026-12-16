"""Stage 6.27 回归：精确收益、分类、分位口径、正式身份与移动端样式。"""
from __future__ import annotations

import sqlite3
import unittest
from pathlib import Path
from unittest import mock

from fundana.api import insights
from fundana.fuse import style
from fundana.metrics import window

R = window.NavRow


class PrecisionReturnTest(unittest.TestCase):
    def _win(self, rows):
        return window.build_window(rows, 365, rows[-1].nav_date, 7, None)

    def test_normal_days_use_nav_ratio_not_rounded_growth(self):
        rows = [R("2025-12-15", 1.0537, 1.1882, None),
                R("2026-12-15", 1.0859, 1.2204, 3.20)]
        w = self._win(rows)
        rets, basis, _ = window.resolve_returns(w, w.anchor_row, {}, precision=True)
        self.assertEqual(basis, "unit_nav_total_return")
        self.assertAlmostEqual(rets[0], 1.0859 / 1.0537 - 1.0, places=12)
        self.assertEqual(w.distribution_inferred_rows, 0)

    def test_inferred_distribution_keeps_sign_and_prev_acc_basis(self):
        # prev acc != unit；除息日市场也下跌，Δacc 仍可为负。总收益 = Δacc / prev_unit。
        rows = [R("2026-03-13", 1.0600, 1.1360, None),
                R("2026-03-16", 1.0509, 1.1359, -0.86)]
        w = self._win(rows)
        rets, basis, _ = window.resolve_returns(w, w.anchor_row, {}, precision=True)
        self.assertEqual(basis, "unit_nav_total_return")
        self.assertAlmostEqual(rets[0], (1.1359 - 1.1360) / 1.0600, places=12)
        self.assertEqual(w.distribution_inferred_rows, 1)

    def test_fixed_event_beats_inference(self):
        rows = [R("2026-03-13", 1.0600, 1.1360, None),
                R("2026-03-16", 1.0509, 1.1359, -0.86)]
        w = self._win(rows)
        events = {"2026-03-16": (0.0100, 1.0)}
        rets, _b, _ = window.resolve_returns(w, w.anchor_row, events, precision=True)
        self.assertAlmostEqual(rets[0], (1.0509 + 0.01) / 1.06 - 1.0, places=12)
        self.assertEqual(w.distribution_inferred_rows, 0)

    def test_structural_acc_scale_is_not_a_dividend(self):
        rows = [R("2026-01-02", 1.0000, 2.0000, None),
                R("2026-01-03", 1.0010, 2.0020, 0.10)]
        w = self._win(rows)
        rets, _b, _ = window.resolve_returns(w, w.anchor_row, {}, precision=True)
        self.assertAlmostEqual(rets[0], 0.001, places=12)
        self.assertEqual(w.distribution_inferred_rows, 0)


class StyleRegressionTest(unittest.TestCase):
    def test_policy_financial_bond_is_rate_not_credit(self):
        r = style.classify(
            "汇添富利率债", "债券型-利率债", [],
            "中债-0-7年国债及政策性金融债全价(总值)指数收益率*95%+活期存款基准利率*5%")
        self.assertEqual(r["style_code"], "bond_rate")
        self.assertEqual(r["evidence"]["rule"], "benchmark_rate")

    def test_generic_financial_bond_index_not_forced_credit(self):
        self.assertIsNone(style.classify_benchmark("中债-金融债券总全价(总值)指数收益率*95%"))
        self.assertEqual(style.classify_benchmark("中证信用债指数收益率*90%"), "credit")


class SameCutoffPeerTest(unittest.TestCase):
    def _conn(self):
        c = sqlite3.connect(":memory:")
        c.row_factory = sqlite3.Row
        c.executescript("""
        CREATE TABLE fund(fcode TEXT PRIMARY KEY, fund_status TEXT);
        CREATE TABLE fund_style(fcode TEXT, style_code TEXT);
        CREATE TABLE fund_metric(fcode TEXT, period_days INTEGER, formula_contract TEXT,
          end_date TEXT, annual_dec REAL, sharpe REAL, raw_sharpe REAL, calmar_dec REAL,
          raw_calmar REAL, mdd_dec REAL, non_negative_ratio_pct REAL,
          return_evidence TEXT, risk_estimable INTEGER);
        """)
        rows = [("A", 10.0, 1.0, 1.5, 20.0, 30.0, 1.0, 90.0, "2026-12-15"),
                ("B", 8.0, 0.8, 0.9, 10.0, 11.0, 2.0, 80.0, "2026-12-15"),
                ("C", 9.0, 0.9, 2.0, 15.0, 16.0, 1.5, 85.0, "2026-12-15"),
                ("OLD", 99.0, 9.0, 9.0, 99.0, 99.0, 0.1, 100.0, "2026-12-14")]
        for code, ann, s, rs, cal, rcal, mdd, pos, day in rows:
            c.execute("INSERT INTO fund VALUES (?, 'active')", (code,))
            c.execute("INSERT INTO fund_style VALUES (?, 'bond_rate')", (code,))
            c.execute("INSERT INTO fund_metric VALUES (?,365,'c',?,?,?,?,?,?,?,?,'confirmed',1)",
                      (code, day, ann, s, rs, cal, rcal, mdd, pos))
        c.commit()
        return c

    def test_excludes_old_cutoff_and_uses_raw_ratio(self):
        c = self._conn()
        with mock.patch.object(insights, "MIN_PEERS", 1):
            out = insights.peer_rank(c, "A", "c")
        self.assertEqual(out["as_of"], "2026-12-15")
        self.assertEqual(out["n_peers"], 3)
        by = {i["key"]: i for i in out["items"]}
        self.assertAlmostEqual(by["calmar_dec"]["value"], 30.0)
        self.assertAlmostEqual(by["calmar_dec"]["percentile"], 2 / 3, places=12)
        # B 的 raw_sharpe=0.9；A=1.5，C=2.0 -> A 好于 1/3（不是用截断值或旧日期）。
        self.assertAlmostEqual(by["sharpe"]["value"], 1.5)
        self.assertAlmostEqual(by["sharpe"]["percentile"], 1 / 3, places=12)


class CalendarGapTest(unittest.TestCase):
    def test_exchange_holiday_is_not_a_data_gap(self):
        self.assertEqual(insights._missing_trade_days("2026-02-13", "2026-02-24"), 0)
        self.assertEqual(insights._missing_trade_days("2026-09-30", "2026-10-08"), 0)

    def test_missing_single_trading_day_is_detected(self):
        # 11-16(一) -> 11-18(三)，11-17(二) 是交易日且无观测。
        self.assertEqual(insights._missing_trade_days("2026-11-16", "2026-11-18"), 1)


class MobileCssTest(unittest.TestCase):
    def test_mobile_card_styles_have_real_newlines_and_no_carriage_escape(self):
        css = (Path(__file__).resolve().parent.parent / "web" / "styles.css").read_text(
            encoding="utf-8")
        self.assertNotIn("\\n.rank-cards", css)
        self.assertIn(".rank-cards .rc { border:", css)
        self.assertIn(".rank-cards .rc-metrics { display: grid;", css)


if __name__ == "__main__":
    unittest.main()
