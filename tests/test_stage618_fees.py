"""Stage 6.18 · 费率适用性 / 实体-份额关系 / 短债风险特征 专项测试。

只测本阶段新增的模型与只读分析：不连生产库、不改指标公式、不放宽筛选。
覆盖点：
1. 费率档位边界（天数档闭区间、金额档上开下闭、整数天相邻不报假缺口、空档表≠缺口）
2. unknown 不冒充 0（无条款、stage 缺失、金额档不覆盖、固定费与费率区分、过期条款）
3. 实体-份额关系正例与反例（A/C 同族、不同指数不同族、数字与缩写不类别、跨公司不同族）
4. 短债封顶统计与分区判定（封顶率、分位、分区结论、杠杆字段不可得）
5. 迁移 0075 幂等与约束（两次执行、主键冲突、CHECK 拒绝非法枚举与负值）
6. terms_from_db 的 kind→fee_kind/stage 映射（申购/认购/赎回）
"""
from __future__ import annotations

import json
import os
import sqlite3
import tempfile
import unittest

from fundana.fees import applicability as fa
from fundana.fees import share_family as sf
from fundana.fees import short_bond as sb

MIGRATION = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                         "fundana", "migrations", "0075_fee_applicability.sql")


def _days(lo, hi):
    return fa.Band(lo, hi, True, hi is not None, "days")


def _term(kind="redeem", rate=0.0, days=None, amount=None, stage=None, cls=None,
          fixed=None, **kw):
    return fa.FeeTerm(fcode="000001", fee_kind=kind, rate_pct=rate,
                      day_band=days, amount_band=amount, share_class=cls,
                      stage=stage, fixed_cny=fixed, confidence="confirmed", **kw)


def _mem_db():
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    return conn


class BandBoundaryTest(unittest.TestCase):
    """档位开闭必须可判定，不能靠"差不多"。"""

    def test_day_band_is_closed_on_both_ends(self):
        band = _days(0, 6)
        self.assertTrue(band.contains(0))
        self.assertTrue(band.contains(6))
        self.assertFalse(band.contains(7))
        self.assertEqual(band.label(), "[0, 6]")

    def test_open_upper_amount_band_excludes_boundary(self):
        band = fa.amount_band_from_row(0, 1000000)
        self.assertTrue(band.contains(999999.99))
        self.assertFalse(band.contains(1000000))
        self.assertEqual(band.unit, "cny")
        # 上一档从 100 万起，闭下界接住被排除的那个点
        upper = fa.amount_band_from_row(1000000, None)
        self.assertTrue(upper.contains(1000000))

    def test_legacy_none_days_is_not_day_addressable(self):
        self.assertIsNone(fa.band_from_legacy_days(None, None))
        self.assertEqual(fa.band_from_legacy_days(None, 6).lo, 0.0)

    def test_integer_day_bands_are_adjacent_not_gapped(self):
        bands = [_days(0, 6), _days(7, 29), _days(30, 364), _days(365, None)]
        self.assertEqual(fa.gaps(bands), [])
        health = fa.diagnose(bands)
        self.assertEqual(health["gap_count"], 0)
        self.assertFalse(health["gap_from_zero"])
        self.assertTrue(health["covers_zero"])

    def test_interior_and_zero_gap_are_distinguished(self):
        health = fa.diagnose([_days(0, 6), _days(8, None)])
        self.assertEqual([g.label() for g in fa.gaps([_days(0, 6), _days(8, None)])],
                         ["[7, 8)"])
        self.assertFalse(health["gap_from_zero"])
        self.assertEqual(health["interior_gap_count"], 1)
        self.assertFalse(health["tail_gap"])

        zero = fa.diagnose([_days(7, None)])
        self.assertTrue(zero["gap_from_zero"])
        self.assertEqual(zero["gaps"], ["[0, 7)"])
        self.assertFalse(zero["tail_gap"])  # 上界开放，缺的只是 0 起点这一段

    def test_tail_gap_flags_missing_long_holding_bucket(self):
        health = fa.diagnose([_days(0, 6), _days(7, 29)])
        self.assertTrue(health["tail_gap"])
        self.assertEqual(health["gaps"], ["[30, +inf)"])

    def test_empty_band_table_is_not_a_gap(self):
        self.assertEqual(fa.gaps([]), [])
        health = fa.diagnose([])
        self.assertEqual(health["n_bands"], 0)
        self.assertEqual(health["gap_count"], 0)
        self.assertFalse(health["covers_zero"])

    def test_overlap_is_reported_not_merged(self):
        health = fa.diagnose([_days(0, 7), _days(6, 30)])
        self.assertEqual(health["overlap_count"], 1)
        self.assertEqual(health["overlaps"][0]["a"], "[0, 7]")
        self.assertEqual(health["overlaps"][0]["b"], "[6, 30]")


class ResolutionTest(unittest.TestCase):
    """unknown 是一个状态，不是 0；也不允许被别的档悄悄填上。"""

    def test_redeem_boundary_uses_closed_day_windows(self):
        terms = [_term("redeem", 1.5, days=_days(0, 6)), _term("redeem", 0.0, days=_days(7, None))]
        at6 = fa.resolve_rate(terms, "redeem", holding_days=6)
        at7 = fa.resolve_rate(terms, "redeem", holding_days=7)
        self.assertTrue(at6.known)
        self.assertEqual(at6.rate_pct, 1.5)
        self.assertEqual(at7.rate_pct, 0.0)
        self.assertEqual(at6.day_band.label(), "[0, 6]")

    def test_no_terms_is_unknown_not_zero(self):
        res = fa.resolve_rate([], "redeem", holding_days=7)
        self.assertFalse(res.known)
        self.assertIsNone(res.rate_pct)
        self.assertEqual(res.state, fa.STATE_UNKNOWN)
        self.assertIn(fa.REASON_NO_TERM, res.reasons)
        data = res.as_dict()
        self.assertIsNone(data["rate_pct"])
        self.assertEqual(data["basis"], "none")

    def test_day_unaddressable_tier_is_unknown_not_unbounded(self):
        terms = [_term("redeem", 0.5, days=None)]
        res = fa.resolve_rate(terms, "redeem", holding_days=30)
        self.assertFalse(res.known)
        self.assertIn(fa.REASON_NOT_DAY_ADDRESSABLE, res.reasons)

    def test_holding_days_required(self):
        res = fa.resolve_rate([_term("redeem", 0.5, days=_days(0, 6))], "redeem")
        self.assertFalse(res.known)
        self.assertIn("holding_days_required", res.reasons)

    def test_fixed_fee_is_basis_fixed_not_rate(self):
        terms = [_term("purchase", None, amount=fa.amount_band_from_row(5000000, None),
                       stage="purchase", fixed=1000.0)]
        res = fa.resolve_rate(terms, "purchase", amount_cny=6000000, stage="purchase")
        self.assertTrue(res.known)
        self.assertEqual(res.basis, fa.BASIS_FIXED)
        self.assertIsNone(res.rate_pct)
        self.assertEqual(res.fixed_cny, 1000.0)

    def test_amount_outside_bands_is_unknown(self):
        terms = [_term("purchase", 0.8, amount=fa.amount_band_from_row(0, 1000000), stage="purchase")]
        res = fa.resolve_rate(terms, "purchase", amount_cny=2000000, stage="purchase")
        self.assertFalse(res.known)
        self.assertIn(fa.REASON_NO_BAND_COVERS, res.reasons)
        self.assertIsNone(res.rate_pct)

    def test_amount_band_changes_rate_at_boundary(self):
        terms = [
            _term("purchase", 0.8, amount=fa.amount_band_from_row(0, 1000000), stage="purchase"),
            _term("purchase", 0.5, amount=fa.amount_band_from_row(1000000, None), stage="purchase"),
        ]
        self.assertEqual(fa.resolve_rate(terms, "purchase", amount_cny=999999,
                                         stage="purchase").rate_pct, 0.8)
        self.assertEqual(fa.resolve_rate(terms, "purchase", amount_cny=1000000,
                                         stage="purchase").rate_pct, 0.5)

    def test_purchase_vs_subscription_stage_is_not_merged(self):
        terms = [
            _term("purchase", 0.8, amount=fa.amount_band_from_row(0, 1000000), stage="purchase"),
            _term("purchase", 0.6, amount=fa.amount_band_from_row(0, 1000000), stage="subscription"),
        ]
        merged = fa.resolve_rate(terms, "purchase", amount_cny=10000)
        self.assertFalse(merged.known)
        self.assertIn(fa.REASON_STAGE_AMBIGUOUS, merged.reasons)
        self.assertEqual(fa.resolve_rate(terms, "purchase", amount_cny=10000,
                                         stage="purchase").rate_pct, 0.8)
        self.assertEqual(fa.resolve_rate(terms, "purchase", amount_cny=10000,
                                         stage="subscription").rate_pct, 0.6)

    def test_stage_absent_is_unknown_not_zero(self):
        terms = [_term("purchase", 0.6, amount=fa.amount_band_from_row(0, 1000000),
                       stage="subscription")]
        res = fa.resolve_rate(terms, "purchase", amount_cny=10000, stage="purchase")
        self.assertFalse(res.known)
        self.assertIn(fa.REASON_STAGE_ABSENT, res.reasons)
        self.assertIsNone(res.rate_pct)

    def test_identical_stage_rates_do_not_trigger_ambiguity(self):
        terms = [
            _term("purchase", 0.6, amount=fa.amount_band_from_row(0, 1000000), stage="purchase"),
            _term("purchase", 0.6, amount=fa.amount_band_from_row(0, 1000000), stage="subscription"),
        ]
        self.assertEqual(fa.resolve_rate(terms, "purchase",
                                         amount_cny=10000).rate_pct, 0.6)

    def test_redeem_rows_survive_stage_free_resolution(self):
        terms = [
            _term("redeem", 1.5, days=_days(0, 6), stage=None),
            _term("redeem", 0.0, days=_days(7, None), stage=None),
        ]
        self.assertEqual(fa.resolve_rate(terms, "redeem", holding_days=1).rate_pct, 1.5)

    def test_annual_total_needs_every_component(self):
        partial = [
            _term("manage", 0.3, days=_days(None, None)),
            _term("custody", 0.1, days=_days(None, None)),
        ]
        total, missing = fa.annual_total_pct(partial)
        self.assertIsNone(total)
        self.assertEqual(missing, ["service"])

        full = partial + [_term("service", 0.2, days=_days(None, None))]
        total, missing = fa.annual_total_pct(full)
        self.assertEqual(total, 0.6)
        self.assertEqual(missing, [])

    def test_zero_sales_service_counts_as_known(self):
        terms = [_term("manage", 0.3, days=_days(None, None)),
                 _term("custody", 0.1, days=_days(None, None)),
                 _term("service", 0.0, days=_days(None, None))]
        total, missing = fa.annual_total_pct(terms)
        self.assertEqual(total, 0.4)
        self.assertEqual(missing, [])

    def test_expired_term_is_not_used(self):
        terms = [_term("redeem", 0.5, days=_days(0, 6), effective_to="2020-01-01")]
        res = fa.resolve_rate(terms, "redeem", holding_days=1, as_of="2026-12-13")
        self.assertFalse(res.known)
        self.assertIn(fa.REASON_EXPIRED, res.reasons)

    def test_share_class_scope_is_respected(self):
        terms = [
            _term("redeem", 0.5, days=_days(0, 6), cls="A"),
            _term("redeem", 0.0, days=_days(0, 6), cls="C"),
        ]
        self.assertEqual(fa.resolve_rate(terms, "redeem", holding_days=1,
                                         share_class="A").rate_pct, 0.5)
        self.assertEqual(fa.resolve_rate(terms, "redeem", holding_days=1,
                                         share_class="C").rate_pct, 0.0)
        required = fa.resolve_rate(terms, "redeem", holding_days=1)
        self.assertFalse(required.known)
        self.assertIn(fa.REASON_CLASS_REQUIRED, required.reasons)


class ShareFamilyTest(unittest.TestCase):
    """同族识别：正例要抓住，反例不能硬凑。"""

    def test_a_c_shares_share_family(self):
        a = sf.infer_family("000015", "易方达增强回报债券A", "易方达基金")
        c = sf.infer_family("000016", "易方达增强回报债券C", "易方达基金")
        self.assertEqual(a.family_key, c.family_key)
        self.assertEqual({a.share_class, c.share_class}, {"A", "C"})
        # normalize_base 只剥法定尾与"…型"类型词，不动"债券"二字
        self.assertEqual(a.base_name, "易方达增强回报债券")
        self.assertEqual(a.confidence, "derived")

    def test_different_index_funds_are_not_one_family(self):
        hs300 = sf.infer_family("000001", "华夏沪深300指数A", "华夏基金")
        zz500 = sf.infer_family("000002", "华夏中证500指数A", "华夏基金")
        self.assertNotEqual(hs300.family_key, zz500.family_key)

    def test_different_company_never_shares_family(self):
        a = sf.infer_family("000001", "稳健债券A", "甲公司")
        b = sf.infer_family("000002", "稳健债券C", "乙公司")
        self.assertNotEqual(a.family_key, b.family_key)

    def test_class_pair_and_backend_marker(self):
        front = sf.infer_family("000107", "长城稳健增强债券A/B", "长城基金")
        back = sf.infer_family("000108", "长城稳健增强债券A/B(后端)", "长城基金")
        self.assertEqual(front.share_class, "A/B")
        self.assertFalse(front.backend)
        self.assertTrue(back.backend)
        self.assertEqual(front.family_key, back.family_key)
        self.assertEqual(front.base_name, back.base_name)

    def test_numeric_suffix_is_never_a_share_class(self):
        ident = sf.split_share_class("嘉实18个月定期债券")
        self.assertIsNone(ident.share_class)
        self.assertEqual(ident.confidence, "unknown")
        self.assertIn("no_class_letter", ident.reasons)

    def test_acronym_suffix_is_not_read_as_letter(self):
        ident = sf.split_share_class("南方中证50债券LOF")
        self.assertIsNone(ident.share_class)
        self.assertIn("acronym_suffix", ident.reasons)

    def test_missing_company_is_unknown_family(self):
        rec = sf.infer_family("000001", "稳健债券A", None)
        self.assertEqual(rec.confidence, "unknown")
        self.assertTrue(rec.family_key.startswith("unknown::"))
        self.assertEqual(rec.unknown_reason, "company_missing")

    def test_legal_tail_stripped_for_base_name(self):
        rec = sf.infer_family("000001", "某某债券证券投资基金", "某某基金")
        self.assertEqual(rec.share_class, None)
        self.assertEqual(rec.base_name, "某某债券")  # 类型后缀保留，只去法定尾
        self.assertIsNone(rec.unknown_reason)

    def test_duplicate_letter_is_warned_not_dropped(self):
        recs = [
            sf.infer_family("000001", "稳健债券A", "甲公司"),
            sf.infer_family("000002", "稳健债券A", "甲公司"),
        ]
        groups = sf.build_families(recs)
        group = groups[recs[0].family_key]
        self.assertEqual(len(group.members), 2)
        self.assertTrue(any(n.startswith("duplicate_class_letter")
                            for n in group.notes))

    def test_registry_mismatch_is_recorded_as_evidence(self):
        rec = sf.infer_family("000107", "长城稳健增强债券A/B", "长城基金",
                              registry_class="B")
        self.assertEqual(rec.share_class, "A/B")
        self.assertIn("registry_class_differs", rec.evidence["notes"])
        self.assertEqual(rec.evidence["registry"]["class_letter"], "B")


class ShortBondTest(unittest.TestCase):
    """封顶统计只做诊断：不改公式，不改阈值。"""

    def _db(self):
        conn = _mem_db()
        conn.executescript("""
        CREATE TABLE fund_metric (fcode TEXT, period_days INTEGER, formula_contract TEXT,
                                  sortino REAL, raw_sortino REAL, sortino_cap_hit INTEGER,
                                  n_obs INTEGER, annual_dec REAL, mdd_dec REAL,
                                  computed_at TEXT);
        CREATE TABLE fund_style (fcode TEXT, style_code TEXT, evidence_json TEXT);
        CREATE TABLE fund_profile (fcode TEXT, asset_scale_billion REAL);
        """)
        rows = [
            ("000001", 10.0, 22.0, 1, 300, 0.25),
            ("000002", 10.0, 14.0, 1, 300, 0.18),
            ("000003", 10.0, 11.0, 1, 300, 0.12),
            ("000004", 5.0, 5.0, 0, 300, 0.05),
        ]
        for fcode, display, raw, hit, n, ann in rows:
            conn.execute("INSERT INTO fund_metric VALUES (?,?,?,?,?,?,?,?,?,?)",
                         (fcode, 365, "v1", display, raw, hit, n, ann, -0.01,
                          "2026-12-12T00:00:00+08:00"))
            conn.execute("INSERT INTO fund_style VALUES (?,?,?)",
                         (fcode, sb.STYLE_SHORT_BOND,
                          json.dumps({"beta_duration": 0.2, "duration_bucket": "0-0.3",
                                      "holding_credit_pct": 0.1})))
            conn.execute("INSERT INTO fund_profile VALUES (?,?)", (fcode, 5.0))
        conn.commit()
        return conn

    def test_cap_share_and_saturation(self):
        conn = self._db()
        out = sb.analyze(conn)
        self.assertEqual(out["sample"]["n"], 4)
        self.assertEqual(out["cap"]["capped"], 3)
        self.assertEqual(out["cap"]["cap_pct"], 75.0)
        self.assertEqual(out["cap"]["saturation"], sb.SATURATED)
        self.assertEqual(out["cap"]["display_quantiles"]["p50"], 10.0)
        self.assertEqual(out["cap"]["raw_quantiles"]["p50"], 12.5)
        self.assertTrue(out["cap"]["cap_collapses_information"])

    def test_partition_verdict_when_every_bucket_sits_at_cap(self):
        conn = self._db()
        out = sb.analyze(conn)
        self.assertEqual(out["partition"]["verdict"], "cap_saturates_every_bucket")
        self.assertTrue(out["partition"]["all_bucket_medians_at_cap"])

    def test_leverage_is_unavailable_not_zero_estimate(self):
        conn = self._db()
        out = sb.analyze(conn)
        self.assertEqual(out["availability"]["leverage"], 0)
        self.assertEqual(out["availability"]["leverage_scope"], "unavailable_in_schema")
        self.assertEqual(out["availability"]["credit_scope"], "top5_holdings_partial")

    def test_min_obs_filters_short_history(self):
        conn = self._db()
        conn.execute("UPDATE fund_metric SET n_obs=30 WHERE fcode='000004'")
        conn.commit()
        self.assertEqual(len(sb.load_samples(conn)), 3)

    def test_quantile_linear_interpolation(self):
        self.assertEqual(sb.quantile([1, 2, 3, 4], 0.5), 2.5)
        self.assertEqual(sb.quantile([1, 2, 3, 4], 0.0), 1.0)
        self.assertIsNone(sb.quantile([], 0.5))

    def test_empty_style_reports_no_samples(self):
        conn = _mem_db()
        conn.executescript("CREATE TABLE fund_metric (fcode TEXT);")
        self.assertEqual(sb.analyze(conn)["notes"], ["no_samples"])


class MigrationTest(unittest.TestCase):
    """0075 只 CREATE；重复执行必须无害，非法值必须被拒。"""

    def _apply(self, conn):
        with open(MIGRATION, encoding="utf-8") as fh:
            conn.executescript(fh.read())

    def test_migration_is_idempotent(self):
        conn = _mem_db()
        self._apply(conn)
        self._apply(conn)
        tables = {r[0] for r in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table'")}
        self.assertIn("fund_fee_term", tables)
        self.assertIn("fund_share_family", tables)
        columns = {r[1] for r in conn.execute("PRAGMA table_info(fund_fee_term)")}
        for col in ("fcode", "fee_kind", "band_low_days", "band_high_days", "rate_pct",
                    "share_class", "source", "available_at", "confidence", "raw_json"):
            self.assertIn(col, columns)

    def test_primary_key_rejects_duplicate_term(self):
        conn = _mem_db()
        self._apply(conn)
        sql = ("INSERT INTO fund_fee_term (fcode, fee_kind, band_low_days, band_high_days,"
               " share_class, stage, tier_no, available_at, rate_pct)"
               " VALUES ('000001','redeem',0,6,NULL,NULL,NULL,'2026-12-13',1.5)")
        conn.execute(sql)
        with self.assertRaises(sqlite3.IntegrityError):
            conn.execute(sql)

    def test_check_constraints_reject_bad_values(self):
        conn = _mem_db()
        self._apply(conn)
        with self.assertRaises(sqlite3.IntegrityError):
            conn.execute("INSERT INTO fund_fee_term (fcode, fee_kind, available_at)"
                         " VALUES ('000001','bogus','2026-12-13')")
        with self.assertRaises(sqlite3.IntegrityError):
            conn.execute("INSERT INTO fund_fee_term (fcode, fee_kind, confidence, available_at)"
                         " VALUES ('000001','redeem','certain','2026-12-13')")
        with self.assertRaises(sqlite3.IntegrityError):
            conn.execute("INSERT INTO fund_fee_term (fcode, fee_kind, rate_pct, available_at)"
                         " VALUES ('000001','redeem',-0.5,'2026-12-13')")

    def test_share_family_table_shape(self):
        conn = _mem_db()
        self._apply(conn)
        conn.execute("INSERT INTO fund_share_family (fcode, family_key, share_class,"
                     " confidence, evidence_json) VALUES ('000015','甲公司::稳健债券',"
                     " 'A','derived','{}')")
        with self.assertRaises(sqlite3.IntegrityError):
            conn.execute("INSERT INTO fund_share_family (fcode) VALUES ('000015')")
        row = conn.execute("SELECT created_at FROM fund_share_family").fetchone()
        self.assertTrue(row[0])


class TermsFromDbTest(unittest.TestCase):
    """生产 kind → fee_kind/stage 映射：申购、认购不混，赎回不带 stage。"""

    def _db(self):
        conn = _mem_db()
        conn.executescript("""
        CREATE TABLE fund_fee_meta (fcode TEXT PRIMARY KEY, mgr_fee_pct REAL,
                                    trust_fee_pct REAL, sales_fee_pct REAL,
                                    source TEXT, observed_at TEXT);
        CREATE TABLE fund_fee_tier (fcode TEXT, kind TEXT, tier_no INTEGER,
                                    amount_lo_cny REAL, amount_hi_cny REAL,
                                    days_lo REAL, days_hi REAL, rate_pct REAL,
                                    discount_pct REAL, fixed_cny REAL,
                                    observed_at TEXT, raw_label TEXT);
        """)
        conn.execute("INSERT INTO fund_fee_meta VALUES ('000001',0.3,0.1,0.0,'em','2026-12-11')")
        conn.executemany(
            "INSERT INTO fund_fee_tier VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            [("000001", "purchase", 1, 0, 1000000, None, None, 0.8, None, None,
              "2026-12-11", "小于100万元"),
             ("000001", "subscription", 1, 0, 1000000, None, None, 0.6, None, None,
              "2026-12-11", "小于100万元"),
             ("000001", "redemption", 1, None, None, None, 6, 1.5, None, None,
              "2026-12-11", "小于7天"),
             ("000001", "redemption", 2, None, None, 7, None, 0.0, None, None,
              "2026-12-11", "大于等于7天")])
        conn.commit()
        return conn

    def test_kind_mapping_and_stage(self):
        terms = fa.terms_from_db(self._db(), "000001", share_class="A")
        kinds = [t.fee_kind for t in terms]
        # SQL 按 kind 字典序返回（purchase < redemption < subscription），只比多重集
        self.assertEqual(sorted(kinds), ["custody", "manage", "purchase", "purchase",
                                         "redeem", "redeem", "service"])
        stages = {t.stage for t in terms if t.fee_kind == "purchase"}
        self.assertEqual(stages, {"purchase", "subscription"})
        self.assertTrue(all(t.stage is None for t in terms if t.fee_kind == "redeem"))
        self.assertEqual([t.rate_pct for t in terms if t.fee_kind == "redeem"], [1.5, 0.0])
        self.assertTrue(all(t.share_class == "A" for t in terms))

    def test_applicability_report_keeps_unknown_visible(self):
        report = fa.fee_applicability(self._db(), "000001", holding_days=365,
                                      amount_cny=10000, share_class="A")
        self.assertEqual(report["share_class"], "A")
        self.assertEqual(report["share_class_source"], "requested")
        self.assertEqual(report["resolutions"]["purchase"]["rate_pct"], 0.8)
        self.assertEqual(report["resolutions"]["redeem"]["rate_pct"], 0.0)
        self.assertEqual(report["annual_total_pct"], 0.4)
        self.assertEqual(report["annual_missing_kinds"], [])
        # 生产 schema 没有前端销售费列（sales_fee_pct 实为销售服务费），
        # 所以 sales 永远 unknown 并被列出来，不会被当成 0
        self.assertEqual(report["unknowns"], [{"fee_kind": "sales", "reasons": ["no_term"]}])
        self.assertEqual(report["resolutions"]["sales"]["state"], fa.STATE_UNKNOWN)
        self.assertEqual(report["redeem_band_health"]["gap_count"], 0)
        self.assertTrue(any("purchase" in note and "stage" in note for note in report["notes"]))


if __name__ == "__main__":
    unittest.main()
