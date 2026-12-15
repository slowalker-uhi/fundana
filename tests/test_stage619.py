# -*- coding: utf-8 -*-
"""Stage 6.19 / D-124 + RATIO-01：风险调整比率的显示语义与分母可靠性。

真实问题（生产只读审计 2026-12-13）：
* 365 天 Sortino 触顶 18.90%、Calmar 6.44%、Sharpe 1.98%；短债 365 天 Sortino
  触顶 58.36%（n=999）。屏幕上满眼 10.00 / 20.00，用户无法区分"真实 10.00"
  与"32.61 被截断成 10"。
* 前端旧实现用 |v| >= cap - 1e-9 猜截断：raw 恰好等于 cap（cap_hit=0）会被误标星，
  这正是任务书禁止的"从等于 cap 反推大于 cap"。
* MDD < 10bp 的基金 735 只（MDD=0 的 174 只），Calmar 的分母只有十来个报价单位。

本文件锁定：
1. 截断只认存储的 *_cap_hit，raw 恰好等于 cap 时必须是 observed；
2. 不可估计 / 分母过粗 / 窗口过短 / 频率过稀 分别可辨识；
3. 接口行别名（mdd_1y / calmar_dec / raw_sharpe_1y）能正确归一；
4. 迁移 0076 真的加了中间量四列，engine 会写、老库会自动降级；
5. 前端不再出现 fmtCap，默认视图不含 Sortino/Calmar，默认首页是 rankings。
"""
from __future__ import annotations

import pathlib
import re
import sqlite3
import tempfile
import unittest

from fundana import db
from fundana.metrics import reliability as rel

ROOT = pathlib.Path(__file__).resolve().parent.parent
APP = (ROOT / "web" / "app.js").read_text(encoding="utf-8")
INDEX = (ROOT / "web" / "index.html").read_text(encoding="utf-8")
SERVER = (ROOT / "fundana" / "api" / "server.py").read_text(encoding="utf-8")
RANKINGS = (ROOT / "fundana" / "api" / "rankings.py").read_text(encoding="utf-8")
CSV = (ROOT / "fundana" / "api" / "csv_export.py").read_text(encoding="utf-8")
ENGINE = (ROOT / "fundana" / "metrics" / "engine.py").read_text(encoding="utf-8")


def _row(**kw):
    base = {"period_days": 365, "n_obs": 240, "obs_freq_days": 1.0,
            "max_gap_days": 4, "mdd_dec": 0.012, "annual_dec": 0.035}
    base.update(kw)
    return base


class CapStateTest(unittest.TestCase):
    def test_observed_when_below_cap(self):
        got = rel.assess_ratio("sharpe", _row(sharpe=1.42, raw_sharpe=1.42,
                                             sharpe_cap_hit=0), mar=0.0)
        self.assertEqual(got["state"], "observed")
        self.assertEqual(got["text"], "1.42")
        self.assertEqual(got["reliability"], "ok")

    def test_capped_upper_only_from_cap_hit(self):
        got = rel.assess_ratio("sortino", _row(sortino=10.0, raw_sortino=32.61,
                                               sortino_cap_hit=1), mar=0.0)
        self.assertEqual(got["state"], "capped_upper")
        self.assertEqual(got["text"], "≥10（评分截断）")
        self.assertEqual(got["raw"], 32.61)

    def test_raw_equal_to_cap_is_not_capped(self):
        """raw 恰好 10.00 且 cap_hit=0：必须显示 10.00，不得标 ≥10。"""
        got = rel.assess_ratio("sortino", _row(sortino=10.0, raw_sortino=10.0,
                                               sortino_cap_hit=0), mar=0.0)
        self.assertEqual(got["state"], "observed")
        self.assertEqual(got["text"], "10.00")
        self.assertFalse(got["cap_hit"])

    def test_capped_lower(self):
        got = rel.assess_ratio("calmar", _row(calmar_dec=-20.0, raw_calmar=-41.5,
                                              calmar_cap_hit=1), mar=0.0)
        self.assertEqual(got["state"], "capped_lower")
        self.assertEqual(got["text"], "≤-20（评分截断）")

    def test_undefined_carries_reason(self):
        got = rel.assess_ratio("calmar", _row(calmar_dec=None, mdd_dec=0.0,
                                              undefined_reasons_json='["zero_drawdown"]'),
                               mar=0.0)
        self.assertEqual(got["state"], "undefined")
        self.assertEqual(got["text"], "不可估计")
        self.assertIn("最大回撤为 0", got["note"])


class ReliabilityTest(unittest.TestCase):
    def test_coarse_mdd_denominator(self):
        got = rel.assess_ratio("calmar", _row(calmar_dec=19.84, raw_calmar=19.84,
                                              calmar_cap_hit=0, mdd_dec=0.0006), mar=0.0)
        self.assertEqual(got["reliability"], "coarse_denominator")
        self.assertAlmostEqual(got["mdd_bp"], 6.0, places=2)

    def test_short_span(self):
        got = rel.assess_ratio("sharpe", _row(period_days=7, sharpe=4.1,
                                              raw_sharpe=4.1, sharpe_cap_hit=0), mar=0.0)
        self.assertEqual(got["reliability"], "short_span")

    def test_low_frequency(self):
        got = rel.assess_ratio("sharpe", _row(obs_freq_days=7.0, sharpe=1.1,
                                              raw_sharpe=1.1, sharpe_cap_hit=0), mar=0.0)
        self.assertEqual(got["reliability"], "low_frequency")

    def test_insufficient_observations(self):
        got = rel.assess_ratio("sharpe", _row(n_obs=20, sharpe=1.1, raw_sharpe=1.1,
                                              sharpe_cap_hit=0), mar=0.0)
        self.assertEqual(got["reliability"], "insufficient_evidence")

    def test_risk_not_estimable(self):
        got = rel.assess_ratio("sortino", _row(risk_estimable=0,
                                               risk_estimable_reason="max_gap_days",
                                               sortino=2.0, raw_sortino=2.0,
                                               sortino_cap_hit=0), mar=0.0)
        self.assertEqual(got["reliability"], "insufficient_evidence")
        self.assertIn("max_gap_days", got["note"])

    def test_sortino_downside_bp_from_identity(self):
        """downside = (annual - mar) / raw_sortino，与 risk.py 恒等。"""
        got = rel.assess_ratio("sortino", _row(annual_dec=0.035, sortino=3.5,
                                               raw_sortino=3.5, sortino_cap_hit=0), mar=0.01)
        self.assertAlmostEqual(got["downside_bp"], round(0.025 / 3.5 * 10000, 2), places=2)


class NormalizeViewTest(unittest.TestCase):
    def test_rankings_aliases(self):
        item = {"period_days": 365, "n_obs": 240, "mdd_1y": 0.0008,
                "annual_1y": 0.04, "sharpe_1y": 4.9, "raw_sharpe_1y": 4.9,
                "sharpe_cap_hit": 0, "sortino": 12.0, "raw_sortino": 26.0,
                "sortino_cap_hit": 1, "calmar": 8.0, "raw_calmar": 8.0,
                "calmar_cap_hit": 0, "obs_freq_days": 1.0, "max_gap_days": 5}
        got = rel.view(item, mar=0.0)
        self.assertEqual(got["sortino"]["text"], "≥10（评分截断）")
        self.assertEqual(got["sharpe"]["text"], "4.90")
        self.assertEqual(got["calmar"]["reliability"], "coarse_denominator")
        self.assertAlmostEqual(got["mdd_bp"], 8.0, places=2)   # 8bp < 10bp 才判分母过粗

    def test_period_fallback(self):
        got = rel.view({"sharpe": 1.0, "raw_sharpe": 1.0}, mar=0.0, period_days=30)
        self.assertEqual(got["period_days"], 30)
        self.assertEqual(got["sharpe"]["reliability"], "short_span")


class Migration0076Test(unittest.TestCase):
    def test_columns_added_by_migrate(self):
        with tempfile.TemporaryDirectory() as tmp:
            conn = sqlite3.connect(str(pathlib.Path(tmp) / "t.db"))
            try:
                db.migrate(conn)
                cols = {r[1] for r in conn.execute("PRAGMA table_info(fund_metric)")}
                for name in ("freq", "mar_per", "mar_annual", "downside_dev_dec"):
                    self.assertIn(name, cols, "0076 未加列 %s" % name)
            finally:
                conn.close()

    def test_engine_writes_terms_conditionally(self):
        self.assertIn('"freq", "mar_per", "mar_annual", "downside_dev_dec"', ENGINE)
        self.assertIn("has_ratio_cols", ENGINE)
        self.assertIn("if has_ratio_cols", ENGINE, "老库必须能降级，不能硬写四列")


class ApiWiringTest(unittest.TestCase):
    def test_rankings_sql_returns_raw_and_cap_hit(self):
        for col in ("m.raw_sharpe AS raw_sharpe_1y", "m.raw_sortino", "m.raw_calmar",
                    "m.sharpe_cap_hit", "m.sortino_cap_hit", "m.calmar_cap_hit",
                    "m.risk_estimable", "m.max_gap_days", "m.obs_freq_days"):
            self.assertIn(col, RANKINGS)

    def test_server_attaches_ratio(self):
        self.assertIn("from ..metrics import reliability as reliability_mod", SERVER)
        self.assertGreaterEqual(SERVER.count("reliability_mod.view("), 3,
                                "榜单/对比/详情三处都必须带 ratio")
        # 摊平键是动态拼的（item["ratio_%s_text" % _rk]），断言字面量 "ratio_sharpe_text"
        # 永远不可能命中——这里断言拼装表达式本身。
        self.assertIn('item["ratio_%s_text" % _rk]', SERVER)
        self.assertIn('item["ratio_%s_reliability" % _rk]', SERVER)

    def test_csv_has_raw_and_display_columns(self):
        self.assertIn("原始值", CSV)
        self.assertIn("显示口径", CSV)
        self.assertIn("可靠性", CSV)


class FrontendContractTest(unittest.TestCase):
    def test_fmtcap_removed(self):
        self.assertNotIn("function fmtCap", APP)
        self.assertIn("function fmtRatio", APP)
        self.assertIn('var RATIO_CAP = { sharpe: 5, sortino: 10, calmar: 20 };', APP)

    def test_cap_mark_not_inferred_from_value(self):
        body = APP[APP.index("function ratioView("):]
        body = body[:body.index("\nfunction fmtRatio(")]
        self.assertNotIn(">= cap", body, "不得用数值比较反推截断")
        self.assertIn('x.state === "capped_upper"', body)

    def test_core_view_excludes_sortino_calmar(self):
        m = re.search(r"var RANK_CORE_KEYS = \[(.*?)\];", APP, re.S)
        keys = re.findall(r'"([a-z0-9_]+)"', m.group(1))
        self.assertNotIn("sortino", keys)
        self.assertNotIn("calmar", keys)
        # Stage 6.24 / VISIBLE-DELIVERY-01：核心视图改为 名称/风格/近3月/近1年/回撤/费用/可投；
        # Sharpe 与家族规模移入风险/全部列组（仍可从列组与 CSV 取），不再占默认首屏。
        self.assertNotIn("sharpe", keys)
        self.assertNotIn("scale", keys)
        self.assertIn("ret_3m", keys)
        self.assertTrue(7 <= len(keys) <= 10, keys)

    def test_default_route_is_rankings(self):
        self.assertIn('|| "rankings"', APP)
        self.assertIn('state.view = VIEWS[view] ? view : "rankings";', APP)

    def test_primary_nav_is_three_tasks(self):
        nav = INDEX[INDEX.index('class="nav-group nav-primary"'):INDEX.index('id="nav-more-btn"')]
        self.assertEqual(re.findall(r'data-view="([a-z-]+)"', nav),
                         ["rankings", "watchlist", "compare"])

    def test_mobile_card_uses_shared_period_helper(self):
        body = APP[APP.index("function rankCard("):]
        body = body[:body.index("\nfunction ")]
        self.assertIn("rankPeriodCell(ctx, r.ret_1y_pct, r.annual_1y)", body)
        # Stage 6.24：移动卡片与桌面核心列一致，默认不再展示 Sharpe，改为近3月。
        self.assertIn("r.ret_3m_pct", body)
        self.assertNotIn('fmtRatio(r, "sharpe")', body)

    def test_mobile_card_buyable_label_not_duplicated(self):
        body = APP[APP.index("function rankCard("):]
        body = body[:body.index("\nfunction ")]
        self.assertIn('rankMetricCell("申赎"', body)
        self.assertNotIn('rankMetricCell("可申购"', body,
                         "标签与徽章文案重复（可申购 可申购）")

    def test_action_columns_always_visible(self):
        """对比勾选与自选星标不属于任何数据列组：切列组不得把它们一起隐藏。"""
        for key in ("cmp", "star"):
            m = re.search(r'\{ key: "%s",[^\n]*' % key, APP)
            self.assertTrue(m, key)
            self.assertIn("always: true", m.group(0), "%s 必须是常显列" % key)
        body = APP[APP.index("function rankVisibleColumns("):]
        body = body[:body.index(chr(10) + "function ")]
        self.assertIn("c.always || keep.indexOf(c.key) >= 0", body)
        # 渲染层：col-extra 是「折叠」标记，操作列不得带它，否则 DOM 有列但视觉被隐藏。
        self.assertIn('(c.core || c.always ? "" : " col-extra")', APP)
        self.assertIn("if (!c.core && !c.always) cls", APP)

    def test_empty_hash_rewrites_to_rankings(self):
        """空 hash 要落成 #/rankings，默认首页可复制、可分享。"""
        self.assertIn('history.replaceState(null, "", "#/rankings")', APP)

    def test_compare_page_chart_first(self):
        """Stage 6.20：图表渲染搬进 renderCompareBody（loadCompare 只负责取数）。

        断言仍然锁同一件事：图表在前、指标表折叠在后。
        """
        body = APP[APP.index("function renderCompareBody("):]
        body = body[:body.index("\nfunction ")]
        self.assertIn("cmp-chart", body)
        self.assertLess(body.index("cmp-chart"), body.index("cmp-table"),
                        "对比页必须图表在前、指标表在后")
        self.assertIn('details class="inline-help cmp-table"', body,
                      "指标对照表必须折叠，避免把图表挤到首屏之外")
        self.assertIn("cmpBasisToggle()", body, "口径切换必须挂在图表卡片里")


class SnapshotEvidenceTest(unittest.TestCase):
    """D-124 / F-130：快照必须带截断证据；无快照必须是可读状态，不是 None。"""

    CONTRACT = "fundana-risk-2026.12.2"

    def setUp(self):
        from fundana.publish import metric_snapshot as ms
        self.ms = ms
        self.tmp = tempfile.TemporaryDirectory()
        self.conn = sqlite3.connect(pathlib.Path(self.tmp.name) / "t.db")
        self.conn.row_factory = sqlite3.Row
        db.migrate(self.conn)

    def tearDown(self):
        self.conn.close()
        self.tmp.cleanup()

    def test_value_columns_carry_cap_evidence(self):
        for col in ("raw_sharpe", "raw_sortino", "raw_calmar",
                    "sharpe_cap_hit", "sortino_cap_hit", "calmar_cap_hit"):
            self.assertIn(col, self.ms.VALUE_COLUMNS)

    def test_no_table_state(self):
        conn = sqlite3.connect(":memory:")
        conn.row_factory = sqlite3.Row
        conn.execute("CREATE TABLE dummy(x)")
        out = self.ms.compare_fund(conn, "000001", formula_contract=self.CONTRACT)
        self.assertIsInstance(out, dict)
        self.assertEqual(out["state"], "no_table")
        self.assertEqual(out["periods"], [])
        self.assertTrue(out["reason"])

    def test_no_publication_state(self):
        out = self.ms.compare_fund(self.conn, "000001", formula_contract=self.CONTRACT)
        self.assertEqual(out["state"], "no_publication")
        self.assertEqual(out["periods"], [])
        self.assertTrue(out["reason"])

    def test_no_rows_state_keeps_publication_identity(self):
        self.conn.execute(
            "INSERT INTO publication(publication_id, run_id, generation, status,"
            " revision_path, nav_as_of, metric_as_of, created_at)"
            " VALUES('p1','r1',102,'committed','revisions/p1.json',"
            " '2026-12-11','2026-12-11','2026-12-12T22:58:33+08:00')")
        self.conn.execute(
            "INSERT INTO publication_metric_snapshot(run_id, fcode, period_days,"
            " formula_contract, end_date, values_json, snapshot_at)"
            " VALUES('r1','000002',365,?, '2026-12-11', ?, '2026-12-12T22:58:33+08:00')",
            (self.CONTRACT, '{"annual_dec": 0.05}'))
        self.conn.commit()
        out = self.ms.compare_fund(self.conn, "000001", formula_contract=self.CONTRACT)
        self.assertEqual(out["state"], "no_rows")
        self.assertEqual(out["generation"], 102)
        self.assertEqual(out["publication_id"], "p1")
        self.assertEqual(out["periods"], [])


class SnapshotProvenanceTest(unittest.TestCase):
    """D-129 CONDITIONAL：回填只能来自唯一 provenance，且必须标注来源。"""

    CONTRACT = "fundana-risk-2026.12.2"

    def setUp(self):
        from fundana.publish import metric_snapshot as ms
        self.ms = ms
        self.conn = sqlite3.connect(":memory:")
        self.conn.row_factory = sqlite3.Row
        db.migrate(self.conn)
        self.conn.execute(
            "INSERT INTO publication(publication_id, run_id, generation, status,"
            " revision_path, nav_as_of, metric_as_of, created_at)"
            " VALUES('p1','r1',102,'committed','revisions/p1.json',"
            " '2026-12-11','2026-12-11','2026-12-12T22:58:33+08:00')")
        self.conn.commit()

    def _metric(self, table, *, annual, computed, invalid=None):
        cols = {r[1] for r in self.conn.execute("PRAGMA table_info(%s)" % table)}
        payload = {"fcode": "000020", "period_days": 365, "formula_contract": self.CONTRACT,
                   "end_date": "2026-12-11", "annual_dec": annual, "computed_at": computed}
        if invalid is not None and "invalid_at" in cols:
            payload["invalid_at"] = invalid
        keys = [k for k in payload if k in cols]
        self.conn.execute(
            "INSERT INTO %s(%s) VALUES(%s)" % (table, ",".join(keys), ",".join("?" * len(keys))),
            tuple(payload[k] for k in keys))
        self.conn.commit()

    def test_migration_adds_provenance(self):
        cols = {r[1] for r in self.conn.execute(
            "PRAGMA table_info(publication_metric_snapshot)")}
        self.assertIn("provenance", cols)

    def test_live_snapshot_is_marked_live(self):
        self._metric("fund_metric", annual=0.05, computed="2026-12-11T01:00:00+08:00")
        out = self.ms.write_snapshot(self.conn, "r1", formula_contract=self.CONTRACT,
                                     metric_as_of="2026-12-11", source="live",
                                     codes=["000020"])
        self.assertEqual(out["rows"], 1)
        prov = self.conn.execute("SELECT provenance FROM publication_metric_snapshot"
                                 " WHERE run_id='r1' AND fcode='000020'").fetchone()[0]
        self.assertEqual(prov, "live")

    def test_reconstruct_marks_backfill(self):
        self._metric("fund_metric_invalid", annual=0.04,
                     computed="2026-12-11T01:00:00+08:00", invalid="2026-12-13T01:00:00+08:00")
        out = self.ms.reconstruct(self.conn, "r1",
                                  published_at="2026-12-12T22:58:33+08:00",
                                  formula_contract=self.CONTRACT, codes=["000020"])
        self.assertEqual(out["rows"], 1)
        prov = self.conn.execute("SELECT provenance FROM publication_metric_snapshot"
                                 " WHERE run_id='r1' AND fcode='000020'").fetchone()[0]
        self.assertEqual(prov, "backfill")

    def test_reconstruct_skips_ambiguous_provenance(self):
        self._metric("fund_metric", annual=0.05, computed="2026-12-11T01:00:00+08:00")
        self._metric("fund_metric_invalid", annual=0.04,
                     computed="2026-12-11T02:00:00+08:00", invalid="2026-12-13T01:00:00+08:00")
        out = self.ms.reconstruct(self.conn, "r1",
                                  published_at="2026-12-12T22:58:33+08:00",
                                  formula_contract=self.CONTRACT, codes=["000020"])
        self.assertEqual(out["skipped_ambiguous"], 1)
        self.assertEqual(out["rows"], 0, "两个来源值不同就不能猜")
        n = self.conn.execute("SELECT COUNT(*) FROM publication_metric_snapshot").fetchone()[0]
        self.assertEqual(n, 0)

    def test_compare_fund_exposes_provenance(self):
        self._metric("fund_metric", annual=0.05, computed="2026-12-11T01:00:00+08:00")
        self.ms.write_snapshot(self.conn, "r1", formula_contract=self.CONTRACT,
                               metric_as_of="2026-12-11", source="live",
                               codes=["000020"])
        out = self.ms.compare_fund(self.conn, "000020", formula_contract=self.CONTRACT)
        self.assertEqual(out["provenance"], "live")
        self.assertEqual(out["periods"][0]["provenance"], "live")


class FrontendSnapshotContractTest(unittest.TestCase):
    def test_no_fmtcap_call_left(self):
        self.assertNotIn("fmtCap(", APP, "旧猜截断函数必须彻底消失")

    def test_fmt_snap_ratio_requires_cap_hit(self):
        start = APP.index("function fmtSnapRatio(")
        body = APP[start:APP.index("function ", start + 10)]
        self.assertIn("hit === 1", body)
        self.assertNotIn(">= cap", body)

    def test_snapshot_block_states_are_named(self):
        for st in ("no_table", "no_publication", "no_snapshot", "no_rows"):
            self.assertIn(st + ":", APP)
        self.assertIn("SNAPSHOT_STATE_TITLE", APP)


class HoldingsEvidenceWiringTest(unittest.TestCase):
    """F-110：采集当场写披露台账，而不是靠事后手工 CLI。"""

    def setUp(self):
        from fundana import db
        self.conn = sqlite3.connect(":memory:")
        self.conn.row_factory = sqlite3.Row
        db.migrate(self.conn)

    def _rows(self, code, period, items, sha="sha-a"):
        self.conn.executemany(
            "INSERT INTO src_zqcc_holding(code, report_period, observed_at, bond_code,"
            " bond_name, pct_nav, market_value_wan, raw_sha256)"
            " VALUES(?,?,?,?,?,?,?,?)",
            [(code, period, "2026-11-01T00:00:00+08:00", b, "债" + b, p, 100.0, sha)
             for b, p in items])
        self.conn.commit()

    def test_record_period_writes_scope_and_is_idempotent(self):
        from fundana import holdings_evidence as h
        self._rows("000001", "2026-09-30", [("a", 4.0), ("b", 3.0), ("c", 2.0),
                                           ("d", 1.5), ("e", 1.0)])
        first = h.record_period(self.conn, "000001", "2026-09-30", now="2026-11-02T00:00:00+08:00")
        self.assertTrue(first["written"])
        self.assertEqual(first["n_holdings"], 5)
        self.assertAlmostEqual(first["sum_pct"], 11.5)
        again = h.record_period(self.conn, "000001", "2026-09-30", now="2026-11-03T00:00:00+08:00")
        self.assertFalse(again["written"], "同内容重灌必须是 unchanged")
        self.assertEqual(again["reason"], "unchanged")
        n = self.conn.execute("SELECT COUNT(*) FROM fund_holding_disclosure_version"
                              " WHERE fcode='000001'").fetchone()[0]
        self.assertEqual(n, 1)

    def test_record_period_revision_appends_version(self):
        from fundana import holdings_evidence as h
        self._rows("000002", "2026-09-30", [("a", 4.0), ("b", 3.0)])
        h.record_period(self.conn, "000002", "2026-09-30", now="2026-11-02T00:00:00+08:00")
        self.conn.execute("UPDATE src_zqcc_holding SET pct_nav=9.0"
                          " WHERE code='000002' AND bond_code='a'")
        self.conn.commit()
        res = h.record_period(self.conn, "000002", "2026-09-30", now="2026-11-04T00:00:00+08:00")
        self.assertTrue(res["written"])
        self.assertTrue(res["revision"])
        self.assertEqual(res["version"], 2)
        vers = [r[0] for r in self.conn.execute(
            "SELECT version FROM fund_holding_disclosure_version WHERE fcode='000002'"
            " ORDER BY version")]
        self.assertEqual(vers, [1, 2], "旧版本必须保留")

    def test_suspect_sum_is_recorded_with_basis(self):
        from fundana import holdings_evidence as h
        self._rows("000003", "2026-09-30", [("a", 70.0), ("b", 60.0)])
        res = h.record_period(self.conn, "000003", "2026-09-30")
        self.assertTrue(res["written"])
        self.assertEqual(res["scope"], "suspect_sum")
        self.assertIn(">110", res["basis"])

    def test_collect_path_records_disclosure(self):
        from fundana import collect
        blocks = [{"period": "2026-09-30",
                   "rows": [{"bond_code": "a", "bond_name": "债a", "pct_nav": 5.0,
                             "market_value_wan": 10.0},
                            {"bond_code": "b", "bond_name": "债b", "pct_nav": 4.0,
                             "market_value_wan": 8.0}]}]
        n = collect._write_zqcc_blocks(self.conn, "000004", blocks,
                                       "2026-11-01T00:00:00+08:00", "sha-x")
        self.assertEqual(n, 2)
        row = self.conn.execute(
            "SELECT scope, n_holdings, sum_pct, source, raw_sha256"
            " FROM fund_holding_disclosure WHERE fcode='000004'").fetchone()
        self.assertIsNotNone(row, "采集必须当场写台账")
        self.assertEqual(row["n_holdings"], 2)
        self.assertAlmostEqual(row["sum_pct"], 9.0)
        self.assertEqual(row["source"], "em_zqcc")
        self.assertEqual(row["raw_sha256"], "sha-x")

    def test_missing_ledger_table_degrades(self):
        from fundana import holdings_evidence as h
        self.conn.execute("DROP TABLE fund_holding_disclosure")
        self.conn.execute("DROP TABLE fund_holding_disclosure_version")
        self._rows("000005", "2026-09-30", [("a", 1.0)])
        res = h.record_period(self.conn, "000005", "2026-09-30")
        self.assertFalse(res["written"])
        self.assertEqual(res["reason"], "no_ledger_table")


class FeeTermWiringTest(unittest.TestCase):
    """D-127：费率条款与份额族真实持久化 + PIT 读取。"""

    def setUp(self):
        from fundana import db
        self.conn = sqlite3.connect(":memory:")
        self.conn.row_factory = sqlite3.Row
        db.migrate(self.conn)

    def _parsed(self):
        return {
            "purchase": [{"amount_lo_cny": 0.0, "amount_hi_cny": 1_000_000.0,
                          "rate_pct": 0.08, "discount_pct": 0.008, "fixed_cny": None,
                          "label": "100万以下"}],
            "subscription": [{"amount_lo_cny": 0.0, "amount_hi_cny": 1_000_000.0,
                              "rate_pct": 0.06, "discount_pct": None, "fixed_cny": None,
                              "label": "认购"}],
            "redemption": [{"days_lo": 0, "days_hi": 7, "rate_pct": 1.5,
                            "discount_pct": None, "fixed_cny": None, "label": "7天内"},
                           {"days_lo": 7, "days_hi": None, "rate_pct": 0.0,
                            "discount_pct": None, "fixed_cny": None, "label": "7天以上"}],
            "operating": {"mgr_fee_pct": 0.30, "trust_fee_pct": 0.10,
                          "sales_fee_pct": 0.20},
        }

    def test_write_fee_terms_idempotent_and_kinds(self):
        from fundana.fees import store
        first = store.write_fee_terms(self.conn, "000010", self._parsed(),
                                      "2026-12-01T00:00:00+08:00", "sha1")
        self.assertEqual(first["terms"], 7)     # 1 purchase + 1 subscription + 2 redeem + 3 meta
        again = store.write_fee_terms(self.conn, "000010", self._parsed(),
                                      "2026-12-01T00:00:00+08:00", "sha1")
        self.assertEqual(again["terms"], 7)
        n = self.conn.execute("SELECT COUNT(*) FROM fund_fee_term WHERE fcode='000010'"
                              ).fetchone()[0]
        self.assertEqual(n, 7, "同观测时刻重写必须覆盖而不是堆积")
        kinds = {r[0] for r in self.conn.execute(
            "SELECT fee_kind FROM fund_fee_term WHERE fcode='000010'")}
        self.assertEqual(kinds, {"purchase", "redeem", "manage", "custody", "service"})
        stages = {r[0] for r in self.conn.execute(
            "SELECT stage FROM fund_fee_term WHERE fcode='000010' AND stage IS NOT NULL")}
        self.assertEqual(stages, {"purchase", "subscription"})

    def test_terms_from_db_prefers_fee_term(self):
        from fundana.fees import store, applicability as ap
        store.write_fee_terms(self.conn, "000011", self._parsed(),
                              "2026-12-01T00:00:00+08:00", "sha1")
        terms = ap.terms_from_db(self.conn, "000011")
        self.assertTrue(terms)
        self.assertEqual({t.source for t in terms}, {"em_jjfl"})
        self.assertTrue(all(t.available_at for t in terms))
        redeem = [t for t in terms if t.fee_kind == "redeem"]
        self.assertEqual(len(redeem), 2)
        self.assertIsNotNone(redeem[0].day_band)

    def test_fee_term_pit_filter(self):
        from fundana.fees import store, applicability as ap
        store.write_fee_terms(self.conn, "000012", self._parsed(),
                              "2026-12-01T00:00:00+08:00", "sha1")
        self.assertTrue(ap.terms_from_fee_term(self.conn, "000012", as_of="2026-12-05"))
        self.assertEqual(ap.terms_from_fee_term(self.conn, "000012", as_of="2026-11-30"), [],
                         "as_of 之前的观测不可用")

    def test_write_share_family_keeps_confidence(self):
        from fundana.fees import store
        res = store.write_share_family(self.conn, "000013", "某某债券A", "某某基金")
        self.assertEqual(res["share_class"], "A")
        self.assertIn(res["confidence"], ("derived", "inferred", "confirmed", "unknown"))
        row = self.conn.execute("SELECT family_key, share_class, confidence, evidence_json"
                                " FROM fund_share_family WHERE fcode='000013'").fetchone()
        self.assertIn("::", row["family_key"])
        self.assertEqual(row["share_class"], "A")
        self.assertIn("raw_name", row["evidence_json"])
        res2 = store.write_share_family(self.conn, "000013", "某某债券C", "某某基金")
        self.assertEqual(res2["share_class"], "C")
        n = self.conn.execute("SELECT COUNT(*) FROM fund_share_family WHERE fcode='000013'"
                              ).fetchone()[0]
        self.assertEqual(n, 1, "同一基金只有一行，内容更新而不是追加")

    def test_collect_fee_one_reports_terms(self):
        src = pathlib.Path("fundana/collect.py").read_text(encoding="utf-8")
        self.assertIn("write_fee_terms(", src)
        self.assertIn("write_share_family(", src)


if __name__ == "__main__":
    unittest.main()
