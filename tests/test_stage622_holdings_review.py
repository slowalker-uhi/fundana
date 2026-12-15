"""D-157：持仓待核分组（holdings_review.pending）的结构测试。"""
import json
import pathlib
import sqlite3
import unittest

from fundana.screen import holdings_review as R

ROOT = pathlib.Path(__file__).resolve().parents[1]
MIG_0068 = ROOT / "fundana" / "migrations" / "0068_holdings_scope_ledger.sql"
MIG_0072 = ROOT / "fundana" / "migrations" / "0072_holdings_evidence_v2.sql"

SCHEMA = """
CREATE TABLE fund(fcode TEXT PRIMARY KEY, name TEXT, estab_date TEXT);
CREATE TABLE fund_style(fcode TEXT PRIMARY KEY, style_code TEXT);
CREATE TABLE fund_holding_bond(fcode TEXT, report_period TEXT, bond_code TEXT,
                               bond_name TEXT, pct_nav REAL, bond_class TEXT);
CREATE TABLE fund_nav_daily(fcode TEXT, nav_date TEXT, unit_nav REAL, acc_nav REAL);
CREATE TABLE src_pzd_profile(code TEXT, business_date TEXT, asset_alloc_json TEXT);
CREATE TABLE src_zqcc_holding(code TEXT, report_period TEXT, observed_at TEXT,
                               bond_code TEXT, bond_name TEXT, pct_nav REAL,
                               market_value_wan REAL, raw_sha256 TEXT);
CREATE TABLE screen_run(run_id TEXT PRIMARY KEY, profile TEXT, config_hash TEXT,
                        code_version TEXT, formula_contract TEXT, status TEXT,
                        created_at TEXT, business_date TEXT, screen_contract TEXT,
                        nav_as_of TEXT, metric_as_of TEXT);
CREATE TABLE screen_decision(run_id TEXT, fcode TEXT, layer_reached TEXT, passed INTEGER,
                             reason_codes_json TEXT, style_code TEXT);
"""


class TestHoldingsReview(unittest.TestCase):
    def setUp(self):
        self.conn = sqlite3.connect(":memory:")
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(SCHEMA)
        self.conn.executescript(MIG_0068.read_text(encoding="utf-8"))
        self.conn.executescript(MIG_0072.read_text(encoding="utf-8"))
        self.conn.execute(
            "INSERT INTO screen_run(run_id, profile, config_hash, code_version,"
            " formula_contract, status, created_at, business_date, screen_contract,"
            " nav_as_of, metric_as_of) VALUES('r1','bond_v1','c','v',"
            "'fundana-risk-2026.12.2','done','2026-12-15T10:00:00+08:00','2026-12-11',"
            "'screen-bond-v12.1-2026.12.15','2026-12-11','2026-12-11')")
        self.conn.execute("INSERT INTO fund VALUES('000001','测试','2020-01-01')")
        self.conn.execute("INSERT INTO fund_style VALUES('000001','bond_pure')")
        self.conn.execute("INSERT INTO src_pzd_profile VALUES('000001','2026-09-30',?)",
                          (json.dumps({"series": [{"name": "债券占净比", "data": [95.0]}]},
                                      ensure_ascii=False),))
        self.conn.executemany(
            "INSERT INTO fund_holding_bond VALUES(?,?,?,?,?,?)",
            [("000001", "2026Q3", "R%02d" % i, "24国开%02d" % i, 6.0, "rate")
             for i in range(5)])
        self.conn.execute(
            "INSERT INTO screen_decision VALUES('r1','000001','L8H',0,?,'bond_pure')",
            (json.dumps(["holdings:holdings_unknown:convertible",
                         "holdings:holdings_unknown:top1"]),))
        self.conn.commit()

    def test_pending_lists_fund_with_constraint_detail(self):
        out = R.pending(self.conn, "r1", limit=10)
        self.assertEqual(out["count"], 1)
        item = out["items"][0]
        self.assertEqual(item["fcode"], "000001")
        self.assertEqual(item["state"], "holdings_unknown")
        self.assertIn("convertible", item["unknown_constraints"])
        conv = next(c for c in item["constraints"] if c["name"] == "convertible")
        self.assertAlmostEqual(conv["known_lb"], 0.0, places=4)
        self.assertAlmostEqual(conv["upper_bound"], 65.0, places=4)

    def test_unknown_run_raises(self):
        with self.assertRaises(ValueError):
            R.pending(self.conn, "nope")

    def test_no_run_returns_empty(self):
        self.conn.execute("DELETE FROM screen_run")
        self.conn.commit()
        out = R.pending(self.conn)
        self.assertEqual(out["count"], 0)
        self.assertEqual(out["reason"], "no_screen_run")


if __name__ == "__main__":
    unittest.main()
