"""Stage 6.26 定向回归：AUTO-GAP-01 / ECON-PATH-01 / STATUS-REPORT-01 单测。

只测纯逻辑与最小内存库，不连生产库、不访问网络。
"""
from __future__ import annotations

import json
import sqlite3
import unittest
from datetime import date, timedelta

from fundana import daily_report, ops_health
from fundana.api import insights
from fundana.coverage_evidence import latest_status
from fundana.metrics import window as window_mod

R = window_mod.NavRow


def _rows(n, start="2026-01-01", growth=0.01):
    s = date.fromisoformat(start)
    out = [R((s + timedelta(days=0)).isoformat(), 1.0, 1.0, None)]
    for i in range(1, n):
        out.append(R((s + timedelta(days=i)).isoformat(), 1.0, 1.0, growth * 100))
    return out


class GapPlanFilterTest(unittest.TestCase):
    def setUp(self):
        self.conn = sqlite3.connect(":memory:")
        self.conn.row_factory = sqlite3.Row
        self.conn.execute(
            "CREATE TABLE nav_gap_queue(fcode TEXT, gap_date TEXT, attempts INTEGER,"
            " first_seen_at TEXT, last_attempt_at TEXT, last_status TEXT,"
            " next_attempt_at TEXT, resolved_at TEXT, gave_up_at TEXT,"
            " reason TEXT, priority INTEGER, context_id TEXT,"
            " PRIMARY KEY(fcode, gap_date))")
        rows = [
            ("A", "2026-12-15", 0, "missing_on_as_of"),
            ("B", "2026-12-15", 2, "missing_on_as_of"),
            ("C", "2026-12-12", 0, "historical_gap"),
            ("D", "2026-12-15", 0, "never_nav"),
        ]
        for code, gd, att, reason in rows:
            self.conn.execute(
                "INSERT INTO nav_gap_queue(fcode,gap_date,attempts,first_seen_at,"
                "reason,priority,context_id) VALUES(?,?,?,?,?,?,?)",
                (code, gd, att, "2026-12-15T00:00:00", reason, 1, None))
        self.conn.commit()

    def _codes(self, plan):
        return sorted(r["fcode"] for r in plan["picked"])

    def test_gap_date_and_attempts_below(self):
        plan = ops_health.plan_gaps(self.conn, 10, gap_date="2026-12-15",
                                    attempts_below=2, include_never=False)
        self.assertEqual(self._codes(plan), ["A"])

    def test_exclude_gap_date(self):
        plan = ops_health.plan_gaps(self.conn, 10, exclude_gap_date="2026-12-15")
        self.assertEqual(self._codes(plan), ["C"])

    def test_no_filter_keeps_old_behaviour(self):
        plan = ops_health.plan_gaps(self.conn, 10)
        self.assertEqual(self._codes(plan), ["A", "B", "C", "D"])


class EconPayloadValidityTest(unittest.TestCase):
    def test_valid_window_emits_path_and_verified_flag(self):
        rows = _rows(400)
        win = window_mod.build_window(rows, 365, rows[-1].nav_date, 7, None)
        returns, basis, _proxy = window_mod.resolve_returns(win, win.anchor_row, {})
        s = {"win": win, "returns": returns, "basis": basis,
             "proxy_rows": 0, "events_error": None, "event_meta": {}}
        out = insights._econ_payload(s, start=None, end=rows[-1].nav_date,
                                     common_days=365, days=365)
        self.assertTrue(out["valid"])
        self.assertIsNotNone(out["total_return_pct"])
        self.assertGreaterEqual(len(out["points"]), 2)
        self.assertEqual(out["start"], win.base_date)
        self.assertEqual(out["points"][0]["value"], 100.0)
        self.assertEqual(out["quality"], "primary")

    def test_gap_exceeded_window_is_invalid_and_no_numbers(self):
        rows = _rows(5) + [R("2026-12-15", 1.0, 1.0, 1.0)]
        win = window_mod.build_window(rows, 400, "2026-12-15", 7, None)
        returns, basis, _proxy = window_mod.resolve_returns(win, win.anchor_row, {})
        s = {"win": win, "returns": returns, "basis": basis,
             "proxy_rows": 0, "events_error": None, "event_meta": {}}
        out = insights._econ_payload(s, start=None, end="2026-12-15",
                                     common_days=400, days=400)
        self.assertFalse(out["valid"])
        self.assertIsNone(out["total_return_pct"])
        self.assertIsNone(out["cagr_pct"])
        self.assertIsNone(out["mdd_pct"])
        self.assertEqual(out["points"], [])
        self.assertEqual(out["quality"], "invalid")

    def test_events_error_blocks_numbers(self):
        rows = _rows(400)
        win = window_mod.build_window(rows, 365, rows[-1].nav_date, 7, None)
        returns, basis, _proxy = window_mod.resolve_returns(win, win.anchor_row, {})
        s = {"win": win, "returns": returns, "basis": basis,
             "proxy_rows": 0, "events_error": "OperationalError: boom",
             "event_meta": {}}
        out = insights._econ_payload(s, start=None, end=rows[-1].nav_date,
                                     common_days=365, days=365)
        self.assertFalse(out["valid"])
        self.assertIsNone(out["total_return_pct"])
        self.assertEqual(out["points"], [])

    def test_picks_for_run_multi_board_order(self):
        conn = sqlite3.connect(":memory:")
        conn.row_factory = sqlite3.Row
        conn.execute("CREATE TABLE screen_pick(fcode TEXT, run_id TEXT, board TEXT,"
                     " rank INTEGER, formal_score REAL)")
        conn.execute("INSERT INTO screen_pick VALUES('X','R1','bond_long',2,70)")
        conn.execute("INSERT INTO screen_pick VALUES('X','R1','bond_core',5,80)")
        conn.row_factory = sqlite3.Row
        picks = insights._picks_for_run(conn, "X", "R1")
        self.assertEqual([p["board"] for p in picks], ["bond_core", "bond_long"])


class LatestStatusScopeTest(unittest.TestCase):
    def _conn(self):
        conn = sqlite3.connect(":memory:")
        conn.row_factory = sqlite3.Row
        conn.execute("CREATE TABLE run(run_id TEXT PRIMARY KEY, status TEXT,"
                     " started_at TEXT, finished_at TEXT, notes TEXT, mode TEXT)")
        conn.execute("CREATE TABLE run_context_v2(context_id TEXT PRIMARY KEY,"
                     " run_id TEXT, screen_run_id TEXT, business_date TEXT,"
                     " nav_as_of TEXT, metric_as_of TEXT, coverage_evidence_json TEXT,"
                     " coverage_as_of TEXT, latest_observed_date TEXT, created_at TEXT,"
                     " status TEXT)")
        conn.execute("CREATE TABLE publication(publication_id TEXT, generation INTEGER,"
                     " run_id TEXT, context_id TEXT, nav_as_of TEXT, metric_as_of TEXT,"
                     " created_at TEXT, coverage_as_of TEXT, coverage_evidence_id TEXT,"
                     " coverage_pct REAL, coverage_qualified INTEGER,"
                     " coverage_basis TEXT, status TEXT)")
        return conn

    def test_candidate_is_latest_daily_run_not_formal_snapshot(self):
        conn = self._conn()
        conn.execute("INSERT INTO run VALUES('S1','success','2026-12-15T16:00:00',"
                     "'2026-12-15T16:30:00',NULL,'daily')")
        conn.execute("INSERT INTO run VALUES('R2','skipped','2026-12-15T22:50:00',"
                     "'2026-12-15T22:55:00','{}','daily')")
        conn.execute("INSERT INTO run_context_v2 VALUES('C1','S1','S1','2026-12-15',"
                     "'2026-12-14','2026-12-14',NULL,'2026-12-14','2026-12-14',"
                     "'2026-12-15T16:10:00','ok')")
        conn.execute("INSERT INTO run_context_v2 VALUES('C2','R2',NULL,'2026-12-15',"
                     "NULL,NULL,NULL,'2026-12-15','2026-12-15','2026-12-15T22:51:00',"
                     "'unqualified')")
        conn.execute("INSERT INTO publication VALUES('P1',103,'S1','C1','2026-12-14',"
                     "'2026-12-14','2026-12-15T17:00:00','2026-12-14',NULL,97.8,1,"
                     "'strict_obligation_97','committed')")
        conn.commit()
        st = latest_status(conn)
        self.assertEqual(st["scope"], "candidate")
        self.assertEqual(st["run_id"], "R2")
        self.assertIsNone(st["nav_as_of"])
        self.assertEqual(st["candidate"]["context_id"], "C2")
        self.assertEqual(st["candidate"]["run_status"], "skipped")
        self.assertFalse(st["qualified"])
        self.assertEqual(st["status"], "unverified")
        self.assertEqual(st["formal"]["generation"], 103)
        self.assertEqual(st["formal"]["nav_as_of"], "2026-12-14")
        self.assertEqual(st["generation"], 103)

    def test_domain_collect_run_does_not_mask_rescreen_context(self):
        conn = self._conn()
        conn.execute("INSERT INTO run VALUES('R4','success','2026-12-15T16:34:00',"
                     "'2026-12-15T16:35:00','after repair','rescreen')")
        conn.execute("INSERT INTO run VALUES('R5','success','2026-12-15T16:40:00',"
                     "'2026-12-15T16:40:01','domain=status types=bond','daily')")
        conn.execute("INSERT INTO run_context_v2 VALUES('C4','R4','S4','2026-12-15',"
                     "'2026-12-14','2026-12-14',NULL,'2026-12-14','2026-12-14',"
                     "'2026-12-15T16:34:10','linked')")
        conn.commit()
        st = latest_status(conn)
        self.assertEqual(st["run_id"], "R4")
        self.assertEqual(st["context_id"], "C4")
        conn.close()

    def test_daily_run_without_context_says_so(self):
        conn = self._conn()
        conn.execute("INSERT INTO run VALUES('R1','running','2026-12-15T07:30:00',"
                     "NULL,NULL,'daily')")
        conn.commit()
        st = latest_status(conn)
        self.assertEqual(st["run_id"], "R1")
        self.assertIsNone(st["context_id"])
        self.assertFalse(st["qualified"])
        self.assertIn("尚未建立候选上下文", st["note"])
        self.assertIsNone(st["formal"])

    def test_unqualified_evidence_keeps_strict_code_and_due_strict(self):
        conn = self._conn()
        conn.execute("INSERT INTO run VALUES('R3','skipped','2026-12-16T11:14:09',"
                     "'2026-12-16T11:16:40','{}','daily')")
        ev = {
            "schema_version": "coverage-evidence-v1", "evidence_id": "E3",
            "target_nav_date": "2026-12-15", "status": "unqualified",
            "qualified": False, "blocked_by": ["due_strict_obligation_below_97"],
            "denominator_sums_ok": True,
            "full_88": {"num": 7832, "den": 8746, "pct": 89.5495,
                        "threshold": 88.0, "pass": True},
            "due_97": {"num": 7732, "den": 7938, "pct": 97.4049,
                       "threshold": 97.0, "pass": True},
            "due_strict_97": {"num": 7732, "den": 7991, "pct": 96.7589,
                              "threshold": 97.0, "pass": False},
            "legacy_90": {"num": 7832, "den": 8746, "pct": 89.5495,
                          "threshold": 90.0, "pass": False},
        }
        conn.execute("INSERT INTO run_context_v2 VALUES('C3','R3',NULL,'2026-12-16',"
                     "NULL,NULL,?,'2026-12-15','2026-12-15','2026-12-16T11:14:30',"
                     "'unqualified')", (json.dumps(ev),))
        conn.commit()
        st = latest_status(conn)
        self.assertEqual(st["status"], "unqualified")
        self.assertFalse(st["qualified"])
        # 具体门禁码必须保留，不能被泛化的 coverage_gate_failed 覆盖掉
        self.assertEqual(st["blocked_by"], ["due_strict_obligation_below_97"])
        self.assertNotIn("coverage_gate_failed", st["blocked_by"])
        self.assertEqual(st["due_strict_97"]["pct"], 96.7589)
        self.assertFalse(st["due_strict_97"]["pass"])
        self.assertIn("未达门槛", st["note"])
        self.assertEqual(st["candidate"]["due_strict_97"]["den"], 7991)

    def test_report_strict_gap_text_dynamic(self):
        self.assertEqual(
            daily_report._strict_gap_text(
                {"num": 7732, "den": 7991, "pct": 96.7589,
                 "threshold": 97.0, "pass": False}),
            "（需 7752，差 20 只）")
        self.assertEqual(
            daily_report._strict_gap_text(
                {"num": 7991, "den": 7991, "pct": 100.0,
                 "threshold": 97.0, "pass": True}), "")
        self.assertEqual(daily_report._strict_gap_text({}), "")


class BusinessStatusTest(unittest.TestCase):
    def test_states(self):
        self.assertEqual(daily_report._business_status(
            {"status": "ok", "generation": 103}, None, {})["state"], "formal_updated")
        self.assertEqual(daily_report._business_status(
            {"status": "ok"}, None, {})["state"], "data_updated")
        self.assertEqual(daily_report._business_status(
            {"status": "controlled_skip", "reason": "coverage_below_publish_threshold"},
            None, {})["state"], "blocked")
        # 2026.12.5：本轮自身原因优先于 coverage 的早退后果
        self.assertEqual(daily_report._business_status(
            {"status": "controlled_skip", "reason": "unverified_snapshot_label"},
            None, {"blocked_by": ["coverage_evidence_missing"]})["blocked_by"],
            "unverified_snapshot_label")
        self.assertEqual(daily_report._business_status(
            {"status": "controlled_skip", "reason": "no_material_change"},
            None, {})["state"], "formal_unchanged")
        self.assertEqual(daily_report._business_status(
            {"status": "failed", "stage": "collect"}, None, {})["state"], "failed")
        self.assertEqual(daily_report._business_status(
            {"status": "ok", "generation": 103}, {"active": True}, {})["state"], "held")


if __name__ == "__main__":
    unittest.main()
