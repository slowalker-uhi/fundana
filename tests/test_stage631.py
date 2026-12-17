# -*- coding: utf-8 -*-
"""Stage 6.31：持仓跨季度污染修复、债券分类与目标日补采优先级的回归测试。"""
from __future__ import annotations

import gzip
import hashlib
import sqlite3
import unittest

from fundana import holdings_repair
from fundana.fetch.parsers import parse_zqcc
from fundana.fuse.style import classify_bond_name


def _raw_text() -> str:
    return (
        'var apidata={ content:"'
        "<div class='boxitem'>2026年3季度债券投资明细<table>"
        "<tr><td>1</td><td>110209</td><td>11国开09</td><td>9.47</td><td>100</td></tr>"
        "</table></div>"
        "<div class='boxitem'>2026年2季度债券投资明细<table>"
        "<tr><td>1</td><td>200012</td><td>20附息国债12</td><td>9.13</td><td>100</td></tr>"
        "</table></div>"
        '", arryear:[2026]};'
    )


def _db(raw: str):
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript("""
    CREATE TABLE raw_object(sha256 TEXT PRIMARY KEY, bytes_gz BLOB, fetched_at TEXT);
    CREATE TABLE fetch_log(source_id TEXT, key TEXT, business_ok INTEGER, raw_sha256 TEXT);
    CREATE TABLE src_zqcc_holding(code TEXT, report_period TEXT, observed_at TEXT,
        bond_code TEXT, bond_name TEXT, pct_nav REAL, market_value_wan REAL, raw_sha256 TEXT);
    CREATE TABLE fund_holding_bond(fcode TEXT, report_period TEXT, bond_code TEXT,
        bond_name TEXT, pct_nav REAL, market_value_wan REAL, bond_class TEXT, raw_sha256 TEXT,
        PRIMARY KEY(fcode, report_period, bond_code));
    CREATE TABLE fund_holding_disclosure(fcode TEXT, report_period TEXT, scope TEXT,
        n_holdings INTEGER, sum_pct REAL, bond_alloc_pct REAL, observed_at TEXT,
        first_seen_at TEXT, raw_sha256 TEXT, basis TEXT, determined_at TEXT,
        scope_class TEXT, depth_class TEXT, items_count INTEGER, coverage_pct REAL,
        available_at TEXT, content_hash TEXT, version INTEGER, source TEXT, legacy INTEGER,
        PRIMARY KEY(fcode, report_period));
    CREATE TABLE fund_holding_disclosure_version(id INTEGER PRIMARY KEY AUTOINCREMENT,
        fcode TEXT, report_period TEXT, scope TEXT, n_holdings INTEGER, sum_pct REAL,
        bond_alloc_pct REAL, observed_at TEXT, raw_sha256 TEXT, revision_reason TEXT,
        prev_json TEXT, recorded_at TEXT, scope_class TEXT, depth_class TEXT,
        items_count INTEGER, coverage_pct REAL, available_at TEXT, content_hash TEXT,
        version INTEGER, source TEXT);
    """)
    sha = hashlib.sha256(raw.encode("utf-8")).hexdigest()
    conn.execute("INSERT INTO raw_object VALUES(?,?,?)",
                 (sha, gzip.compress(raw.encode("utf-8")), "2026-10-31T15:00:00+08:00"))
    conn.execute("INSERT INTO fetch_log VALUES(?,?,?,?)",
                 ("em_zqcc", "010803", 1, sha))
    # 当前 canonical 被跨季度污染：Q3 混入 Q2 的 200012，且 110209 被误标 convertible。
    for table, extra in (("src_zqcc_holding", ""),
                         ("fund_holding_bond", ", bond_class")):
        if table == "src_zqcc_holding":
            conn.executemany(
                "INSERT INTO src_zqcc_holding VALUES(?,?,?,?,?,?,?,?)",
                [("010803", "2026Q3", "2026-10-31T15:00:00+08:00", "110209", "11国开09",
                  9.47, 100, sha),
                 ("010803", "2026Q3", "2026-10-31T15:00:00+08:00", "200012", "20附息国债12",
                  9.13, 100, sha)])
        else:
            conn.executemany(
                "INSERT INTO fund_holding_bond VALUES(?,?,?,?,?,?,?,?)",
                [("010803", "2026Q3", "110209", "11国开09", 9.47, 100, "convertible", sha),
                 ("010803", "2026Q3", "200012", "20附息国债12", 9.13, 100, "rate", sha)])
    conn.commit()
    return conn, sha


class HoldingsRepairTest(unittest.TestCase):
    def test_classify_bond_name_prefers_name_over_code_prefix(self):
        self.assertEqual(classify_bond_name("11国开09", "110209"), "rate")
        self.assertEqual(classify_bond_name("23兴城投资GN001B", "132380049"), "credit")
        self.assertEqual(classify_bond_name("25南京地铁GN001", "132580007"), "other")
        self.assertEqual(classify_bond_name("柳工转2", "127084.SZ"), "convertible")
        self.assertEqual(classify_bond_name("21建设银行二级01", "2128025"), "credit")

    def test_parse_zqcc_blocks_keep_period_rows_separate(self):
        parsed = parse_zqcc(_raw_text())
        self.assertEqual([b["period"] for b in parsed["blocks"]], ["2026Q3", "2026Q2"])
        self.assertEqual(parsed["blocks"][0]["rows"][0]["bond_code"], "110209")
        self.assertEqual(parsed["blocks"][1]["rows"][0]["bond_code"], "200012")

    def test_repair_from_raw_replaces_contaminated_period_and_ledger(self):
        conn, sha = _db(_raw_text())
        dry = holdings_repair.repair_from_raw(conn, dry_run=True)
        self.assertEqual(dry["mismatched"], 1)
        self.assertEqual(conn.execute("SELECT COUNT(*) FROM src_zqcc_holding").fetchone()[0], 2)
        out = holdings_repair.repair_from_raw(conn)
        self.assertEqual(out["src_replaced"], 1)
        self.assertEqual(out["canonical_replaced"], 1)
        self.assertEqual(out["ledger_written"], 1)
        rows = list(conn.execute(
            "SELECT bond_code, bond_class FROM fund_holding_bond"
            " WHERE fcode='010803' AND report_period='2026Q3'"))
        self.assertEqual([(r[0], r[1]) for r in rows], [("110209", "rate")])
        src = [tuple(r) for r in conn.execute(
            "SELECT bond_code, raw_sha256 FROM src_zqcc_holding"
            " WHERE code='010803' AND report_period='2026Q3'")]
        self.assertEqual(src, [("110209", sha)])
        self.assertEqual(conn.execute(
            "SELECT COUNT(*) FROM fund_holding_disclosure_version").fetchone()[0], 1)
        again = holdings_repair.repair_from_raw(conn)
        self.assertEqual(again["mismatched"], 0)


if __name__ == "__main__":
    unittest.main()
