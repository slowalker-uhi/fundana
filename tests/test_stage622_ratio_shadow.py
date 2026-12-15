"""RATIO-02 影子工具的结构测试：只读、按 run 的契约取同一份快照、区分 capped/raw。"""
import sqlite3
import unittest

from fundana import db
from fundana.screen import ratio_shadow, thresholds as T


class TestRatioShadow(unittest.TestCase):
    def setUp(self):
        self.conn = sqlite3.connect(":memory:")
        self.conn.row_factory = sqlite3.Row
        db.migrate(self.conn)
        self.conn.execute(
            "INSERT INTO screen_run(run_id, profile, config_hash, code_version,"
            " formula_contract, status, created_at, business_date, batch_id,"
            " screen_contract, nav_as_of, metric_as_of)"
            " VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
            ("run-a", T.SCREEN_PROFILE, "cfg", "code", "fundana-risk-2026.12.2", "done",
             "2026-12-15T10:00:00+08:00", "2026-12-11", "b1",
             T.SCREEN_CONTRACT, "2026-12-11", "2026-12-11"))
        rows = [("000001", "bond_short", 30.0, 10.0), ("000002", "bond_short", 12.0, 10.0),
                ("000003", "bond_short", 3.0, 3.0)]
        for code, style, raw_s, capped_s in rows:
            self.conn.execute(
                "INSERT INTO screen_decision(run_id, fcode, layer_reached, passed,"
                " reason_codes_json, style_code) VALUES(?,?,?,?,?,?)",
                ("run-a", code, "L8", 1, "[]", style))
            self.conn.execute(
                "INSERT INTO fund_metric_daily(fcode, as_of, period_days, formula_contract,"
                " n_obs, sortino, raw_sortino, sortino_cap_hit, sharpe, raw_sharpe,"
                " calmar_dec, raw_calmar, computed_at)"
                " VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (code, "2026-12-11", 365, "fundana-risk-2026.12.2", 240,
                 capped_s, raw_s, 1 if capped_s >= 10.0 else 0, 1.2, 1.2, 3.0, 3.0,
                 "2026-12-11T22:55:00+08:00"))
        self.conn.commit()

    def test_profile_compares_both_bases(self):
        out = ratio_shadow.profile(self.conn, "run-a")
        self.assertTrue(out["ok"])
        self.assertEqual(out["decisions"], 3)
        self.assertEqual(out["formal_basis"], "capped")
        self.assertEqual(out["shadow_basis"], "raw")
        st = out["by_style"]["bond_short"]["per_metric"]["sortino"]
        self.assertEqual(st["paired_n"], 3)
        # raw 尺度上三只不同；capped 尺度上前两只并列 → 分位位移必须被记录
        self.assertGreater(st["raw"]["max"], st["capped"]["max"])
        self.assertEqual(st["tie_at_max_capped"], 2)
        self.assertGreater(st["percentile_shift"], 0)
        self.assertEqual(out["cap_hit"]["sortino"], 2)

    def test_missing_period_rows_are_not_fabricated(self):
        out = ratio_shadow.profile(self.conn, "run-a", period_days=1095)
        self.assertTrue(out["ok"])
        self.assertEqual(out["decisions"], 0)  # 没有 1095 天行，就不编造数据
        self.assertEqual(out["paired_n"]["sortino"], 0)

    def test_unknown_run_raises(self):
        with self.assertRaises(ValueError):
            ratio_shadow.profile(self.conn, "nope")


if __name__ == "__main__":
    unittest.main()
