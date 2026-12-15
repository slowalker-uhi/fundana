"""D-157 §4.3 数学边界反例：逐约束上下界必须覆盖所有可能曝险。

这些用例对应 Stage 6.23 任务书点名的反例类型：
  1. 同类多笔持仓必须合计（3% + 3% 转债 = 6% > 5% → 已知违规），不能取 max 误判通过；
  2. 排序披露（top5/top10）的未披露单券 ≤ 末位已披露 → top1 上界=下界；
  3. top10 上界 = 已披露合计 + min(未观测质量, (10-k)×末位权重)；
  4. 同一发行人多只券必须合计（36% > 25%）；
  5. 杠杆（债券占净比 >100%）时总质量上限取 alloc，不 clamp 到 100；
  6. 债券占净比缺失 → 上界未知（unknown），不能假定 100 或 0。
"""
import json
import pathlib
import sqlite3
import unittest

from fundana import holdings_evidence as H
from fundana import risk_gate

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
"""


def alloc_json(pct):
    return json.dumps({"series": [{"name": "债券占净比", "data": [pct]}]},
                      ensure_ascii=False)


class Base(unittest.TestCase):
    def setUp(self):
        self.conn = sqlite3.connect(":memory:")
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(SCHEMA)
        self.conn.executescript(MIG_0068.read_text(encoding="utf-8"))
        self.conn.executescript(MIG_0072.read_text(encoding="utf-8"))
        self.conn.execute("INSERT INTO fund VALUES('000001','测试','2020-01-01')")
        self.conn.execute("INSERT INTO fund_style VALUES('000001','bond_pure')")

    def tearDown(self):
        self.conn.close()

    def alloc(self, pct):
        self.conn.execute("INSERT INTO src_pzd_profile VALUES(?,?,?)",
                          ("000001", "2026-09-30", alloc_json(pct)))

    def rows(self, rows, period="2026Q3"):
        self.conn.executemany(
            "INSERT INTO fund_holding_bond VALUES(?,?,?,?,?,?)",
            [("000001", period, b, n, p, c) for b, n, p, c in rows])

    def identity(self, code, name, issuer, bond_type="credit"):
        self.conn.execute(
            "INSERT INTO fund_holding_bond_identity(bond_code, bond_name, issuer,"
            " bond_type, identity_state, source, updated_at) VALUES(?,?,?,?,?,?,?)",
            (code, name, issuer, bond_type, "resolved", "test", "2026-12-13"))

    def el(self, **kw):
        return H.eligibility(self.conn, "000001", "2026-12-13", kind=risk_gate.bond_kind,
                             **kw)

    @staticmethod
    def c(el, name):
        return next(x for x in el["constraints"] if x["name"] == name)


class ClassSumTest(Base):
    def test_two_convertible_rows_sum_to_violation(self):
        self.alloc(60.0)
        self.rows([("CB01", "兴业转债", 3.0, "convertible"),
                   ("CB02", "浦发转债", 3.0, "convertible"),
                   ("R01", "24国开01", 10.0, "rate")])
        el = self.el()
        conv = self.c(el, "convertible")
        self.assertAlmostEqual(conv["known_lb"], 6.0, places=4)   # 合计，不是 max=3
        self.assertEqual(conv["verdict"], H.VERDICT_VIOLATION)
        self.assertEqual(el["state"], H.HOLDINGS_VIOLATION)


class RankedDisclosureTest(Base):
    def test_top5_top1_upper_equals_lower(self):
        self.alloc(60.0)
        self.rows([("R01", "24国开01", 12.0, "rate"),
                   ("R02", "24国开02", 10.0, "rate"),
                   ("R03", "24国开03", 8.0, "rate"),
                   ("R04", "24国开04", 6.0, "rate"),
                   ("R05", "24国开05", 4.0, "rate")])
        el = self.el()
        top1 = self.c(el, "top1")
        self.assertAlmostEqual(top1["known_lb"], 12.0, places=4)
        self.assertAlmostEqual(top1["upper_bound"], 12.0, places=4)  # 排序披露：未披露≤末位
        top10 = self.c(el, "top10")
        # lb=40；未观测=60-40=20；剩余名额 5 × 末位 4 = 20 → ub = 40 + min(20,20)=60
        self.assertAlmostEqual(top10["known_lb"], 40.0, places=4)
        self.assertAlmostEqual(top10["upper_bound"], 60.0, places=4)

    def test_top10_full_slots_no_extra_bound(self):
        self.alloc(60.0)
        rows = [("R%02d" % i, "24国开%02d" % i, 10.0 - i, "rate") for i in range(10)]
        self.rows(rows)          # 10 行，合计 55
        el = self.el()
        top10 = self.c(el, "top10")
        self.assertAlmostEqual(top10["known_lb"], 55.0, places=4)
        self.assertAlmostEqual(top10["upper_bound"], 55.0, places=4)  # 名额已满

    def test_ranked_tightening_does_not_apply_to_full_scope(self):
        self.alloc(60.0)
        rows = [("R%02d" % i, "24国开%02d" % i, 4.0, "rate") for i in range(16)]
        self.rows(rows)          # 16 行合计 64 > alloc → unobserved=0，scope 判 full
        el = self.el()
        top1 = self.c(el, "top1")
        self.assertAlmostEqual(top1["known_lb"], 4.0, places=4)
        self.assertAlmostEqual(top1["upper_bound"], 4.0, places=4)


class IssuerAndLeverageTest(Base):
    def test_same_issuer_multiple_bonds_sum(self):
        self.alloc(60.0)
        self.rows([("C01", "24某城投MTN001", 26.0, "credit"),
                   ("C02", "24某城投MTN002", 10.0, "credit")])
        self.identity("C01", "24某城投MTN001", "某城投集团")
        self.identity("C02", "24某城投MTN002", "某城投集团")
        el = self.el()
        issuer = self.c(el, "credit_issuer")
        self.assertAlmostEqual(issuer["known_lb"], 36.0, places=4)
        self.assertEqual(issuer["verdict"], H.VERDICT_VIOLATION)

    def test_leverage_over_100_does_not_clamp(self):
        self.alloc(130.0)        # 债券占净比 130%（杠杆）
        self.rows([("R%02d" % i, "24国开%02d" % i, 5.0, "rate") for i in range(10)])
        el = self.el()
        top10 = self.c(el, "top10")
        # lb=50, unobserved=130-50=80, 名额已满 → 排序披露下 top10 ub=50
        self.assertAlmostEqual(top10["known_lb"], 50.0, places=4)
        conv = self.c(el, "convertible")
        # 未知质量 = 80 → 上界 = min(130, 0+80) = 80，不能被 clamp 到 100 以内
        self.assertAlmostEqual(conv["upper_bound"], 80.0, places=4)

    def test_missing_alloc_makes_bound_unknown(self):
        # 没有债券占净比 → 未观测质量未知 → 不能假设 0 或 100
        self.rows([("R01", "24国开01", 12.0, "rate")])
        el = self.el()
        conv = self.c(el, "convertible")
        self.assertIsNone(conv["upper_bound"])
        self.assertEqual(conv["verdict"], H.VERDICT_UNKNOWN)
        self.assertEqual(conv["reason"], "unbounded_unknown_mass")


if __name__ == "__main__":
    unittest.main()
