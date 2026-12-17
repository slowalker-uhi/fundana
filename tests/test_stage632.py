# -*- coding: utf-8 -*-
"""Stage 6.32：定期报告债券分类解析、持仓修复 SHA 校验与日期证据。"""
from __future__ import annotations

import gzip
import hashlib
import sqlite3
import unittest

from fundana.report_evidence import parse_allocation, parse_report_period
from fundana import holdings_repair


def _section(rows: list[tuple[str, str, str]]) -> str:
    body = " ".join("%d %s %s %s" % (i + 1, n, a, b) for i, (n, a, b) in enumerate(rows))
    return ("5.4 报告期末按债券品种分类的债券投资组合 序号 债券品种 公允价值(元) "
            "占基金资产净值比例（％） " + body + " 5.5 报告期末按公允价值占基金资产净值比例大小排序的前五名债券投资明细")


class ReportEvidenceTest(unittest.TestCase):
    def test_period_parser(self):
        self.assertEqual(parse_report_period("天弘庆享债券型发起式证券投资基金2026年第3季度报告"), "2026Q3")
        self.assertEqual(parse_report_period("XX基金2026年中期报告"), "2026Q2")

    def test_010803_style_bond_allocation(self):
        text = _section([
            ("国家债券", "367,210,536.20", "21.45"), ("央行票据", "-", "-"),
            ("金融债券", "1,243,214,915.07", "72.62"),
            ("其中：政策性金融债", "1,071,597,397.27", "62.60"),
            ("企业债券", "-", "-"), ("企业短期融资券", "-", "-"),
            ("中期票据", "-", "-"), ("可转债（可交换债）", "-", "-"),
            ("同业存单", "-", "-"), ("其他", "-", "-"),
            ("合计", "1,610,425,451.27", "94.07")])
        r = parse_allocation(text)
        self.assertTrue(r["complete"])
        self.assertEqual(r["convertible_disclosed"], True)
        self.assertEqual(r["convertible_pct"], 0.0)
        self.assertAlmostEqual(r["non_rate_upper_pct"], 10.02, places=2)

    def test_003167_convertible_and_policy_subitem(self):
        text = _section([
            ("国家债券", "20,151,740.52", "1.98"), ("央行票据", "-", "-"),
            ("金融债券", "925,520,342.49", "90.74"),
            ("其中：政策性金融债", "925,520,342.49", "90.74"),
            ("企业债券", "-", "-"), ("企业短期融资券", "-", "-"),
            ("中期票据", "-", "-"), ("可转债（可交换债）", "41,228,203.32", "4.04"),
            ("同业存单", "-", "-"), ("其他", "32,466,311.48", "3.18"),
            ("合计", "1,019,366,597.81", "99.95")])
        r = parse_allocation(text)
        self.assertTrue(r["complete"])
        self.assertEqual(r["convertible_pct"], 4.04)
        self.assertAlmostEqual(r["non_rate_upper_pct"], 7.23, places=2)


class RawIntegrityTest(unittest.TestCase):
    def test_raw_blocks_rejects_sha_mismatch(self):
        conn = sqlite3.connect(":memory:")
        conn.row_factory = sqlite3.Row
        conn.execute("CREATE TABLE raw_object(sha256 TEXT, bytes_gz BLOB, fetched_at TEXT)")
        body = b"not-a-valid-report"
        conn.execute("INSERT INTO raw_object VALUES(?,?,?)",
                     ("0" * 64, gzip.compress(body), "2026-10-31T00:00:00+08:00"))
        with self.assertRaises(ValueError):
            holdings_repair._raw_blocks(conn, "0" * 64, {})


if __name__ == "__main__":
    unittest.main()
