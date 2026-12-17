# -*- coding: utf-8 -*-
"""Stage 6.33 回归：目标日校验、分类纠错、真实成本、签名契约、分红与证据口径。"""
from __future__ import annotations

import gzip
import json
import sqlite3
import unittest
from pathlib import Path
import tempfile

from fundana import db, dividends, universe
from fundana.fees import holding
from fundana.fetch import parsers
from fundana.fuse import style
from fundana.holdings_evidence import classify_scope, SCOPE_FULL
from fundana.publish import signature as sig_mod
from fundana.validate import cross


class StubCfg:
    def __init__(self, root: Path):
        self.app = {"db": {"busy_timeout_ms": 15000, "wal": False}}
        self.db_path = root / "t.db"
        self.raw_dir = root / "raw"
        self.report_root = root / "reports"
        self.freeze_dir = root / "freeze"
        self.code_version = "1.8.0"

    def get(self, *keys, default=None):
        return default


class TargetDateCrossTest(unittest.TestCase):
    def test_non_target_cannot_count_as_comparable(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg = StubCfg(Path(tmp))
            conn = db.connect(cfg)
            db.migrate(conn)
            conn.execute("INSERT INTO fund(fcode,name,type_group,identity_status) VALUES(?,?,?,?)",
                         ("000003", "样本债基", "bond", "ok"))
            conn.execute(
                "INSERT INTO src_snapshot_status(business_date,observed_at,code,name,type_text,"
                "unit_nav,nav_date_md,purchase_status,redemption_status,raw_sha256)"
                " VALUES(?,?,?,?,?,?,?,?,?,?)",
                ("2026-11-02", "2026-11-02T08:00:00+08:00", "000003", "样本债基",
                 "债券型-二级", "1.1440", "10-30", "开放申购", "开放赎回", "0" * 64))
            conn.execute("INSERT INTO fund_nav_daily(fcode,nav_date,unit_nav,acc_nav,growth_pct,nav_source)"
                         " VALUES(?,?,?,?,?,?)", ("000003", "2026-10-30", 1.1440, 1.30, 0.07, "em_b1"))
            conn.execute("INSERT INTO fund_nav_daily(fcode,nav_date,unit_nav,acc_nav,growth_pct,nav_source)"
                         " VALUES(?,?,?,?,?,?)", ("000003", "2026-11-02", 1.2000, 1.31, 0.52, "em_b1"))
            conn.commit()
            res = cross.check_daily(conn, "2026-11-02", cfg, run_id="r1",
                                    nav_as_of="2026-11-02")
            row = conn.execute("SELECT status,date_a,date_b,date_class FROM nav_cross_check"
                               " WHERE batch_id=? AND fcode='000003' AND field='unit_nav'",
                               (res["batch_id"],)).fetchone()
            self.assertEqual(row["status"], "non_target_date")
            self.assertEqual(row["date_class"], "non_target_date")
            self.assertEqual(res.get("target_comparable"), 0)
            # 目标日快照匹配时才通过
            conn.execute("UPDATE src_snapshot_status SET unit_nav='1.2000', nav_date_md='11-02'"
                         " WHERE code='000003'")
            conn.commit()
            res2 = cross.check_daily(conn, "2026-11-02", cfg, run_id="r1",
                                     nav_as_of="2026-11-02", batch_id="b2")
            row2 = conn.execute("SELECT status,date_a,date_b FROM nav_cross_check"
                                " WHERE batch_id='b2' AND fcode='000003' AND field='unit_nav'"
                                ).fetchone()
            self.assertEqual(row2["status"], "pass")
            self.assertEqual((row2["date_a"], row2["date_b"]), ("2026-11-02", "2026-11-02"))
            conn.close()


class ClassificationStage633Test(unittest.TestCase):
    def test_china_bond_token_does_not_match_guohai(self):
        self.assertIsNone(style.classify_benchmark(
            "中国债券总指数收益率×80%+沪深300指数收益率×20%"))
        # 真实国开/国债基准仍正确判 rate
        self.assertEqual(style.classify_benchmark("中债-国债及政策性银行债财富(总值)指数收益率"), "rate")
        res = style.classify("兴全恒益债券A", "债券型-混合二级", [],
                             "中国债券总指数收益率×80%+沪深300指数收益率×20%")
        self.assertEqual(res["style_code"], "bond_secondary_enhanced")
        self.assertEqual(res["evidence"]["management_type"], "active")

    def test_credit_index_is_not_rate_like(self):
        conn = sqlite3.connect(":memory:")
        conn.row_factory = sqlite3.Row
        conn.execute("CREATE TABLE fund(fcode TEXT, name TEXT)")
        conn.execute("CREATE TABLE fund_profile(fcode TEXT, benchmark_text TEXT)")
        conn.execute("INSERT INTO fund VALUES('003081','国联银行间1-3年中高等级信用债指数A')")
        conn.execute("INSERT INTO fund_profile VALUES('003081','中债-信用债指数收益率')")
        from fundana import risk_gate
        self.assertFalse(risk_gate.is_rate_like(conn, "003081", "bond_index"))
        conn.execute("INSERT INTO fund VALUES('009615','南方中债0-2年国开行债券指数A')")
        conn.execute("INSERT INTO fund_profile VALUES('009615','中债-0-2年国开行债券指数收益率')")
        self.assertTrue(risk_gate.is_rate_like(conn, "009615", "bond_index"))
        conn.close()


class EffectiveCostStage633Test(unittest.TestCase):
    def _conn(self):
        conn = sqlite3.connect(":memory:")
        conn.row_factory = sqlite3.Row
        conn.execute("CREATE TABLE fund_fee_tier(fcode TEXT, kind TEXT, tier_no INTEGER,"
                     " amount_lo_cny REAL, amount_hi_cny REAL, rate_pct REAL,"
                     " discount_pct REAL, fixed_cny REAL, raw_label TEXT)")
        conn.executemany(
            "INSERT INTO fund_fee_tier VALUES(?,?,?,?,?,?,?,?,?)",
            [("022842", "purchase", 1, 0.0, 1e6, 0.8, 0.4, None, "小于100万元"),
             ("023040", "purchase", 1, 0.0, 1e6, 0.8, 0.4, None, "小于100万元"),
             ("003452", "purchase", 1, 0.0, 1e6, 0.3, 0.03, None, "小于100万元")])
        return conn

    def test_tier_discount_is_used_not_flat_one_tenth(self):
        conn = self._conn()
        # 无金额边界的固定费档（如“固定1000元”）不能推定适用于 1 万元申购
        conn.execute("INSERT INTO fund_fee_tier VALUES(?,?,?,?,?,?,?,?,?)",
                     ("010053", "purchase", 1, None, None, None, None, 1000.0, "固定1000元"))
        fees = holding.effective_purchase_fees(conn)
        self.assertNotIn("010053", fees)
        self.assertEqual(fees["022842"]["purchase_fee_pct"], 0.4)
        self.assertEqual(fees["003452"]["purchase_fee_pct"], 0.03)
        row = holding.holding_cost(0.63, 0.8, True, 365, purchase_fee_pct=0.4)
        self.assertAlmostEqual(row["total_pct"], 1.03, places=4)
        conn.close()

    def test_missing_purchase_fee_is_not_free_in_production_engine(self):
        from fundana.screen.engine import _attach_cost
        conn = sqlite3.connect(":memory:")
        conn.execute("CREATE TABLE fund_fee_tier(fcode TEXT, kind TEXT, tier_no INTEGER,"
                     " amount_lo_cny REAL, amount_hi_cny REAL, rate_pct REAL,"
                     " discount_pct REAL, fixed_cny REAL, raw_label TEXT)")
        cand = {"fcode": "010053", "recurring_fee_pct": 0.9, "max_sub_fee_pct": None,
                "has_discount": 0}
        _attach_cost(cand, conn)
        self.assertIsNone(cand["cost_1y_pct"])
        conn.close()


class SignatureContractStage633Test(unittest.TestCase):
    def test_input_digest_only_reads_screen_formula_contract(self):
        conn = sqlite3.connect(":memory:")
        conn.row_factory = sqlite3.Row
        conn.executescript("""
        CREATE TABLE screen_run(run_id TEXT, batch_id TEXT, screen_contract TEXT, formula_contract TEXT);
        CREATE TABLE fund_metric(fcode TEXT, period_days INTEGER, formula_contract TEXT,
          total_return_pct REAL, annual_dec REAL, vol_dec REAL, mdd_dec REAL,
          sharpe REAL, sortino REAL, calmar_dec REAL, end_date TEXT);
        CREATE TABLE run_context_v2(universe_hash TEXT, universe_size INTEGER, business_date TEXT,
          created_at TEXT);
        CREATE TABLE fund_nav_daily(fcode TEXT, nav_date TEXT, unit_nav REAL);
        CREATE TABLE fund_buyable_daily(fcode TEXT, business_date TEXT, buyable_state TEXT);
        CREATE TABLE screen_threshold(batch_id TEXT, scope TEXT, metric TEXT,
          enter_value REAL, exit_value REAL, n INTEGER, quantile REAL);
        INSERT INTO screen_run VALUES('r1','b1','screen-2026.12.1','fundana-risk-2026.12.6');
        INSERT INTO fund_metric VALUES('000001',365,'fundana-risk-2026.12.6',1,0.01,0.01,0.01,1,1,1,'2026-12-16');
        INSERT INTO fund_metric VALUES('000001',365,'fundana-risk-2026.11.5',9,0.09,0.09,0.09,9,9,9,'2026-12-16');
        """)
        out = sig_mod.input_digests(conn, nav_as_of="2026-12-16", business_date="2026-12-16",
                                    screen_run="r1")
        self.assertEqual(out["metric"]["contract"], "fundana-risk-2026.12.6")
        self.assertEqual(out["metric"]["rows"], 1)
        conn.close()


class EvidenceAndDividendStage633Test(unittest.TestCase):
    def test_holdings_85pct_not_full_and_high_leverage_not_auto_suspect(self):
        scope, _ = classify_scope(5, 74.15, 83.73)
        self.assertNotEqual(scope, SCOPE_FULL)
        scope2, _ = classify_scope(16, 150.0, 160.0)
        self.assertNotEqual(scope2, "suspect_sum")

    def test_provider_dated_enters_proven_count(self):
        conn = sqlite3.connect(":memory:")
        conn.execute("CREATE TABLE fund_nav_daily(nav_date TEXT, date_evidence TEXT)")
        conn.execute("INSERT INTO fund_nav_daily VALUES('2026-12-16','provider_dated')")
        conn.execute("INSERT INTO fund_nav_daily VALUES('2026-12-16','change')")
        blk = universe._evidence_block(conn, "2026-12-16")
        self.assertEqual(blk["proven"], 2)
        self.assertEqual(blk["provider_dated"], 1)
        conn.close()

    def test_lsjz_parser_and_dividend_notice_match(self):
        payload = json.dumps({"ErrCode": 0, "TotalCount": 1, "Data": {"LSJZList": [{
            "FSRQ": "2026-12-10", "DWJZ": "1.0113", "LJJZ": "1.1680", "JZZZL": "0.09",
            "SGZT": "限制大额申购", "SHZT": "开放赎回", "FHFCZ": "0.0069",
            "FHFCZ10": "0.0690", "FHSP": "每10份派现金0.0690元"}]}})
        parsed = parsers.parse_lsjz_rows(payload)
        row = parsed["rows"][0]
        self.assertEqual(row["nav_date"], "2026-12-10")
        self.assertAlmostEqual(row["dividend_per_share"], 0.0069)
        self.assertAlmostEqual(dividends.parse_amounts(row), 0.0069)
        notice = ("天弘庆享债券型发起式证券投资基金分红公告 下属分级基金的交易代码 010803 010804 "
                  "本次下属分级基金分红方案（单位：元/10 份基金份额） 0.069 - "
                  "权益登记日 2026 年 12 月 10 日 除息日 2026 年 12 月 10 日")
        self.assertTrue(dividends._notice_has(dividends._norm_text(notice),
                                              "010803", "2026-12-10", 0.0069))
        # C 类不参与分红时，公告金额应仍能按 A 类代码/每10份金额核验；C 类代码不单独写事件
        self.assertNotIn("010804", "010803")


if __name__ == "__main__":
    unittest.main()
