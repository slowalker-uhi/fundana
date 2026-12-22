"""Stage 6.40：单一历史表现名单规则测试。"""
from __future__ import annotations

import sqlite3
import unittest

from fundana.screen import performance as P


def _cand(code, annual, mdd, *, style="bond_pure", family=None, fee=0.4,
          end="2026-12-21", lock="none", purchase="开放申购", year_quality="primary",
          identity="ok", flags=None, years=2.9979):
    return {
        "fcode": code, "name": code, "identity_status": identity,
        "family_id": family or ("fam-" + code), "company_name": "测试基金",
        "estab_date": "2020-01-01", "style_code": style, "style_confidence": "structured_confirmed",
        "recurring_fee_pct": fee, "max_sub_fee_pct": 0.8, "has_discount": True,
        "purchase_status": purchase, "buyable_state": "confirmed_yes",
        "lockup_type": lock, "effective_days": 0, "metric_flags": list(flags or []),
        "metrics": {
            365: {"annual_dec": annual, "mdd_dec": mdd / 2, "total_return_pct": annual * 100,
                  "end_date": end, "years": 1.0, "basis_quality": "primary"},
            1095: {"annual_dec": annual, "mdd_dec": mdd, "total_return_pct": annual * 300,
                   "end_date": end, "start_date": "2023-12-25", "years": years,
                   "n_obs": 726, "basis_quality": year_quality, "unconfirmed_steps": 0,
                   "computed_at": "2026-12-22T07:35:00+08:00"},
        },
    }


class PerformanceRuleTest(unittest.TestCase):
    def setUp(self):
        self.conn = sqlite3.connect(":memory:")
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("CREATE TABLE fund_style_history(fcode TEXT, as_of_date TEXT, style_code TEXT)")
        self.conn.execute("CREATE TABLE fund_share_class(fcode TEXT, family_id TEXT, class_letter TEXT, is_primary INTEGER)")
        self.conn.executemany(
            "INSERT INTO fund_share_class VALUES(?,?,?,?)",
            [("A", "fam-A", "A", 1)])
        self.conn.execute("INSERT INTO fund_style_history VALUES('A','2026-12-21','bond_pure')")

    def tearDown(self):
        self.conn.close()

    def _base(self):
        out = []
        # 24 只同类；中位年化 2.35%，mdd 均低于上限
        for i in range(24):
            code = "F%03d" % i
            annual = 0.01 + i * 0.001
            out.append(_cand(code, annual, 0.005, family="fam-" + code))
        self.conn.execute("INSERT INTO fund_share_class VALUES('F023','fam-F023','A',1)")
        return out

    def test_selects_positive_above_median_and_below_cap(self):
        cands = self._base()
        r = P.evaluate_candidates(self.conn, cands, "2026-12-21")
        # 中位 2.35%；年化 >2.35% 且回撤 <=1.382% 者入选
        self.assertTrue(r["decisions"]["F023"]["passed"])
        self.assertFalse(r["decisions"]["F011"]["passed"])
        self.assertIn("performance_annual_below_median", r["decisions"]["F011"]["reasons"])
        self.assertEqual(r["decisions"]["F023"]["scores"]["category_rank"], 1)
        self.assertEqual(r["decisions"]["F023"]["scores"]["total_return_3y_pct"], 9.9)
        self.assertTrue(all(d["scores"]["strategy"] == "performance_v1"
                            for d in r["decisions"].values()))

    def test_drawdown_cap_and_negative(self):
        cands = self._base()
        cands[-1] = _cand("F023", 0.12, 0.02)  # 收益最高但超回撤上限
        cands[22] = _cand("F022", -0.01, 0.001)
        r = P.evaluate_candidates(self.conn, cands, "2026-12-21")
        self.assertFalse(r["decisions"]["F023"]["passed"])
        self.assertIn("performance_mdd_above_cap", r["decisions"]["F023"]["reasons"])
        self.assertFalse(r["decisions"]["F022"]["passed"])
        self.assertIn("performance_annual_non_positive", r["decisions"]["F022"]["reasons"])

    def test_family_one_fixed_representative_not_best_return(self):
        cands = self._base()
        # 同族 C 费率更低；即使 A 收益更高也选 C 作代表
        cands[-1] = _cand("F023", 0.08, 0.005, family="fam-F023", fee=0.6)
        cands.append(_cand("F023C", 0.03, 0.005, family="fam-F023", fee=0.2))
        r = P.evaluate_candidates(self.conn, cands, "2026-12-21")
        self.assertTrue(r["decisions"]["F023C"]["passed"])
        self.assertFalse(r["decisions"]["F023"]["passed"])
        self.assertIn("performance_family_representative_only",
                      r["decisions"]["F023"]["reasons"])

    def test_missing_institution_exchange_and_noncomparable_are_excluded(self):
        cands = self._base()
        cands[23] = _cand("F023", 0.08, 0.005, identity="quarantined")
        cands.append(_cand("X1", 0.2, 0.001, style="bond_rate", purchase="场内交易"))
        cands.append(_cand("X2", 0.2, 0.001, style="bond_rate", lock="periodic_open"))
        cands.append(_cand("X3", 0.2, 0.001, style="bond_rate", end="2026-12-18"))
        cands.append(_cand("X4", 0.2, 0.001, style="bond_rate", flags=["return_proxy"]))
        r = P.evaluate_candidates(self.conn, cands, "2026-12-21")
        self.assertIn("performance_identity_quarantined", r["decisions"]["F023"]["reasons"])
        self.assertIn("performance_exchange_traded", r["decisions"]["X1"]["reasons"])
        self.assertIn("performance_not_open_end", r["decisions"]["X2"]["reasons"])
        self.assertIn("performance_metric_end_mismatch", r["decisions"]["X3"]["reasons"])
        self.assertIn("performance_metric_flags", r["decisions"]["X4"]["reasons"])
        self.assertNotIn("bond_rate", r["category_stats"])

    def test_institution_share_is_excluded(self):
        cands = self._base()
        self.conn.execute("INSERT INTO fund_share_class VALUES('F023','fam-F023','T',0)")
        r = P.evaluate_candidates(self.conn, cands, "2026-12-21")
        self.assertIn("performance_institution_share", r["decisions"]["F023"]["reasons"])

    def test_small_category_is_not_ranked(self):
        cands = [_cand("S1", 0.05, 0.001, style="bond_credit"),
                 _cand("S2", 0.06, 0.001, style="bond_credit")]
        r = P.evaluate_candidates(self.conn, cands, "2026-12-21")
        self.assertIn("performance_category_too_small", r["decisions"]["S1"]["reasons"])
        self.assertEqual(r["selected_codes"], set())


class DailyReportPerformanceTransitionTest(unittest.TestCase):
    """Gen118→Gen120 日报不得再把旧观察/受限/新锐榜当作正式榜进出。"""

    def setUp(self):
        self.conn = sqlite3.connect(":memory:")
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("CREATE TABLE screen_run(run_id TEXT, screen_contract TEXT)")
        self.conn.execute("CREATE TABLE screen_pick(run_id TEXT, board TEXT, fcode TEXT, rank INTEGER)")
        self.conn.executemany("INSERT INTO screen_run VALUES(?,?)", [
            ("legacy", "screen-bond-v12.1-2026.12.15"),
            ("perf", "screen-bond-v13-performance-2026.12.22"),
        ])
        self.conn.executemany("INSERT INTO screen_pick VALUES(?,?,?,?)", [
            ("legacy", "bond_stable", "A", 1),
            ("legacy", "bond_stable", "B", 2),
            ("legacy", "bond_enhanced", "C", 1),
            ("legacy", "bond_watch", "D", 1),
            ("legacy", "bond_rookie", "E", 1),
            ("perf", "bond_stable", "A", 1),
            ("perf", "bond_stable", "B", 2),
            ("perf", "bond_stable", "F", 3),
        ])

    def tearDown(self):
        self.conn.close()

    def _changes(self):
        from fundana import daily_report
        prev = {"facts": {"formal_publication": {"generation": 118, "run_id": "legacy"}}}
        facts = {"formal_publication": {"generation": 120, "run_id": "perf"}}
        return daily_report._board_changes(self.conn, prev, facts)

    def test_legacy_to_performance_compares_formal_only(self):
        lines = self._changes()
        self.assertEqual(len(lines), 1)
        self.assertIn("进入 1 条、退出 1 条", lines[0])
        self.assertIn("债券基金表现榜 +1/-1", lines[0])
        for old in ("观察", "新锐", "增强"):
            self.assertNotIn(old, lines[0])

    def test_performance_to_performance_uses_single_board(self):
        from fundana import daily_report
        self.conn.execute("INSERT INTO screen_run VALUES('perf2','screen-bond-v13-performance-2026.12.23')")
        self.conn.executemany("INSERT INTO screen_pick VALUES(?,?,?,?)", [
            ("perf2", "bond_stable", "B", 1),
            ("perf2", "bond_stable", "G", 2),
        ])
        prev = {"facts": {"formal_publication": {"generation": 120, "run_id": "perf"}}}
        facts = {"formal_publication": {"generation": 121, "run_id": "perf2"}}
        lines = daily_report._board_changes(self.conn, prev, facts)
        self.assertIn("进入 1 条、退出 2 条", lines[0])
        self.assertIn("债券基金表现榜 +1/-2", lines[0])


if __name__ == "__main__":
    unittest.main()
