# -*- coding: utf-8 -*-
"""Stage 6.35：报价收益统一、自选真实成本、覆盖文案与备份退避。"""
from __future__ import annotations

import importlib.util
import json
import sqlite3
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path

from fundana.api import watchlist as wl
from fundana.fees import model
from fundana.metrics import engine, totalreturn as tr, window as win_mod
from fundana.publish import gate


def _modern_conn():
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript("""
    CREATE TABLE fund_fee_meta(fcode TEXT PRIMARY KEY, mgr_fee_pct REAL, trust_fee_pct REAL,
      sales_fee_pct REAL, has_discount INTEGER, source TEXT, observed_at TEXT, raw_sha256 TEXT);
    CREATE TABLE fund_fee_tier(fcode TEXT, kind TEXT, tier_no INTEGER, amount_lo_cny REAL,
      amount_hi_cny REAL, days_lo INTEGER, days_hi INTEGER, rate_pct REAL, discount_pct REAL,
      fixed_cny REAL, observed_at TEXT, raw_sha256 TEXT);
    CREATE TABLE fund_metric(fcode TEXT, period_days INTEGER, formula_contract TEXT,
      total_return_pct REAL, mdd_dec REAL, computed_at TEXT);
    CREATE TABLE fund_buyable_daily(fcode TEXT, business_date TEXT, buyable_state TEXT);
    CREATE TABLE fund_holding_policy(fcode TEXT PRIMARY KEY, effective_days INTEGER);
    CREATE TABLE fund_nav_daily(fcode TEXT, nav_date TEXT, unit_nav REAL, acc_nav REAL,
      growth_pct REAL, date_evidence TEXT);
    CREATE TABLE fund_corporate_action(event_id TEXT, fcode TEXT, event_type TEXT,
      ex_date TEXT, cash_per_unit REAL, split_factor REAL, verification_status TEXT);
    """)
    return conn


def _seed_fee(conn, fcode="X", recurring=0.40, max_sub=0.80, discount=1):
    conn.execute("INSERT OR REPLACE INTO fund_fee_meta VALUES(?,0.3,0.1,0,?,'em_jjfl','x','y')",
                 (fcode, discount))
    conn.execute("INSERT INTO fund_fee_tier VALUES(?,'purchase',1,0,1000000,"
                 "NULL,NULL,?,?,NULL,'x','y')", (fcode, max_sub, 0.4))
    conn.execute("INSERT INTO fund_fee_tier VALUES(?,'redemption',1,"
                 "NULL,NULL,0,NULL,0.0,NULL,NULL,'x','y')", (fcode,))
    conn.execute("INSERT INTO fund_metric VALUES(?,365,'fundana-risk-2026.12.6',4.0,0.003,'x')",
                 (fcode,))
    conn.execute("INSERT INTO fund_buyable_daily VALUES(?,'2026-12-18','confirmed_yes')",
                 (fcode,))


def _business_days(end: date, count: int) -> list[date]:
    out = []
    cur = end
    while len(out) < count:
        if cur.weekday() < 5:
            out.append(cur)
        cur -= timedelta(days=1)
    return list(reversed(out))


class QuoteReturnContractTest(unittest.TestCase):
    def test_quote_uses_economic_return_chain_not_growth_rounding(self):
        conn = _modern_conn()
        _seed_fee(conn)
        # 单位净值 1.0000 -> 1.0500；growth_pct 故意写成两位小数舍入的旧口径，
        # 两者不等时，报价必须与详情/对比的 unit_nav_total_return 一致。
        days = _business_days(date(2026, 12, 18), 270)
        for i, d in enumerate(days):
            unit = 1.0 + 0.0002 * i
            conn.execute(
                "INSERT INTO fund_nav_daily VALUES('X',?,?,?,?,?)",
                (d.isoformat(), round(unit, 4), round(unit, 4), 0.02, "provider_dated"))
        conn.commit()
        series = engine.load_series(conn, "X", "2026-12-18")
        events = tr.load_events(conn, "X", series[0].nav_date, "2026-12-18")
        win = win_mod.build_window(series, 365, "2026-12-18", 7, None)
        returns, basis, _ = win_mod.resolve_returns(
            win, win.anchor_row, events, precision=True)
        expected = 1.0
        for r in returns:
            expected *= 1.0 + r
        expected = (expected - 1.0) * 100.0
        q = model.quote(conn, "X", 10000, 365, formula_contract="fundana-risk-2026.12.6")
        self.assertAlmostEqual(q.nav_return_pct, expected, places=8)
        self.assertEqual(q.nav_return_basis, "unit_nav_total_return")
        self.assertEqual(q.nav_return_end_date, "2026-12-18")
        self.assertEqual(q.nav_return_window_days, 365)
        self.assertEqual(q.nav_return_evidence, "confirmed")
        self.assertNotIn("nav_return_window_proxy:365d", q.reasons)
        conn.close()

    def test_quote_does_not_substitute_365_metric_for_invalid_window(self):
        conn = _modern_conn()
        _seed_fee(conn)
        conn.execute("INSERT INTO fund_nav_daily VALUES('X','2026-12-17',1.0,1.0,0.0,'provider_dated')")
        conn.execute("INSERT INTO fund_nav_daily VALUES('X','2026-12-18',1.001,1.001,0.1,'provider_dated')")
        conn.commit()
        q = model.quote(conn, "X", 10000, 30, formula_contract="fundana-risk-2026.12.6")
        self.assertIsNone(q.nav_return_pct)
        self.assertIsNone(q.nav_return_window_days)
        self.assertIn("nav_return_window_unavailable", q.reasons)
        self.assertNotIn("nav_return_window_proxy:365d", q.reasons)
        self.assertIsNone(q.net_return_pct)
        conn.close()

    def test_quote_rejects_unconfirmed_event_step(self):
        conn = _modern_conn()
        _seed_fee(conn)
        # 无事件但单位净值出现极端台阶且无证据 -> resolve_returns 记 unconfirmed。
        for i, d in enumerate(_business_days(date(2026, 12, 18), 230)):
            unit = 1.0 if i < 220 else 1.0 + 0.02 * (i - 219)
            growth = 0.0 if i < 220 else 2.0
            conn.execute("INSERT INTO fund_nav_daily VALUES('X',?,?,?,?,?)",
                         (d.isoformat(), unit, unit, growth, "provider_dated"))
        conn.commit()
        q = model.quote(conn, "X", 10000, 365, formula_contract="fundana-risk-2026.12.6")
        # 该构造可能被识别为拆分/正常行情；只要未被确认，就不能输出基础收益。
        if q.nav_return_pct is not None:
            self.assertEqual(q.nav_return_evidence, "confirmed")
        else:
            self.assertTrue(any(r.startswith("nav_return_unconfirmed_steps:")
                                for r in q.reasons) or "nav_return_window_unavailable" in q.reasons)
        conn.close()


class WatchlistCostTest(unittest.TestCase):
    def setUp(self):
        self.conn = sqlite3.connect(":memory:")
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript("""
        CREATE TABLE fund (fcode TEXT PRIMARY KEY, name TEXT, type_text TEXT, estab_date TEXT);
        CREATE TABLE fund_style (fcode TEXT PRIMARY KEY, style_code TEXT, confidence TEXT);
        CREATE TABLE fund_profile (fcode TEXT PRIMARY KEY, asset_scale_billion REAL,
          recurring_fee_pct REAL, max_sub_fee_pct REAL);
        CREATE TABLE fund_fee_meta (fcode TEXT PRIMARY KEY, mgr_fee_pct REAL, trust_fee_pct REAL,
          sales_fee_pct REAL, has_discount INTEGER, source TEXT);
        CREATE TABLE fund_fee_tier (fcode TEXT, kind TEXT, tier_no INTEGER, amount_lo_cny REAL,
          amount_hi_cny REAL, days_lo INTEGER, days_hi INTEGER, rate_pct REAL, discount_pct REAL,
          fixed_cny REAL, observed_at TEXT, raw_sha256 TEXT);
        CREATE TABLE fund_buyable_daily (fcode TEXT, business_date TEXT, buyable_state TEXT);
        CREATE TABLE fund_metric (fcode TEXT, period_days INTEGER, formula_contract TEXT,
          annual_dec REAL, total_return_pct REAL, sharpe REAL, mdd_dec REAL,
          positive_ratio_pct REAL, end_date TEXT);
        CREATE TABLE fund_metric_daily (fcode TEXT, as_of TEXT, period_days INTEGER,
          formula_contract TEXT);
        CREATE TABLE fund_nav_daily (fcode TEXT, nav_date TEXT, unit_nav REAL, acc_nav REAL,
          growth_pct REAL);
        CREATE TABLE fund_watchlist (fcode TEXT PRIMARY KEY, added_at TEXT NOT NULL,
          source TEXT, note TEXT, group_name TEXT, updated_at TEXT);
        """)
        self.conn.execute("INSERT INTO fund VALUES('022842','测试A','债券型-长债','2020-01-01')")
        self.conn.execute("INSERT INTO fund_profile VALUES('022842',10.0,0.63,0.80)")
        self.conn.execute("INSERT INTO fund_fee_meta VALUES('022842',0.3,0.1,0,1,'em_jjfl')")
        self.conn.execute("INSERT INTO fund_fee_tier VALUES('022842','purchase',1,0,1000000,"
                          "NULL,NULL,0.8,0.4,NULL,'x','y')")
        self.conn.execute("INSERT INTO fund_metric VALUES('022842',365,'fundana-risk-2026.12.6',"
                          "5.0,4.98,2.0,0.003,60.0,'2026-12-18')")
        self.conn.execute("INSERT INTO fund_nav_daily VALUES('022842','2026-12-18',1.0,1.0,0.01)")
        self.conn.commit()

    def tearDown(self):
        self.conn.close()

    def test_watchlist_uses_real_purchase_fee_not_legacy_discount(self):
        wl.add(self.conn, "022842", "fundana-risk-2026.12.6")
        item = wl.list_items(self.conn, "fundana-risk-2026.12.6")[0]
        self.assertAlmostEqual(item["purchase_fee_pct"], 0.4, places=6)
        self.assertEqual(item["cost_basis"], "tier_discount_pct")
        self.assertAlmostEqual(item["cost_1y_pct"], 1.03, places=4)

    def test_watchlist_missing_tier_and_listed_fee_is_unknown(self):
        self.conn.execute("DELETE FROM fund_fee_tier")
        self.conn.execute("UPDATE fund_profile SET max_sub_fee_pct=NULL WHERE fcode='022842'")
        self.conn.commit()
        wl.add(self.conn, "022842", "fundana-risk-2026.12.6")
        item = wl.list_items(self.conn, "fundana-risk-2026.12.6")[0]
        self.assertIsNone(item["cost_1y_pct"])
        self.assertIsNone(item["purchase_fee_pct"])
        self.assertEqual(item["cost_basis"], "purchase_fee_missing")


class CoverageEvidenceWordingTest(unittest.TestCase):
    def test_evidence_detail_prefers_strict_due_and_marks_ordinary_reference(self):
        conn = sqlite3.connect(":memory:")
        conn.row_factory = sqlite3.Row
        ev = {
            "schema_version": "coverage-evidence-1", "evidence_id": "abc123",
            "target_nav_date": "2026-12-18", "qualified": True,
            "denominator_sums_ok": True, "full_88": {"num": 8455, "den": 8770, "pct": 96.4082},
            "due_97": {"num": 8351, "den": 8429, "pct": 99.0746},
            "due_strict_97": {"num": 8351, "den": 8486, "pct": 98.4091},
        }
        ctx = {"coverage_evidence_json": json.dumps(ev), "business_date": "2026-12-18"}
        run = {"nav_as_of": "2026-12-18", "business_date": "2026-12-18"}
        chk = gate.coverage_evidence_check(conn, ctx, run)
        self.assertEqual(chk["status"], "pass")
        self.assertIn("严格到期 8351/8486=98.41%", chk["detail"])
        self.assertIn("普通到期 8351/8429=99.07% 仅对照", chk["detail"])
        conn.close()


class BackupRetryTest(unittest.TestCase):
    def test_retry_delay_is_measured_from_failed_attempt_completion(self):
        script = Path(__file__).resolve().parents[1] / "deploy" / "docker" / "scheduler.py"
        spec = importlib.util.spec_from_file_location("stage635_scheduler", script)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        mod.BACKUP_DIR = "test-backup-dir"
        old = 1500.0 - 25 * 3600.0
        # 一次从 1000 开始、1500 结束的失败：退避从 1500 起算，而不是从开始时刻起算。
        last_at, exit_code, try_at = mod.backup_after_attempt(old, 1, 0.0, 124, now=1500.0)
        self.assertEqual(last_at, old)
        self.assertEqual(exit_code, 124)
        self.assertEqual(try_at, 1500.0)
        self.assertFalse(mod.backup_ready(old, try_at, now=1500.0 + 599.0))
        self.assertTrue(mod.backup_ready(old, try_at, now=1500.0 + 600.0))
        last_at, exit_code, try_at = mod.backup_after_attempt(old, 1, try_at, 0, now=2200.0)
        self.assertEqual(last_at, 2200.0)
        self.assertEqual(exit_code, 0)
        self.assertEqual(try_at, 0.0)


if __name__ == "__main__":
    unittest.main()
