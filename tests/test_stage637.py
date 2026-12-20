# -*- coding: utf-8 -*-
"""Stage 6.37 回归：冻结持仓待核、报告断行/地方政府债解析、分榜变化范围。"""
from __future__ import annotations

import json
import sqlite3
import unittest

from fundana.api import changes as changes_mod
from fundana.report_evidence import parse_allocation
from fundana.screen import holdings_review as review_mod


def _section(rows):
    body = " ".join("%d %s %s %s" % (i + 1, n, a, b) for i, (n, a, b) in enumerate(rows))
    return ("5.4 报告期末按债券品种分类的债券投资组合 序号 债券品种 公允价值(元) "
            "占基金资产净值比例（％） " + body +
            " 5.5 报告期末按公允价值占基金资产净值比例大小排序的前五名债券投资明细")


class ReportAllocationStage637Test(unittest.TestCase):
    def test_broken_cjk_whitespace_and_local_government_bond(self):
        text = _section([
            ("国家债券", "59,977,816.55", "1.64"), ("央行票据", "-", "-"),
            ("金融债券", "1,543,673,007.94", "42.23"),
            ("其中：政策 性金融债", "1,543,673,007.94", "42.23"),
            ("企业债券", "-", "-"), ("企业短期融资券", "-", "-"),
            ("中期票据", "-", "-"), ("可转债（可交 换债）", "-", "-"),
            ("同业存单", "-", "-"), ("地 方政府债", "1,696,189,638.52", "46.40"),
            ("其 他", "-", "-"), ("合 计", "3,299,840,463.01", "90.26")])
        r = parse_allocation(text)
        self.assertTrue(r["complete"], r["errors"])
        self.assertAlmostEqual(r["policy_financial_pct"], 42.23, places=2)
        self.assertAlmostEqual(r["local_government_pct"], 46.40, places=2)
        self.assertTrue(r["local_government_disclosed"])
        self.assertTrue(r["convertible_disclosed"])
        self.assertAlmostEqual(r["non_rate_upper_pct"], 0.0, places=4)

    def test_missing_policy_row_is_incomplete_not_silently_zero(self):
        text = _section([
            ("国家债券", "10", "10"), ("央行票据", "-", "-"),
            ("金融债券", "80", "80"), ("企业债券", "-", "-"),
            ("企业短期融资券", "-", "-"), ("中期票据", "-", "-"),
            ("可转债（可交换债）", "-", "-"), ("同业存单", "-", "-"),
            ("其他", "-", "-"), ("合计", "90", "90")])
        r = parse_allocation(text)
        self.assertFalse(r["complete"])
        self.assertIn("policy_financial", ",".join(r["errors"]))
        self.assertIsNone(r["non_rate_upper_pct"])


class FrozenHoldingsReviewStage637Test(unittest.TestCase):
    def setUp(self):
        self.conn = sqlite3.connect(":memory:")
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript("""
        CREATE TABLE fund(fcode TEXT PRIMARY KEY, name TEXT);
        CREATE TABLE screen_run(run_id TEXT PRIMARY KEY, created_at TEXT, nav_as_of TEXT,
          metric_as_of TEXT, formula_contract TEXT, screen_contract TEXT);
        CREATE TABLE screen_decision(run_id TEXT, fcode TEXT, layer_reached TEXT,
          passed INTEGER, reason_codes_json TEXT, style_code TEXT, risk_json TEXT);
        INSERT INTO screen_run VALUES('r1','2026-12-20T11:00:00+08:00','2026-12-18',
          '2026-12-18','c','s');
        INSERT INTO fund VALUES('000001','待核样本'),('000002','申购淘汰'),('000003','已知超限');
        """)
        hel = {"state": "holdings_unknown", "label": "持仓待核",
               "holdings_scope": "top5", "holdings_coverage_pct": 21.4,
               "report_period": "2026Q3", "unknown_constraints": ["credit_issuer"],
               "violated_constraints": [], "limited_constraints": [],
               "constraints": [{"name": "credit_issuer", "limit": 25.0, "known_lb": 0.0,
                                "upper_bound": 45.29, "verdict": "unknown",
                                "reason": "unknown_mass_may_exceed_limit"}]}
        viol = dict(hel, state="holdings_violation", unknown_constraints=["convertible"],
                    violated_constraints=["top1"], label="持仓风险已知超限")
        rows = [
            ("r1", "000001", "L8H", 0, json.dumps(["holdings_unknown:credit_issuer"]),
             "bond_pure", json.dumps({"holdings_eligibility": hel})),
            ("r1", "000002", "L2", 0, json.dumps(["buyable_confirmed_no",
                                                   "holdings_unknown:credit_issuer"]),
             "bond_pure", json.dumps({"holdings_eligibility": hel})),
            ("r1", "000003", "L8H", 0, json.dumps(["holdings_violation:top1",
                                                    "holdings_unknown:convertible"]),
             "bond_pure", json.dumps({"holdings_eligibility": viol})),
        ]
        self.conn.executemany("INSERT INTO screen_decision VALUES(?,?,?,?,?,?,?)", rows)
        self.conn.commit()

    def test_frozen_review_uses_final_layer_and_frozen_state(self):
        out = review_mod.pending(self.conn, "r1", limit=10)
        self.assertEqual(out["source"], "frozen")
        self.assertEqual(out["basis"], "frozen_decision")
        self.assertEqual(out["total"], 1)
        self.assertEqual(out["count"], 1)
        self.assertEqual(out["prefix_rows_scanned"], 3)
        self.assertEqual(out["prefix_outside_final"], 2)
        item = out["items"][0]
        self.assertEqual(item["fcode"], "000001")
        self.assertEqual(item["state"], "holdings_unknown")
        self.assertEqual(item["unknown_constraints"], ["credit_issuer"])
        self.assertEqual(item["basis"], "frozen_decision")
        self.assertAlmostEqual(item["constraints"][0]["upper_bound"], 45.29, places=2)


class ChangesBoardScopeStage637Test(unittest.TestCase):
    def setUp(self):
        self.conn = sqlite3.connect(":memory:")
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript("""
        CREATE TABLE publication(publication_id TEXT, run_id TEXT, generation INTEGER,
          nav_as_of TEXT, metric_as_of TEXT, created_at TEXT, status TEXT);
        CREATE TABLE screen_run(run_id TEXT, board_trim_json TEXT);
        CREATE TABLE screen_pick(run_id TEXT, board TEXT, rank INTEGER, fcode TEXT,
          formal_score REAL);
        CREATE TABLE fund(fcode TEXT, name TEXT);
        CREATE TABLE fund_style(fcode TEXT, style_code TEXT);
        CREATE TABLE screen_decision(run_id TEXT, fcode TEXT, passed INTEGER,
          layer_reached TEXT, reason_codes_json TEXT, style_code TEXT);
        INSERT INTO publication VALUES('p1','run1',1,'2026-12-17','2026-12-17','t1','committed');
        INSERT INTO publication VALUES('p2','run2',2,'2026-12-18','2026-12-18','t2','committed');
        INSERT INTO screen_run VALUES('run2', NULL);
        INSERT INTO fund VALUES('f1','稳健持有'),('f2','稳健退出'),('f3','增强持有'),('f4','增强合格未展示');
        INSERT INTO fund_style VALUES('f1','bond_rate'),('f2','bond_rate'),
          ('f3','bond_secondary_enhanced'),('f4','bond_secondary_enhanced');
        INSERT INTO screen_pick VALUES('run1','bond_stable',1,'f1',80);
        INSERT INTO screen_pick VALUES('run1','bond_stable',2,'f2',70);
        INSERT INTO screen_pick VALUES('run2','bond_stable',1,'f1',81);
        INSERT INTO screen_pick VALUES('run2','bond_enhanced',1,'f3',82);
        INSERT INTO screen_decision VALUES('run2','f1',1,'L9','[]','bond_rate');
        INSERT INTO screen_decision VALUES('run2','f2',0,'L8H',
          '["holdings_unknown:credit_issuer"]','bond_rate');
        INSERT INTO screen_decision VALUES('run2','f3',1,'L9','[]','bond_secondary_enhanced');
        INSERT INTO screen_decision VALUES('run2','f4',1,'L9','[]','bond_secondary_enhanced');
        """)
        self.conn.commit()

    def test_enhanced_scope_excludes_stable_hidden_and_exited(self):
        out = changes_mod.ranking_changes(self.conn, "c", board="bond_enhanced")
        self.assertEqual(out["board"], "bond_enhanced")
        self.assertEqual(out["counts"]["formal"], 1)
        self.assertEqual(out["counts"]["exited"], 0)
        self.assertEqual([x["fcode"] for x in out["passed_hidden"]], ["f4"])
        self.assertEqual(out["passed_hidden"][0]["board"], "bond_enhanced")

    def test_stable_scope_keeps_exited_and_filters_hidden(self):
        out = changes_mod.ranking_changes(self.conn, "c", board="bond_stable")
        self.assertEqual([x["fcode"] for x in out["changes"] if x["change"] == "exited"],
                         ["f2"])
        self.assertEqual(out["counts"]["passed_hidden"], 0)


if __name__ == "__main__":
    unittest.main()
