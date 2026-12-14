"""Stage 6.21：F-149 缩放报价派生分红、F-110 政策性金融债简称。"""
import sqlite3
import unittest

from fundana.metrics import totalreturn as TR
from fundana.fuse import style as ST
from fundana import risk_gate as RG


def _conn(nav, events):
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.execute("CREATE TABLE fund_nav_daily (fcode TEXT, nav_date TEXT, unit_nav REAL,"
                 " acc_nav REAL, growth_pct REAL)")
    conn.execute("CREATE TABLE fund_corporate_action (fcode TEXT, event_id TEXT, event_type TEXT,"
                 " ex_date TEXT, cash_per_unit REAL, split_factor REAL, verification_status TEXT)")
    for row in nav:
        conn.execute("INSERT INTO fund_nav_daily (fcode, nav_date, unit_nav, acc_nav, growth_pct)"
                     " VALUES (?,?,?,?,?)", row)
    for row in events:
        conn.execute("INSERT INTO fund_corporate_action (fcode, event_id, event_type, ex_date,"
                     " cash_per_unit, split_factor, verification_status) VALUES (?,?,?,?,?,?,?)", row)
    return conn


class ScaleArtifactDividendTest(unittest.TestCase):
    def test_scaled_copy_dividend_is_ignored(self):
        # acc 恒为 unit 的 100 倍：每次下跌都会被恒等式推成一笔分红
        nav = [("X1", "2024-01-10", 1.2000, 120.0, None),
               ("X1", "2024-01-11", 1.1800, 118.0, -1.67),
               ("X1", "2024-01-12", 1.1900, 119.0, 0.85)]
        ev = [("X1", "e1", "dividend", "2024-01-11", 2.0, 1.0, "DERIVED_SERIES")]
        meta = {}
        out = TR.load_events(_conn(nav, ev), "X1", "2024-01-01", "2024-03-31", meta)
        self.assertEqual(out, {})
        self.assertEqual(meta.get("ignored_ratio_scale_dividends"), 1)
        self.assertNotIn("2024-01-11", out)

    def test_confirmed_dividend_survives(self):
        # 519161 型：acc/unit 约 1.5，累计恒等式成立 → 必须保留
        nav = [("X2", "2026-07-09", 1.1437, 1.7589, None),
               ("X2", "2026-07-10", 1.0725, 1.7417, -6.23),
               ("X2", "2026-07-13", 1.0730, 1.7422, 0.05)]
        ev = [("X2", "e2", "dividend", "2026-07-10", 0.054, 1.0, "DERIVED_SERIES")]
        meta = {}
        out = TR.load_events(_conn(nav, ev), "X2", "2026-07-01", "2026-07-31", meta)
        self.assertAlmostEqual(out["2026-07-10"][0], 0.054, places=6)
        self.assertNotIn("ignored_ratio_scale_dividends", meta)

    def test_ratio_switch_mid_series(self):
        # 同一基金中途换报价单位：median 落在两段之间判不出，逐事件比值能判
        nav = [("X3", "2024-02-01", 1.0000, 1.0100, None),
               ("X3", "2024-02-02", 1.5000, 150.0, None),
               ("X3", "2024-02-05", 1.4800, 148.0, -1.33)]
        ev = [("X3", "e3", "dividend", "2024-02-05", 1.0, 1.0, "DERIVED_SERIES")]
        meta = {}
        out = TR.load_events(_conn(nav, ev), "X3", "2024-02-01", "2024-02-29", meta)
        self.assertEqual(out, {})
        self.assertEqual(meta.get("ignored_ratio_scale_dividends"), 1)


class PolicyBankNameTest(unittest.TestCase):
    def test_short_form_jinchu(self):
        self.assertEqual(ST.classify_bond_name("24进出05", ""), "rate")
        self.assertEqual(RG.bond_kind("24进出05"), "rate")

    def test_long_form_still_rate(self):
        self.assertEqual(ST.classify_bond_name("23进出口行债01", ""), "rate")
        self.assertEqual(RG.bond_kind("23农发10"), "rate")

    def test_capital_bond_stays_credit(self):
        self.assertEqual(RG.bond_kind("24进出二级资本债01"), "credit")


if __name__ == "__main__":
    unittest.main()
