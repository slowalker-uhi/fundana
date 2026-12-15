"""D-157 逐约束持仓证据：真实案例矩阵（Stage 6.22 §4.2）。

这些用例对应任务书要求的反例类型，而不是"多写几个测试"：
  1. 部分披露但上界可靠满足 → 允许正式，标 limited（不再一律 insufficient）；
  2. 已知超限 → known_violation，可复现到具体约束与数值；
  3. 未披露质量可能超限 → unknown，进观察池，不占正式榜位；
  4. 发行人集中度单独成条（身份可归因时才计算，未知不并入 credit）；
  5. 风格没有这条硬门 → not_applicable，不是 unknown、也不是 0；
  6. 完全无持仓 → no_data，不能冒充通过。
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


def alloc_json(pct: float) -> str:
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

    def alloc(self, pct: float, code: str = "000001"):
        self.conn.execute("INSERT INTO src_pzd_profile VALUES(?,?,?)",
                          (code, "2026-09-30", alloc_json(pct)))

    def rows(self, rows, code: str = "000001", period: str = "2026Q3"):
        self.conn.executemany(
            "INSERT INTO fund_holding_bond VALUES(?,?,?,?,?,?)",
            [(code, period, b, n, p, c) for b, n, p, c in rows])

    def identity(self, bond_code, bond_name, issuer, bond_type="credit"):
        self.conn.execute(
            "INSERT INTO fund_holding_bond_identity(bond_code, bond_name, issuer,"
            " bond_type, identity_state, source, updated_at)"
            " VALUES(?,?,?,?,?,?,?)",
            (bond_code, bond_name, issuer, bond_type, "resolved", "test", "2026-12-13"))


class PartialBoundTest(Base):
    def test_partial_disclosure_with_reliable_bound_is_allowed(self):
        self.alloc(60.0)
        self.rows([("R%02d" % i, "24国开%02d" % i, 5.8, "rate") for i in range(10)])
        el = H.eligibility(self.conn, "000001", "2026-12-13", kind=risk_gate.bond_kind)
        self.assertTrue(el["qualified"], el["reasons"])
        self.assertEqual(el["state"], H.HOLDINGS_LIMITED)
        self.assertIn("有限披露", el["label"])
        conv = next(c for c in el["constraints"] if c["name"] == "convertible")
        self.assertEqual(conv["verdict"], H.VERDICT_LIMITED)
        self.assertAlmostEqual(conv["known_lb"], 0.0, places=4)
        self.assertAlmostEqual(conv["upper_bound"], 2.0, places=4)

    def test_known_convertible_violation(self):
        self.alloc(60.0)
        rows = [("R%02d" % i, "24国开%02d" % i, 5.0, "rate") for i in range(8)]
        rows += [("CB01", "兴业转债", 8.0, "convertible")]
        self.rows(rows)
        el = H.eligibility(self.conn, "000001", "2026-12-13", kind=risk_gate.bond_kind)
        self.assertFalse(el["qualified"])
        self.assertEqual(el["state"], H.HOLDINGS_VIOLATION)
        self.assertIn("holdings_violation:convertible", el["reasons"])
        conv = next(c for c in el["constraints"] if c["name"] == "convertible")
        self.assertEqual(conv["verdict"], H.VERDICT_VIOLATION)
        self.assertAlmostEqual(conv["known_lb"], 8.0, places=4)
        self.assertEqual(conv["limit"], 5.0)

    def test_unobservable_mass_is_unknown_not_zero(self):
        self.alloc(95.0)
        self.rows([("R%02d" % i, "24国开%02d" % i, 6.0, "rate") for i in range(5)])
        el = H.eligibility(self.conn, "000001", "2026-12-13", kind=risk_gate.bond_kind)
        self.assertFalse(el["qualified"])
        self.assertEqual(el["state"], H.HOLDINGS_UNKNOWN)
        conv = next(c for c in el["constraints"] if c["name"] == "convertible")
        self.assertEqual(conv["verdict"], H.VERDICT_UNKNOWN)
        # 上界 = 未观测 65% + 身份未知 0
        self.assertAlmostEqual(conv["upper_bound"], 65.0, places=4)


class IssuerConcentrationTest(Base):
    def test_issuer_bound_uses_only_attributable_rows(self):
        self.alloc(60.0)
        self.rows([("C01", "24某城投MTN001", 26.0, "credit"),
                   ("C02", "24某城投MTN002", 10.0, "credit"),
                   ("R01", "24国开01", 22.0, "rate")])
        self.identity("C01", "24某城投MTN001", "某城投集团")
        self.identity("C02", "24某城投MTN002", "某城投集团")
        el = H.eligibility(self.conn, "000001", "2026-12-13", kind=risk_gate.bond_kind)
        issuer = next(c for c in el["constraints"] if c["name"] == "credit_issuer")
        self.assertEqual(issuer["verdict"], H.VERDICT_VIOLATION)
        self.assertAlmostEqual(issuer["known_lb"], 36.0, places=4)   # 同一发行人合计
        self.assertIn("holdings_violation:credit_issuer", el["reasons"])

    def test_unknown_issuer_is_not_credit(self):
        self.alloc(60.0)
        self.rows([("X01", "18进出10", 10.0, "other")])
        el = H.eligibility(self.conn, "000001", "2026-12-13", kind=risk_gate.bond_kind)
        issuer = next(c for c in el["constraints"] if c["name"] == "credit_issuer")
        self.assertEqual(issuer["known_lb"], 0.0)      # 无法归因 → 下界 0，不并入 credit
        # 未观测 50% 可能集中在一个发行人 → 上界 60% > 25%，只能 unknown
        self.assertEqual(issuer["verdict"], H.VERDICT_UNKNOWN)
        self.assertEqual(el["state"], H.HOLDINGS_UNKNOWN)


class NotApplicableTest(Base):
    def test_rate_like_style_has_no_convertible_gate(self):
        self.alloc(60.0)
        self.rows([("R%02d" % i, "24国开%02d" % i, 5.8, "rate") for i in range(10)])
        el = H.eligibility(self.conn, "000001", "2026-12-13", kind=risk_gate.bond_kind,
                           limits={"convertible_block": float("inf"),
                                   "credit_issuer_block": float("inf"),
                                   "credit_top3_block": float("inf")})
        conv = next(c for c in el["constraints"] if c["name"] == "convertible")
        self.assertEqual(conv["verdict"], H.VERDICT_NA)
        self.assertTrue(el["qualified"], el["reasons"])


class NoHoldingsTest(Base):
    def test_no_disclosure_is_no_data(self):
        self.alloc(60.0)
        el = H.eligibility(self.conn, "000001", "2026-12-13", kind=risk_gate.bond_kind)
        self.assertFalse(el["qualified"])
        self.assertEqual(el["state"], H.HOLDINGS_NO_DATA)
        self.assertTrue(all(c["verdict"] in (H.VERDICT_UNKNOWN, H.VERDICT_NA)
                            for c in el["constraints"]))


if __name__ == "__main__":
    unittest.main()
