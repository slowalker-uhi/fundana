"""Stage 6.30 定向回归：孤立分配尖峰剔除/反向漂移拒绝、独立双榜名额、分位母体、图表缺口保留。"""
from __future__ import annotations

import sqlite3
import unittest
from datetime import date, timedelta

from fundana.api import insights
from fundana.metrics import window
from fundana.publish import gate
from fundana.screen import thresholds as T

R = window.NavRow


def _series(n=200):
    """acc = unit + 0.05 的干净加法模型序列（无分红）。"""
    s = date(2026, 1, 1)
    rows, unit = [], 1.0
    for i in range(n):
        if i:
            unit = round(unit * (1.0 + (0.0004 if i % 2 else -0.0003)), 4)
        rows.append(R((s + timedelta(days=i)).isoformat(), unit, round(unit + 0.05, 4), None))
    return rows


class DistributionSpikeTest(unittest.TestCase):
    def test_isolated_spike_is_skipped_not_counted_as_dividend(self):
        rows = _series()
        clean_w, clean_b, _ = window.resolve_returns(
            window.build_window(rows, 365, rows[-1].nav_date, 7, None), None, {}, precision=True)
        bad = list(rows)
        # 第 80 行：acc 抬高 0.033、unit 下移 0.0216，下一行恢复原轨（006934 周日异常观测）
        r = bad[80]
        bad[80] = R(r.nav_date, round(r.unit_nav - 0.0216, 4), round(r.acc_nav + 0.033, 4), r.growth_pct)
        w = window.build_window(rows, 365, rows[-1].nav_date, 7, None)
        got, basis, _ = window.resolve_returns(w, None, {}, precision=True)
        self.assertEqual(basis, clean_b)
        self.assertFalse(w.distribution_model_rejected)
        self.assertEqual(w.distribution_inferred_rows, 0)
        # 剔除尖峰后应按跨缺口单位净值还原：与干净序列的累计收益一致（舍入内）
        a = 1.0
        for x in clean_w:
            a *= 1 + x
        b = 1.0
        for x in got:
            b *= 1 + x
        self.assertAlmostEqual(a, b, places=6)

    def test_unpaired_negative_drift_rejects_model(self):
        rows = _series()
        # 让第 100 行起累计分配永久降低 0.03（不是孤立尖峰）：模型不成立 → 整窗拒绝
        for i in range(100, len(rows)):
            r = rows[i]
            rows[i] = R(r.nav_date, r.unit_nav, round(r.acc_nav - 0.03, 4), r.growth_pct)
        w = window.build_window(rows, 365, rows[-1].nav_date, 7, None)
        _, basis, _ = window.resolve_returns(w, None, {}, precision=True)
        self.assertTrue(w.distribution_model_rejected)
        self.assertEqual(basis, "daily_growth_pct")


class IndependentBoardQuotaTest(unittest.TestCase):
    def test_independent_quota_does_not_shrink_stable_when_enhanced_is_small(self):
        from fundana.screen import engine
        self.assertEqual(T.FORMAL_BOARD_QUOTA_MODE, "independent")
        ns, ne = engine._formal_board_counts(
            12, 1, 320, 0.25, mode=T.FORMAL_BOARD_QUOTA_MODE,
            stable_target=T.FORMAL_BOARD_TARGETS["bond_stable"],
            enhanced_target=T.FORMAL_BOARD_TARGETS["bond_enhanced"])
        self.assertEqual((ns, ne), (12, 1))
        # 历史上 coupled 会把 12/1 压成 3/1（问题复现）
        self.assertEqual(engine._formal_board_counts(12, 1, 320, 0.25, mode="coupled"), (3, 1))
        # 超过展示上限时按各自上限截断，不互相影响
        self.assertEqual(engine._formal_board_counts(
            80, 70, 320, 0.25, mode="independent", stable_target=50, enhanced_target=50), (50, 50))

    def test_gate_board_ratio_not_applicable_in_independent_mode(self):
        conn = sqlite3.connect(":memory:")
        conn.row_factory = sqlite3.Row
        conn.execute("CREATE TABLE screen_pick(run_id TEXT, board TEXT, fcode TEXT)")
        for i in range(12):
            conn.execute("INSERT INTO screen_pick VALUES('R','bond_stable',?)", (f"s{i}",))
        conn.execute("INSERT INTO screen_pick VALUES('R','bond_enhanced','e0')")
        st = gate.board_ratio_stats(conn, "R", 0.25, mode="independent")
        self.assertFalse(st["applicable"])
        self.assertEqual(st["mode"], "independent")
        old = gate.board_ratio_stats(conn, "R", 0.25, mode="coupled")
        self.assertTrue(old["applicable"])
        self.assertFalse(old["pass"])


class PeerUniverseTest(unittest.TestCase):
    def setUp(self):
        c = sqlite3.connect(":memory:")
        c.row_factory = sqlite3.Row
        c.executescript("""
        CREATE TABLE fund(fcode TEXT PRIMARY KEY, fund_status TEXT);
        CREATE TABLE fund_style(fcode TEXT, style_code TEXT);
        CREATE TABLE fund_metric(fcode TEXT, period_days INTEGER, formula_contract TEXT,
          end_date TEXT, annual_dec REAL, sharpe REAL, raw_sharpe REAL, calmar_dec REAL,
          raw_calmar REAL, mdd_dec REAL, non_negative_ratio_pct REAL,
          return_evidence TEXT, risk_estimable INTEGER, undefined_reasons_json TEXT);
        CREATE TABLE fund_metric_comparability(fcode TEXT, period_days INTEGER,
          formula_contract TEXT, as_of TEXT, is_comparable INTEGER);
        """)
        rows = [("A", 10.0, 1.0, 1.5, 20.0, 30.0, 1.0, 90.0, ""),
                ("B", 8.0, 0.8, 0.9, 10.0, 11.0, 2.0, 80.0, ""),
                ("REJ", 99.0, 9.0, 9.0, 99.0, 99.0, 0.1, 100.0, '["distribution_model_rejected"]'),
                ("NC", 99.0, 9.0, 9.0, 99.0, 99.0, 0.1, 100.0, "")]
        for code, ann, s, rs, cal, rcal, mdd, pos, why in rows:
            c.execute("INSERT INTO fund VALUES (?, 'active')", (code,))
            c.execute("INSERT INTO fund_style VALUES (?, 'bond_rate')", (code,))
            c.execute("INSERT INTO fund_metric VALUES (?,365,'c','2026-12-15',?,?,?,?,?,?,?, 'confirmed',1,?)",
                      (code, ann, s, rs, cal, rcal, mdd, pos, why))
            c.execute("INSERT INTO fund_metric_comparability VALUES (?,365,'c','2026-12-15',?)",
                      (code, 0 if code == "NC" else 1))
        c.commit()
        self.conn = c

    def test_rejected_and_noncomparable_excluded(self):
        from unittest import mock
        with mock.patch.object(insights, "MIN_PEERS", 1):
            out = insights.peer_rank(self.conn, "A", "c")
        self.assertEqual(out["n_peers"], 2)
        self.assertEqual(out["excluded"], 2)
        self.assertIn("comparable", out["basis"])


class ThinPathGapTest(unittest.TestCase):
    def test_thinned_path_keeps_trading_gap_marker(self):
        pts = [{"date": f"d{i}", "value": 100.0 + i * 0.01, "dd_pct": 0.0, "missing_trade_days": 0}
               for i in range(1000)]
        pts[500]["missing_trade_days"] = 1
        out = insights._thin_path(pts, 60)
        self.assertLessEqual(len(out), 62)
        idx = [i for i, p in enumerate(out) if p.get("missing_trade_days")]
        self.assertTrue(idx)
        self.assertTrue(any(p["date"] == "d500" for p in out))


if __name__ == "__main__":
    unittest.main()
