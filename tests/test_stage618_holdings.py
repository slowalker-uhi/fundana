"""D-120/F-110：持仓披露深度、版本、债券身份证据 —— 证据不足要隔离资格。

与 test_stage617（口径台账初版）的分工：617 守"缺失不等于 0"，本文件守
"证据不足不等于通过"：top5/top10 截断、同报告期多版本、债券身份未闭环，
都必须让资格变 insufficient，而不是只挂一个 warn 旗标。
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

ALLOC = json.dumps({"series": [
    {"name": "股票占净比", "data": [0.0]},
    {"name": "债券占净比", "data": [95.59]},
    {"name": "现金占净比", "data": [0.0]},
]}, ensure_ascii=False)

# 016662 的真实形状：Q3 只披露 5 行、合计 20.68%。
TOP5_ROWS = [("240001", "23国债01", 6.12, "rate"),
             ("102000", "23工行二级资本债01", 4.90, "credit"),
             ("102001", "24建行二级资本债02", 4.05, "credit"),
             ("102002", "24农行永续债01", 3.20, "credit"),
             ("102003", "24中信银行二级01", 2.41, "credit")]

# 472007 2026Q3 真实五行：前四只政金债 37.76%，第 5 只 18进出10 6.99% 身份未闭环。
ROWS_472007 = [("09250432", "25农发清发32", 11.89, "rate"),
               ("092318001", "23农发清发01", 9.71, "rate"),
               ("09260202", "26国开清发02", 9.16, "rate"),
               ("180205", "18国开05", 7.00, "rate"),
               ("180310", "18进出10", 6.99, "other")]


def full_rows(total: float = 96.0, n: int = 20):
    """完整披露样本：n 行，全部身份可判（政金债 + 中期票据），合计 total。"""
    half = n // 2
    rate_each = round(total * 0.52 / half, 2)
    credit_each = round((total - rate_each * half) / (n - half), 2)
    rows = [("R%03d" % i, "24国开%02d" % i, rate_each, "rate") for i in range(half)]
    rows += [("C%03d" % i, "24城投公司MTN%03d" % i, credit_each, "credit")
             for i in range(n - half)]
    return rows


class Base(unittest.TestCase):
    def setUp(self):
        self.conn = sqlite3.connect(":memory:")
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(SCHEMA)
        self.conn.executescript(MIG_0068.read_text(encoding="utf-8"))
        self.conn.executescript(MIG_0072.read_text(encoding="utf-8"))

    def tearDown(self):
        self.conn.close()

    def fund(self, code="016662", style="bond_pure", estab="2020-01-01", alloc=None):
        self.conn.execute("INSERT INTO fund VALUES(?,?,?)", (code, "测试纯债", estab))
        self.conn.execute("INSERT INTO fund_style VALUES(?,?)", (code, style))
        if alloc is not None:
            self.conn.execute("INSERT INTO src_pzd_profile VALUES(?,?,?)",
                              (code, "2026-09-30", alloc))

    def rows(self, rows, code="016662", period="2026Q3"):
        self.conn.executemany(
            "INSERT INTO fund_holding_bond VALUES(?,?,?,?,?,?)",
            [(code, period, b, n, p, c) for b, n, p, c in rows])


class Top5ScopeTest(Base):
    """① top5 截断：没有任何风险信号，也不许通过 —— 证据不足即隔离。"""

    def test_top5_is_insufficient_not_pass(self):
        self.fund(alloc=ALLOC)
        self.rows(TOP5_ROWS)
        hr = risk_gate.holdings_risk(self.conn, "016662", "2026-12-13")
        # 先证明"旧口径下看起来毫无风险"：集中度/信用/转债全部在阈值内。
        self.assertLess(hr["top1_pct"], risk_gate.PURE_TOP1_BLOCK)
        self.assertLess(hr["credit_issuer_top_pct"], risk_gate.PURE_CREDIT_ISSUER_BLOCK)
        self.assertEqual(hr["convertible_pct"], 0.0)

        el = H.eligibility(self.conn, "016662", "2026-12-13", kind=risk_gate.bond_kind)
        self.assertFalse(el["qualified"])
        # D-157：不再用"scope 不是 full"当结论，而是逐约束给出无法证明的原因。
        self.assertEqual(el["state"], H.HOLDINGS_UNKNOWN)
        self.assertIn("holdings_unknown:convertible", el["reasons"])
        self.assertEqual(el["holdings_scope"], H.SCOPE_TOP5)
        self.assertEqual(el["holdings_evidence_quality"], H.QUALITY_INSUFFICIENT)
        self.assertAlmostEqual(el["holdings_coverage_pct"], 20.68 / 95.59 * 100, places=2)
        self.assertIn("持仓待核", el["label"])
        self.assertEqual(el["detail"]["certified_absence"], False)
        # 转债下界 0、上界 = 未观测质量（95.59-20.68）+ 身份未知 0 → 远大于 5% 限值
        conv = next(c for c in el["constraints"] if c["name"] == "convertible")
        self.assertEqual(conv["verdict"], H.VERDICT_UNKNOWN)
        self.assertAlmostEqual(conv["known_lb"], 0.0, places=4)
        self.assertGreater(conv["upper_bound"], conv["limit"])

    def test_top10_is_insufficient(self):
        self.fund(alloc=ALLOC)
        self.rows(TOP5_ROWS + [("240009", "23国债09", 4.0, "rate"),
                               ("240010", "23国债10", 3.5, "rate"),
                               ("240011", "23国债11", 3.0, "rate"),
                               ("240012", "23国债12", 2.5, "rate"),
                               ("240013", "23国债13", 2.0, "rate")])
        el = H.eligibility(self.conn, "016662", "2026-12-13", kind=risk_gate.bond_kind)
        self.assertEqual(el["holdings_scope"], H.SCOPE_TOP10)
        self.assertIn("holdings_unknown:convertible", el["reasons"])
        self.assertFalse(el["qualified"])


class FullDisclosureTest(Base):
    """② 完整披露 20 条：正常参与资格判定（并给出可证伪的 0）。"""

    def test_full_disclosure_qualifies(self):
        self.fund(alloc=ALLOC)
        self.rows(full_rows(96.0, 20))
        ev = H.evidence(self.conn, "016662", "2026-12-13", kind=risk_gate.bond_kind,
                        bond_alloc_pct=95.59)
        self.assertEqual(ev["scope"], H.SCOPE_FULL)
        self.assertTrue(ev["certified_absence"])
        self.assertEqual(ev["classes"]["convertible"]["basis"], "complete")
        self.assertEqual(ev["classes"]["convertible"]["pct"], 0.0)
        self.assertEqual(ev["identity_unknown_pct"], 0.0)

        el = H.eligibility(self.conn, "016662", "2026-12-13", kind=risk_gate.bond_kind)
        self.assertTrue(el["qualified"], el["reasons"])
        self.assertEqual(el["state"], H.HOLDINGS_QUALIFIED)
        self.assertEqual(el["constraint_state"], H.HOLDINGS_QUALIFIED)
        self.assertIn(el["label"], ("持仓证据完整",))
        self.assertEqual(el["holdings_scope"], H.SCOPE_FULL)
        self.assertEqual(el["holdings_identity_state"], H.IDENTITY_STATE_RESOLVED)
        self.assertGreaterEqual(el["holdings_coverage_pct"], 95.0)
        self.assertEqual(el["items_count"], 20)


class VersionTest(Base):
    """③ 同报告期两版本：取 as_of 时点最新可用版本，并写明用的是哪一版。"""

    def _two_versions(self):
        self.fund(alloc=ALLOC)
        v1 = [("V1%02d" % i, "23国债%02d" % i, 5.10, "rate") for i in range(14)]
        self.rows(v1)
        r1 = H.record_disclosure(
            self.conn, "016662", "2026Q3", scope="partial_deep", n_holdings=14,
            sum_pct=71.40, bond_alloc_pct=95.59, observed_at="2026-10-25T09:00:00+08:00",
            available_at="2026-10-25T09:00:00+08:00", now="2026-10-25T09:00:00+08:00",
            source="snapshot")
        self.assertEqual(r1["version"], 1)
        self.conn.execute("DELETE FROM fund_holding_bond WHERE fcode='016662'")
        self.rows(TOP5_ROWS)
        r2 = H.record_disclosure(
            self.conn, "016662", "2026Q3", scope="top5", n_holdings=5,
            sum_pct=20.68, bond_alloc_pct=95.59, observed_at="2026-12-12T09:33:16+08:00",
            available_at="2026-12-12T09:33:16+08:00", now="2026-12-12T09:33:16+08:00",
            source="snapshot")
        self.assertEqual(r2["version"], 2)
        self.assertTrue(r2["revision"])
        return r1, r2

    def test_latest_version_wins_and_is_recorded(self):
        self._two_versions()
        ev = H.evidence(self.conn, "016662", "2026-12-13", kind=risk_gate.bond_kind,
                        bond_alloc_pct=95.59)
        self.assertEqual(ev["version"], 2)
        self.assertEqual(ev["version_state"], "match")
        self.assertTrue(str(ev["available_at"]).startswith("2026-12-12"))
        self.assertEqual(ev["scope"], H.SCOPE_TOP5)
        el = H.eligibility(self.conn, "016662", "2026-12-13", kind=risk_gate.bond_kind)
        self.assertEqual(el["version"], 2)
        self.assertEqual(el["available_at"], ev["available_at"])

    def test_rewrite_without_rebuildable_history_is_unavailable(self):
        # as_of 落在 v1 之后、v2 之前：那时只该看到 14 行/71.40%，但库里只剩 5 行，
        # 历史版本不可重建 —— 必须判 version_unavailable，不能拿新行冒充旧版。
        self._two_versions()
        ev = H.evidence(self.conn, "016662", "2026-11-01", kind=risk_gate.bond_kind,
                        bond_alloc_pct=95.59)
        self.assertEqual(ev["version"], 1)
        self.assertEqual(ev["version_state"], "mismatch")
        el = H.eligibility(self.conn, "016662", "2026-11-01", kind=risk_gate.bond_kind)
        self.assertIn("version_unavailable", el["reasons"])
        self.assertFalse(el["qualified"])

    def test_version_after_as_of_is_not_used(self):
        self._two_versions()
        # 2026-10-24 时 v1 还没到（available_at 10-25），更不该用 v2。
        ev = H.evidence(self.conn, "016662", "2026-10-24", kind=risk_gate.bond_kind,
                        bond_alloc_pct=95.59)
        self.assertFalse(ev["available"])


class IdentityTest(Base):
    """④ 身份 unknown：相关维度必须 insufficient_identity，且不许并进信用债。"""

    def _full_with_unknown(self):
        self.fund(alloc=ALLOC)
        rate = [("K%02d" % i, "24国开%02d" % i, 8.09, "rate") for i in range(10)]
        rate.append(("K10", "24农发10", 8.11, "rate"))
        self.rows(rate + [("180310", "18进出10", 6.99, "other")])   # 合计 96.00

    def test_unknown_bond_blocks_identity(self):
        self._full_with_unknown()
        ev = H.evidence(self.conn, "016662", "2026-12-13", kind=risk_gate.bond_kind,
                        bond_alloc_pct=95.59)
        self.assertEqual(ev["scope"], H.SCOPE_FULL)
        self.assertAlmostEqual(ev["identity_unknown_pct"], 6.99)
        self.assertEqual(ev["identity_state"], H.IDENTITY_STATE_BOUNDED)
        self.assertEqual(ev["classes"]["credit"]["pct"], 0.0)      # 不许写成信用债
        self.assertAlmostEqual(ev["classes"]["unknown"]["pct"], 6.99)

        el = H.eligibility(self.conn, "016662", "2026-12-13", kind=risk_gate.bond_kind)
        # 身份未知 6.99% 不能默认成 0：转债下界 0、上界 6.99% > 5% 限值 → 无法证明通过
        self.assertIn("holdings_unknown:convertible", el["reasons"])
        self.assertEqual(el["holdings_identity_state"], H.IDENTITY_STATE_BOUNDED)
        self.assertFalse(el["qualified"])
        self.assertEqual(el["state"], H.HOLDINGS_UNKNOWN)

    def test_resolved_identity_clears_insufficiency(self):
        self._full_with_unknown()
        # 0072 已把 180310 种成 unknown；人工核验后把该行升级为 resolved（真实流程）。
        self.conn.execute(
            "UPDATE fund_holding_bond_identity SET issuer='中国进出口银行',"
            " issuer_type='policy_bank', bond_type='rate', rating='AAA',"
            " identity_state='resolved', source='募集说明书', updated_at='2026-12-13'"
            " WHERE bond_code='180310' AND bond_name='18进出10'")
        self.assertEqual(self.conn.execute(
            "SELECT identity_state FROM fund_holding_bond_identity WHERE bond_code='180310'"
        ).fetchone()[0], "resolved")
        ev = H.evidence(self.conn, "016662", "2026-12-13", kind=risk_gate.bond_kind,
                        bond_alloc_pct=95.59)
        self.assertEqual(ev["identity_unknown_pct"], 0.0)
        self.assertAlmostEqual(ev["classes"]["rate"]["pct"], 96.0)
        el = H.eligibility(self.conn, "016662", "2026-12-13", kind=risk_gate.bond_kind)
        self.assertTrue(el["qualified"], el["reasons"])

    def test_registry_unknown_is_not_fuzzy_matched(self):
        # 名称里带"进出"（政金债常见写法）但没有登记，仍然算 unknown；
        # 只有登记/形态词/明确关键词才能定类。
        info = H.resolve_bond_identity(self.conn, "180310", "18进出10")
        self.assertEqual(info["state"], H.IDENTITY_UNKNOWN)
        self.assertIsNone(info["bond_type"])
        self.assertEqual(H.resolve_bond_identity(self.conn, "x", "24城投MTN001")["bond_type"],
                         "credit")
        self.assertEqual(H.resolve_bond_identity(self.conn, "y", "24国开05")["bond_type"],
                         "rate")
        self.assertEqual(H.resolve_bond_identity(self.conn, "z", "兴业转债")["bond_type"],
                         "convertible")


class Real472007Test(Base):
    """⑤ 真实样本：472007 五行 37.76% 政金债 + 6.99% 未分类。"""

    def test_472007_unknown_not_credit(self):
        self.fund(code="472007", style="bond_pure", alloc=json.dumps({"series": [
            {"name": "债券占净比", "data": [90.0]}]}, ensure_ascii=False))
        self.rows(ROWS_472007, code="472007")
        ev = H.evidence(self.conn, "472007", "2026-12-13", kind=risk_gate.bond_kind,
                        bond_alloc_pct=90.0)
        self.assertEqual(ev["scope"], H.SCOPE_TOP5)
        self.assertAlmostEqual(ev["sum_pct"], 44.75)
        self.assertAlmostEqual(ev["classes"]["rate"]["pct"], 37.76)
        self.assertAlmostEqual(ev["classes"]["unknown"]["pct"], 6.99)
        self.assertEqual(ev["classes"]["credit"]["pct"], 0.0)
        items = {x["bond_code"]: x for x in ev["identity_items"]}
        self.assertEqual(items["180310"]["state"], H.IDENTITY_UNKNOWN)
        self.assertEqual(items["180310"]["candidate_issuer"], "中国进出口银行")
        self.assertEqual(items["09250432"]["bond_type"], "rate")

        el = H.eligibility(self.conn, "472007", "2026-12-13", kind=risk_gate.bond_kind)
        self.assertFalse(el["qualified"])
        self.assertIn("holdings_unknown:convertible", el["reasons"])
        self.assertEqual(el["holdings_scope"], H.SCOPE_TOP5)
        self.assertEqual(el["holdings_identity_state"], H.IDENTITY_STATE_BOUNDED)

    def test_472007_rate_like_style_ignores_identity_worst_case(self):
        # 利率/指数类只查集中度：身份未知不可能翻转结论，不该被身份判死。
        self.fund(code="472007", style="bond_rate", alloc=json.dumps({"series": [
            {"name": "债券占净比", "data": [90.0]}]}, ensure_ascii=False))
        self.rows(ROWS_472007, code="472007")
        el = H.eligibility(self.conn, "472007", "2026-12-13", kind=risk_gate.bond_kind,
                           limits={"convertible_block": float("inf"),
                                   "credit_issuer_block": float("inf"),
                                   "credit_top3_block": float("inf")})
        # 利率类没有转债/信用集中度这两条硬门 → not_applicable，不是 unknown
        conv = next(c for c in el["constraints"] if c["name"] == "convertible")
        self.assertEqual(conv["verdict"], H.VERDICT_NA)
        # D-157 §4.3 排序披露收紧后：top1 上界=下界=11.89（≤25），
        # top10 上界 = 44.75 + min(未观测 45.25, 剩余 5 名额 × 末位 6.99=34.95) = 79.7 ≤ 90
        # → 有限披露但上界满足，qualified（limited），不再因 6.99% 身份未知被整只隔离。
        top1 = next(c for c in el["constraints"] if c["name"] == "top1")
        top10 = next(c for c in el["constraints"] if c["name"] == "top10")
        self.assertAlmostEqual(top1["upper_bound"], top1["known_lb"], places=4)
        self.assertAlmostEqual(top10["upper_bound"], 79.7, places=2)
        self.assertEqual(top10["verdict"], H.VERDICT_LIMITED)
        self.assertTrue(el["qualified"], el["reasons"])
        self.assertEqual(el["state"], H.HOLDINGS_LIMITED)


class MigrationTest(unittest.TestCase):
    """⑥ 0072 迁移：加列/建表/回填，旧行标 legacy，历史不删。"""

    def setUp(self):
        self.conn = sqlite3.connect(":memory:")
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(SCHEMA)
        self.conn.executescript(MIG_0068.read_text(encoding="utf-8"))

    def tearDown(self):
        self.conn.close()

    def test_backfill_marks_legacy_and_maps_scope(self):
        self.conn.execute(
            "INSERT INTO fund_holding_disclosure VALUES"
            "('016662','2026Q3','complete',14,71.40,95.59,'2026-10-25T09:00:00+08:00',"
            " '2026-10-25T09:00:00+08:00','abc','sum/alloc=0.747','2026-10-25T09:00:00+08:00')")
        self.conn.executescript(MIG_0072.read_text(encoding="utf-8"))
        row = self.conn.execute("SELECT * FROM fund_holding_disclosure").fetchone()
        self.assertEqual(row["legacy"], 1)
        self.assertEqual(row["version"], 1)
        self.assertEqual(row["scope_class"], "full")
        self.assertEqual(row["depth_class"], "partial_deep")
        self.assertEqual(row["items_count"], 14)
        self.assertEqual(row["source"], "legacy_0068")
        self.assertEqual(row["available_at"], "2026-10-25T09:00:00+08:00")
        self.assertAlmostEqual(row["coverage_pct"], 71.40 * 100 / 95.59, places=3)
        ids = [r[0] for r in self.conn.execute(
            "SELECT bond_code FROM fund_holding_bond_identity ORDER BY bond_code")]
        self.assertEqual(ids, ["019789", "180310", "230310.IB", "260308"])

    def test_new_write_after_legacy_bumps_version(self):
        self.conn.execute("INSERT INTO fund VALUES('016662','测试','2020-01-01')")
        self.conn.execute("INSERT INTO src_pzd_profile VALUES('016662','2026-09-30',?)", (ALLOC,))
        self.conn.execute(
            "INSERT INTO fund_holding_disclosure VALUES"
            "('016662','2026Q3','complete',14,71.40,95.59,'2026-10-25T09:00:00+08:00',"
            " '2026-10-25T09:00:00+08:00','abc','sum/alloc=0.747','2026-10-25T09:00:00+08:00')")
        self.conn.executescript(MIG_0072.read_text(encoding="utf-8"))
        self.conn.executemany(
            "INSERT INTO fund_holding_bond VALUES(?,?,?,?,?,?)",
            [("016662", "2026Q3", b, n, p, c) for b, n, p, c in TOP5_ROWS])
        r = H.record_disclosure(self.conn, "016662", "2026Q3", scope="top5",
                                n_holdings=5, sum_pct=20.68, bond_alloc_pct=95.59,
                                observed_at="2026-12-12T09:33:16+08:00",
                                now="2026-12-12T09:33:16+08:00")
        self.assertTrue(r["written"])
        self.assertEqual(r["version"], 2)
        n = self.conn.execute(
            "SELECT COUNT(*) FROM fund_holding_disclosure_version WHERE fcode='016662'").fetchone()[0]
        self.assertEqual(n, 1)
        self.assertEqual(self.conn.execute(
            "SELECT COUNT(*) FROM fund_holding_disclosure").fetchone()[0], 1)


class DriftGuardTest(unittest.TestCase):
    """与 risk_gate 的口径漂移守卫：词表、阈值、债券占净比取数必须一致。"""

    def test_word_lists_match(self):
        self.assertEqual(tuple(H.CAPITAL_WORDS), tuple(risk_gate.CAPITAL_WORDS))
        self.assertEqual(tuple(H.RATE_WORDS), tuple(risk_gate.RATE_WORDS))

    def test_limits_match_pure_thresholds(self):
        self.assertEqual(H.DEFAULT_LIMITS["convertible_block"],
                         risk_gate.PURE_CONVERTIBLE_BLOCK)
        self.assertEqual(H.DEFAULT_LIMITS["credit_issuer_block"],
                         risk_gate.PURE_CREDIT_ISSUER_BLOCK)
        self.assertEqual(H.DEFAULT_LIMITS["credit_top3_block"],
                         risk_gate.PURE_CREDIT_TOP3_BLOCK)
        self.assertEqual(H.DEFAULT_LIMITS["top1_block"], risk_gate.PURE_TOP1_BLOCK)
        self.assertEqual(H.DEFAULT_LIMITS["top10_block"], risk_gate.PURE_TOP10_BLOCK)

    def test_bond_alloc_matches_risk_gate(self):
        conn = sqlite3.connect(":memory:")
        conn.row_factory = sqlite3.Row
        conn.executescript(SCHEMA)
        conn.execute("INSERT INTO src_pzd_profile VALUES('016662','2026-09-30',?)", (ALLOC,))
        self.assertAlmostEqual(H.bond_alloc_pct(conn, "016662", "2026-12-13"),
                               risk_gate._alloc(conn, "016662", "2026-12-13")["bond_pct"])
        conn.close()


class EngineWiringTest(Base):
    def test_limits_follow_style(self):
        from fundana.screen import engine
        pure = engine._holdings_limits("bond_pure")
        self.assertEqual(pure["convertible_block"], risk_gate.PURE_CONVERTIBLE_BLOCK)
        enh = engine._holdings_limits("bond_convertible")
        self.assertEqual(enh["convertible_block"], risk_gate.ENH_CONVERTIBLE_BLOCK)
        self.assertEqual(enh["credit_top3_block"], float("inf"))
        rate = engine._holdings_limits("bond_rate")
        self.assertEqual(rate["convertible_block"], float("inf"))
        self.assertEqual(rate["top1_block"], risk_gate.RATE_TOP1_BLOCK)
        # bond_short 不在 risk_gate.RATE_LIKE_STYLES 里，必须按纯债口径判 convertible，
        # 否则 016662（bond_short，5.31% 转债被 PURE_CONVERTIBLE_BLOCK 拦）会被漏掉。
        short = engine._holdings_limits("bond_short")
        self.assertEqual(short["convertible_block"], risk_gate.PURE_CONVERTIBLE_BLOCK)
        # 增强债的真实 style 名带 _enhanced 后缀，不能只匹配 bond_primary/bond_secondary。
        enh2 = engine._holdings_limits("bond_primary_enhanced")
        self.assertEqual(enh2["convertible_block"], risk_gate.ENH_CONVERTIBLE_BLOCK)
        self.assertEqual(enh2["top1_block"], risk_gate.ENH_TOP1_BLOCK)
        idx = engine._holdings_limits("bond_index")
        self.assertEqual(idx["convertible_block"], float("inf"))

    def test_gate_blocks_on_top5_and_fills_fields(self):
        from fundana.screen import engine
        self.fund(alloc=ALLOC)
        self.rows(TOP5_ROWS)
        risk = {"summary": {"blocked": False, "blocked_flags": [], "watch": False}}
        elig, blocked = engine._holdings_gate(self.conn, "016662", "bond_pure",
                                              "2026-12-13", risk)
        self.assertTrue(blocked)
        self.assertIn("holdings_unknown:convertible", elig["reasons"])
        self.assertEqual(risk["summary"]["holdings_constraint_state"], H.HOLDINGS_UNKNOWN)
        self.assertEqual(risk["summary"]["holdings_scope"], H.SCOPE_TOP5)
        self.assertEqual(risk["summary"]["holdings_evidence_quality"],
                         H.QUALITY_INSUFFICIENT)
        self.assertFalse(risk["summary"]["holdings_eligible"])
        self.assertTrue(risk["summary"]["holdings_block"])
        self.assertEqual(risk["holdings_eligibility"]["fcode"], "016662")

    def test_gate_passes_on_full_disclosure(self):
        from fundana.screen import engine
        self.fund(alloc=ALLOC)
        self.rows(full_rows(96.0, 20))
        risk = {"summary": {"blocked": False, "blocked_flags": [], "watch": False}}
        elig, blocked = engine._holdings_gate(self.conn, "016662", "bond_pure",
                                              "2026-12-13", risk)
        self.assertFalse(blocked, elig["reasons"])
        self.assertTrue(risk["summary"]["holdings_eligible"])
        self.assertEqual(risk["summary"]["holdings_scope"], H.SCOPE_FULL)
        self.assertNotIn("holdings_block", risk["summary"])

    def test_layer_label_exists_in_engine(self):
        from fundana.screen import engine
        src = pathlib.Path(engine.__file__).read_text(encoding="utf-8")
        self.assertIn('"L8H"', src)
        self.assertIn('"holdings:%s"', src)


if __name__ == "__main__":
    unittest.main()
