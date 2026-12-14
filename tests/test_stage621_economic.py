"""Stage 6.21 · F-148：逐观测步骤的经济证据分类、窗口隔离与快照不可变。

三条断言线：

1. 真实涨跌不再被当成"未证实拆分"丢弃（旧实现 128 条里 122 条是真实行情）；
2. 无法确认的极端台阶（013835 单日 +221%）不进入正式收益/风险，窗口被隔离并留证；
3. 发布快照只插入不覆盖，内容冲突走独立 assessment。
"""
import json
import sqlite3
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path

from fundana import db
from fundana.metrics import engine, evidence, identity
from fundana.metrics import window as window_mod
from fundana.publish import metric_snapshot

R = window_mod.NavRow


class StubCfg:
    def __init__(self, root: Path):
        self.app = {"db": {"busy_timeout_ms": 15000, "wal": False}}
        self.db_path = root / "t.db"
        self.raw_dir = root / "raw"
        self.report_root = root / "reports"
        self.freeze_dir = root / "freeze"
        self.code_version = "6.21.0"

    def get(self, *keys, default=None):
        return default


def _days(n, start="2026-01-01"):
    s = date.fromisoformat(start)
    return [(s + timedelta(days=i)).isoformat() for i in range(n)]


def _win(rows, end):
    return window_mod.build_window(rows, 365, end, 7, None)


class StructuralProportionalTest(unittest.TestCase):
    """acc = 2·unit 的结构比例字段：任何真实大涨都满足"同比例"。"""

    def test_real_move_with_matching_growth_is_kept(self):
        days = _days(3)
        rows = [R(days[0], 1.0000, 2.0000, None),
                R(days[1], 1.1300, 2.2600, 13.0),
                R(days[2], 1.1310, 2.2620, 0.09)]
        win = _win(rows, days[2])
        returns, _b, _p = window_mod.resolve_returns(win, None, {})
        self.assertEqual(len(returns), 2)
        self.assertAlmostEqual(returns[0], 0.13, places=9)   # 旧实现会丢掉这一步
        self.assertEqual(win.unconfirmed_steps, 0)
        self.assertEqual(win.market_move_rows, 1)
        self.assertEqual(win.split_unproven, 0)

    def test_missing_growth_on_split_like_step_is_isolated(self):
        # growth 缺失时无法区分"真实大涨"与"未复权拆分"：保留原记录、隔离该步，
        # 不得按净值差猜收益（Stage 6.21 §F-148）。
        days = _days(2)
        rows = [R(days[0], 1.0, 2.0, None), R(days[1], 1.13, 2.26, None)]
        win = _win(rows, days[1])
        returns, _b, _p = window_mod.resolve_returns(win, None, {})
        self.assertEqual(returns, [])
        self.assertEqual(win.level_derived_rows, 0)
        self.assertEqual(win.unconfirmed_steps, 1)
        self.assertEqual(win.step_evidence[0]["reason"], "split_like_growth_missing")
        self.assertEqual(win.step_evidence[0]["decision"], evidence.DROP_UNCONFIRMED)


class ExtremeStepTest(unittest.TestCase):
    """013835：10-08 1.004 → 10-09 3.2275（+221.46%），事件表无记录。"""

    def _series(self):
        days = _days(3, "2026-10-08")
        return days, [R(days[0], 1.0040, 1.0040, -0.01),
                      R(days[1], 3.2275, 3.2275, 221.46),
                      R(days[2], 3.2288, 3.2288, 0.04)]

    def test_extreme_step_is_isolated(self):
        days, rows = self._series()
        win = _win(rows, days[2])
        returns, _b, _p = window_mod.resolve_returns(win, None, {})
        # 极端台阶本身不产生收益；后续正常观测仍按 growth 计入。
        self.assertEqual(len(returns), 1)
        self.assertAlmostEqual(returns[0], 0.0004, places=9)
        self.assertEqual(win.unconfirmed_steps, 1)
        ev = win.step_evidence[0]
        self.assertEqual(ev["reason"], "extreme_level_shift_no_event")
        self.assertEqual(ev["decision"], evidence.DROP_UNCONFIRMED)

    def test_classify_marks_extreme_even_when_growth_agrees(self):
        ev = evidence.classify_step(
            prev_date="2026-10-08", cur_date="2026-10-09",
            unit_prev=1.004, unit_cur=3.2275, acc_prev=1.004, acc_cur=3.2275,
            growth_pct=221.46, ratio=3.2146, split_kind="unproven")
        self.assertEqual(ev.step_class, evidence.INSUFFICIENT_EVIDENCE)
        self.assertEqual(ev.decision, evidence.DROP_UNCONFIRMED)


class CleanSplitTest(unittest.TestCase):
    def test_clean_split_with_flat_growth_is_zero_return(self):
        days = _days(2)
        rows = [R(days[0], 2.0000, 4.0000, None), R(days[1], 1.0000, 2.0000, 0.0)]
        win = _win(rows, days[1])
        returns, _b, _p = window_mod.resolve_returns(win, None, {})
        self.assertEqual(returns, [0.0])
        self.assertEqual(win.split_zero_rows, 1)
        self.assertEqual(win.unconfirmed_steps, 0)

    def test_clean_factor_with_matching_drop_is_zero(self):
        # 1 拆 2 + growth -50%：供应商用未复权的单位净值算 growth，比例又是标准因子。
        # 经济收益仍是 0；记 -50% 等于把拆分当亏损，记 CONFLICT 会把整只基金打成 NULL。
        days = _days(2)
        rows = [R(days[0], 2.0000, 4.0000, None), R(days[1], 1.0000, 2.0000, -50.0)]
        win = _win(rows, days[1])
        returns, _b, _p = window_mod.resolve_returns(win, None, {})
        self.assertEqual(returns, [0.0])
        self.assertEqual(win.split_zero_rows, 1)
        self.assertEqual(win.unconfirmed_steps, 0)
        self.assertEqual(win.step_evidence[0]["reason"], "clean_factor_growth_unadjusted")

    def test_scale_change_with_flat_growth_is_zero(self):
        # 货币 ETF 报价单位 1 元/份 → 100 元/百份（511010 类），growth=0：经济收益 0。
        days = _days(2)
        rows = [R(days[0], 1.0052, 1.0052, None), R(days[1], 100.8347, 100.8347, 0.0)]
        win = _win(rows, days[1])
        returns, _b, _p = window_mod.resolve_returns(win, None, {})
        self.assertEqual(returns, [0.0])
        self.assertEqual(win.split_zero_rows, 1)
        self.assertEqual(win.step_evidence[0]["reason"], "scale_factor_flat")

    def test_pseudo_zero_growth_on_split_like_step_is_isolated(self):
        # growth 恒 0 占位但净值跳 5.7%：未复权拆分与 growth 占位无法区分 → 隔离。
        days = _days(2)
        rows = [R(days[0], 1.6120, 1.6120, None), R(days[1], 1.5200, 1.5200, 0.0)]
        win = _win(rows, days[1])
        returns, _b, _p = window_mod.resolve_returns(win, None, {})
        self.assertEqual(returns, [])
        self.assertEqual(win.level_derived_rows, 0)
        self.assertEqual(win.unconfirmed_steps, 1)
        self.assertEqual(win.step_evidence[0]["reason"], "split_unproven_pseudo_zero_growth")


class EngineIsolationTest(unittest.TestCase):
    """指标级：被隔离的窗口不出正式数值，证据计数落库。"""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.cfg = StubCfg(Path(self.tmp.name))
        self.conn = sqlite3.connect(":memory:")
        self.conn.row_factory = sqlite3.Row
        db.migrate(self.conn)

    def tearDown(self):
        self.conn.close()
        self.tmp.cleanup()

    def _insert(self, fcode, rows):
        for r in rows:
            self.conn.execute(
                "INSERT INTO fund_nav_daily(fcode, nav_date, unit_nav, acc_nav, growth_pct,"
                " nav_source) VALUES(?,?,?,?,?,'test')",
                (fcode, r.nav_date, r.unit_nav, r.acc_nav, r.growth_pct))
        self.conn.commit()

    def test_dry_run_reports_unconfirmed_window(self):
        days = _days(40, "2026-09-01")
        rows = [R(d, 1.0 + 0.0001 * i, 1.0 + 0.0001 * i, 0.01) for i, d in enumerate(days)]
        rows[20] = R(days[20], 3.2, 3.2, 220.0)
        self._insert("990013", rows)
        out = engine.compute_fund(self.conn, self.cfg, "990013", days[-1], dry_run=True)
        d30 = out["dry"][30]
        self.assertIsNone(d30["annual_dec"])
        self.assertIsNone(d30["sharpe"])
        self.assertIn("unconfirmed_steps", " ".join(d30["undefined_reasons"]))
        self.assertTrue(any(r.startswith("unconfirmed_steps:") for r in d30["undefined_reasons"]))

    def test_written_metric_carries_evidence_and_step_rows(self):
        days = _days(40, "2026-09-01")
        rows = [R(d, 1.0 + 0.0001 * i, 1.0 + 0.0001 * i, 0.01) for i, d in enumerate(days)]
        rows[20] = R(days[20], 3.2, 3.2, 220.0)
        self._insert("990014", rows)
        engine.compute_fund(self.conn, self.cfg, "990014", days[-1])
        row = self.conn.execute(
            "SELECT return_evidence, unconfirmed_steps, calc_sha FROM fund_metric"
            " WHERE fcode='990014' AND period_days=30").fetchone()
        self.assertEqual(row["return_evidence"], "unconfirmed")
        self.assertGreaterEqual(row["unconfirmed_steps"], 1)
        self.assertTrue(row["calc_sha"])
        steps = self.conn.execute(
            "SELECT step_class, decision FROM nav_step_evidence WHERE fcode='990014'").fetchall()
        self.assertTrue(steps)
        self.assertTrue(all(s["decision"] == evidence.DROP_UNCONFIRMED for s in steps))

    def test_confirmed_window_has_evidence_flag(self):
        days = _days(40, "2026-09-01")
        rows = [R(d, 1.0 + 0.0002 * i, 1.0 + 0.0002 * i, 0.02) for i, d in enumerate(days)]
        self._insert("990015", rows)
        engine.compute_fund(self.conn, self.cfg, "990015", days[-1])
        row = self.conn.execute(
            "SELECT return_evidence, unconfirmed_steps FROM fund_metric"
            " WHERE fcode='990015' AND period_days=30").fetchone()
        self.assertEqual(row["return_evidence"], "confirmed")
        self.assertEqual(row["unconfirmed_steps"], 0)


class SnapshotImmutabilityTest(unittest.TestCase):
    def setUp(self):
        self.conn = sqlite3.connect(":memory:")
        self.conn.row_factory = sqlite3.Row
        db.migrate(self.conn)
        for fcode, period, end in (("990020", 30, "2026-12-11"),):
            self.conn.execute(
                "INSERT INTO fund_metric(fcode, period_days, formula_contract, end_date,"
                " total_return_pct, annual_dec, computed_at, return_evidence, calc_sha)"
                " VALUES(?,?,?,?,?,?,?,?,?)",
                (fcode, period, "fundana-risk-2026.12.2", end, 1.5, 1.2,
                 "2026-12-11T22:00:00+08:00", "confirmed", "abc123"))
        self.conn.commit()

    def tearDown(self):
        self.conn.close()

    def _write(self, at="2026-12-11T22:58:00+08:00"):
        return metric_snapshot.write_snapshot(
            self.conn, "run1", formula_contract="fundana-risk-2026.12.2",
            codes=["990020"], at=at)

    def test_same_content_is_idempotent(self):
        first = self._write()
        self.assertEqual(first["immutability"]["inserted"], 1)
        second = self._write("2026-12-11T23:10:00+08:00")
        self.assertEqual(second["immutability"]["unchanged"], 1)
        self.assertEqual(second["immutability"]["inserted"], 0)
        rows = self.conn.execute("SELECT COUNT(*) FROM publication_metric_snapshot").fetchone()[0]
        self.assertEqual(rows, 1)

    def test_different_content_does_not_overwrite(self):
        self._write()
        self.conn.execute("UPDATE fund_metric SET total_return_pct=9.9,"
                          " computed_at='2026-12-12T09:00:00+08:00' WHERE fcode='990020'")
        self.conn.commit()
        out = self._write("2026-12-12T09:05:00+08:00")
        self.assertEqual(out["immutability"]["conflict"], 1)
        self.assertEqual(out["conflicts"], 1)
        frozen = json.loads(self.conn.execute(
            "SELECT values_json FROM publication_metric_snapshot").fetchone()[0])
        self.assertAlmostEqual(frozen["total_return_pct"], 1.5)   # live 原值仍在
        assess = self.conn.execute(
            "SELECT kind, live_content_sha, new_content_sha FROM publication_metric_assessment"
        ).fetchall()
        self.assertEqual(len(assess), 1)
        self.assertEqual(assess[0]["kind"], "content_mismatch")
        self.assertNotEqual(assess[0]["live_content_sha"], assess[0]["new_content_sha"])

    def test_content_sha_ignores_key_order(self):
        a = metric_snapshot.content_sha('{"a":1,"b":2}')
        b = metric_snapshot.content_sha('{ "b" : 2 , "a" : 1 }')
        self.assertEqual(a, b)


class IdentityTest(unittest.TestCase):
    def test_normalize_strips_comments_and_blank_lines(self):
        src = "x = 1  # note\n\n\ny = 2\t\n"
        self.assertEqual(identity.normalize_source(src), "x = 1\ny = 2")

    def test_calc_sha_changes_with_economic_input(self):
        kw = dict(contract_id="c", caps={"sharpe": 5.0}, risk_free_rate=0.0164, mar=0.0,
                  trading_days=252, period_days=365, basis="daily_growth_pct", n_obs=250,
                  first_date="2025-01-01", last_date="2026-01-01")
        a = identity.calc_sha(nav_sig="aaa", **kw)
        b = identity.calc_sha(nav_sig="bbb", **kw)
        self.assertNotEqual(a, b)
        self.assertEqual(len(a), 32)

    def test_fingerprint_report_lists_implementation_files(self):
        rep = identity.fingerprint_report()
        self.assertEqual(len(rep["impl_sha"]), 32)
        for name in ("window.py", "risk.py", "evidence.py"):
            self.assertIn(name, rep["files"])
            self.assertTrue(rep["files"][name]["norm_lines"] > 10)


class SchemaTest(unittest.TestCase):
    def test_new_objects_exist(self):
        conn = sqlite3.connect(":memory:")
        conn.row_factory = sqlite3.Row
        db.migrate(conn)
        tables = {r[0] for r in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table'")}
        self.assertIn("nav_step_evidence", tables)
        self.assertIn("publication_metric_assessment", tables)
        mcols = {r[1] for r in conn.execute("PRAGMA table_info(fund_metric)")}
        self.assertTrue({"return_evidence", "unconfirmed_steps", "calc_sha"} <= mcols)
        scols = {r[1] for r in conn.execute("PRAGMA table_info(publication_metric_snapshot)")}
        self.assertTrue({"written_at", "source_computed_at", "source_row_id",
                         "content_sha", "calc_sha"} <= scols)
        conn.close()


if __name__ == "__main__":
    unittest.main()
