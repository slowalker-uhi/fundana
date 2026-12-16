"""D-154 自选工作台：分组、备注编辑、分组筛选、导出列。

只测业务函数与导出契约，不起 HTTP 服务（本仓库没有既有的 HTTP 测试夹具）。
PATCH 路由的存在性用反射检查，避免"前端发了 PATCH，服务端根本没有这个方法"。
"""
from __future__ import annotations

import csv
import inspect
import io
import sqlite3
import tempfile
import unittest
from pathlib import Path

from fundana.api import csv_export
from fundana.api import server as server_mod
from fundana.api import watchlist as wl

SCHEMA = """
CREATE TABLE fund (fcode TEXT PRIMARY KEY, name TEXT, type_text TEXT, estab_date TEXT);
CREATE TABLE fund_style (fcode TEXT PRIMARY KEY, style_code TEXT, confidence TEXT);
CREATE TABLE fund_profile (fcode TEXT PRIMARY KEY, asset_scale_billion REAL,
                           recurring_fee_pct REAL, max_sub_fee_pct REAL);
CREATE TABLE fund_fee_meta (fcode TEXT PRIMARY KEY, mgr_fee_pct REAL, trust_fee_pct REAL,
                            sales_fee_pct REAL, has_discount INTEGER, source TEXT);
CREATE TABLE fund_buyable_daily (fcode TEXT, business_date TEXT, buyable_state TEXT,
                                 purchase_status TEXT, next_open_date TEXT);
CREATE TABLE fund_metric (fcode TEXT, period_days INTEGER, formula_contract TEXT,
                          annual_dec REAL, sharpe REAL, mdd_dec REAL,
                          positive_ratio_pct REAL);
CREATE TABLE fund_nav_daily (fcode TEXT, nav_date TEXT, unit_nav REAL, acc_nav REAL,
                             growth_pct REAL);
CREATE TABLE fund_watchlist (fcode TEXT PRIMARY KEY, added_at TEXT NOT NULL,
                             source TEXT, note TEXT, group_name TEXT, updated_at TEXT);
"""

LEGACY = SCHEMA.replace(", group_name TEXT, updated_at TEXT", "")

SEED = [
    ("000032", "易方达信用债A", "债券型-长债", "2013-04-24", 0.0344, 2.61, 0.0031, 58.0),
    ("000003", "中海可转债A", "债券型-混合二级", "2013-03-20", -0.021, 1.10, 0.051, 47.5),
    ("472007", "汇添富利率债", "债券型-利率债", "2019-12-10", 0.024, 3.04, 0.008, 61.0),
]


class _Base(unittest.TestCase):
    schema = SCHEMA

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.conn = sqlite3.connect(Path(self.tmp.name) / "t.db")
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(self.schema)
        for fcode, name, typ, estab, ann, sharpe, mdd, pos in SEED:
            self.conn.execute("INSERT INTO fund VALUES(?,?,?,?)", (fcode, name, typ, estab))
            self.conn.execute("INSERT INTO fund_metric VALUES(?,365,?,?,?,?,?)",
                              (fcode, "fundana-risk-2026.12.2", ann, sharpe, mdd, pos))
            self.conn.execute("INSERT INTO fund_nav_daily VALUES(?,?,?,?,?)",
                              (fcode, "2026-12-11", 1.0, 1.0, 0.01))
        self.conn.commit()

    def tearDown(self):
        self.conn.close()
        self.tmp.cleanup()


class GroupEditTest(_Base):
    def test_add_with_group_and_filter(self):
        wl.add(self.conn, "000032", "fundana-risk-2026.12.2", group_name="核心仓")
        wl.add(self.conn, "000003", "fundana-risk-2026.12.2")
        self.assertEqual([r["fcode"] for r in
                          wl.list_filtered(self.conn, "fundana-risk-2026.12.2", "核心仓")],
                         ["000032"])
        # 空串 = 只看未分组
        self.assertEqual([r["fcode"] for r in
                          wl.list_filtered(self.conn, "fundana-risk-2026.12.2", "")],
                         ["000003"])
        # 不传 = 全部
        self.assertEqual(len(wl.list_filtered(self.conn, "fundana-risk-2026.12.2")), 2)

    def test_update_note_and_group(self):
        wl.add(self.conn, "000032", "fundana-risk-2026.12.2", note="老备注", group_name="A")
        item = wl.update_item(self.conn, "000032", "fundana-risk-2026.12.2",
                              note="新备注", group_name="B")
        self.assertEqual(item["note"], "新备注")
        self.assertEqual(item["group_name"], "B")
        self.assertTrue(item["updated_at"])
        # None = 不动
        item = wl.update_item(self.conn, "000032", "fundana-risk-2026.12.2", note=None,
                              group_name="C")
        self.assertEqual(item["note"], "新备注")
        self.assertEqual(item["group_name"], "C")
        # 空串 = 清空
        item = wl.update_item(self.conn, "000032", "fundana-risk-2026.12.2",
                              note="", group_name="")
        self.assertIsNone(item["note"])
        self.assertIsNone(item["group_name"])

    def test_groups_counts_include_ungrouped(self):
        wl.add(self.conn, "000032", "fundana-risk-2026.12.2", group_name="核心仓")
        wl.add(self.conn, "472007", "fundana-risk-2026.12.2", group_name="核心仓")
        wl.add(self.conn, "000003", "fundana-risk-2026.12.2")
        got = {g["group_name"]: g["count"] for g in wl.groups(self.conn)}
        self.assertEqual(got, {"核心仓": 2, "": 1})

    def test_update_missing_code_returns_none(self):
        self.assertIsNone(wl.update_item(self.conn, "999999", "fundana-risk-2026.12.2", note="x"))


class LegacySchemaTest(_Base):
    schema = LEGACY

    def test_legacy_schema_still_lists_and_adds(self):
        self.assertFalse(wl.has_group_cols(self.conn))
        item = wl.add(self.conn, "000032", "fundana-risk-2026.12.2", note="无分组列")
        self.assertIsNone(item["group_name"])
        rows = wl.list_items(self.conn, "fundana-risk-2026.12.2")
        self.assertEqual([r["fcode"] for r in rows], ["000032"])
        self.assertEqual(wl.groups(self.conn), [])

    def test_legacy_schema_rejects_group_write(self):
        wl.add(self.conn, "000032", "fundana-risk-2026.12.2")
        with self.assertRaises(wl.WatchlistError):
            wl.update_item(self.conn, "000032", "fundana-risk-2026.12.2", group_name="X")
        # 只改备注仍然可以
        item = wl.update_item(self.conn, "000032", "fundana-risk-2026.12.2", note="ok")
        self.assertEqual(item["note"], "ok")


class ExportColumnTest(_Base):
    def test_watchlist_csv_columns_build(self):
        wl.add(self.conn, "000032", "fundana-risk-2026.12.2", note="备注 A", group_name="核心仓")
        rows = [dict(r) for r in wl.list_items(self.conn, "fundana-risk-2026.12.2")]
        rows[0]["style_label"] = "中长期纯债"
        rows[0]["buyable_label"] = "可申购"
        body = csv_export.build(csv_export.WATCHLIST_COLUMNS, rows)
        self.assertTrue(body.startswith("\ufeff".encode("utf-8")))
        parsed = list(csv.reader(io.StringIO(body.decode("utf-8-sig"))))
        head, first = parsed[0], parsed[1]
        self.assertEqual(len(head), len(csv_export.WATCHLIST_COLUMNS))
        idx = {name: i for i, name in enumerate(head)}
        self.assertEqual(first[idx["基金代码"]], "000032")
        self.assertEqual(first[idx["分组"]], "核心仓")
        self.assertEqual(first[idx["备注"]], "备注 A")
        # Stage 6.25：自选 CSV 与页面核心列一致（累计收益/回撤/成本/指标日）。
        for label in ("近3月累计(%)", "近1年累计(%)", "1年最大回撤(%)", "指标截止日"):
            self.assertIn(label, idx)

    def test_watchlist_columns_cover_group_and_note(self):
        fields = [c[0] for c in csv_export.WATCHLIST_COLUMNS]
        for key in ("fcode", "group_name", "note", "ret_3m_pct", "ret_1y_pct",
                    "mdd_1y_dec", "metric_as_of", "buyable_label"):
            self.assertIn(key, fields)


class ServerRouteTest(unittest.TestCase):
    def test_patch_route_exists(self):
        handler = server_mod.Handler if hasattr(server_mod, "Handler") else None
        if handler is None:                      # 类名可能不同，按方法名找
            handler = next((obj for name, obj in vars(server_mod).items()
                            if inspect.isclass(obj) and hasattr(obj, "do_GET")), None)
        self.assertIsNotNone(handler)
        self.assertTrue(hasattr(handler, "do_PATCH"), "缺少 PATCH 路由：前端保存备注/分组会 404")

    def test_watchlist_handler_accepts_query_string(self):
        handler = next((obj for name, obj in vars(server_mod).items()
                        if inspect.isclass(obj) and hasattr(obj, "_watchlist")), None)
        self.assertIsNotNone(handler)
        params = list(inspect.signature(handler._watchlist).parameters)
        self.assertGreaterEqual(len(params), 2, "self + qs；没有 qs 就没法按分组筛选或导出 CSV")
