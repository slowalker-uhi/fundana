"""Stage 6.18 §9 / D-118：展示配额影子（quota shadow）回归。

背景（生产事实 gen102）：正式榜名额与"小榜至少占 25%"共用一个容量约束
（engine._formal_board_counts），增强榜只有 12 只合格时稳健榜被压到 36 只，
另有 34 只合格候选仅因 formal_target_trim 出局。用户看到的"稳健榜变短"是
配额耦合，不是基金变差。D-118 要求先把"展示配额"与"质量判定"解耦做成影子。

本测试守五件事：
1. 0074 迁移幂等（二次 migrate 返回 []），只 CREATE，不动既有表；
2. 影子只在通过全部门的候选里扩到 cap，cap 命中就停；
3. 候选不足时影子就短、blocked_reason=insufficient_qualified，绝不补造；
4. 家族/公司/风格上限照旧执行，影子不放宽任何条件；
5. 影子不改变正式 selected；落库失败只记录 shadow_failed，不阻断发布。
"""
from __future__ import annotations

import copy
import json
import tempfile
import unittest
from pathlib import Path

from fundana import board_catalog, db
from fundana.screen import engine, quota


class StubCfg:
    def __init__(self, root: Path):
        self.app = {"db": {"busy_timeout_ms": 15000, "wal": False}}
        self.db_path = root / "t.db"
        self.raw_dir = root / "raw"
        self.report_root = root / "reports"
        self.freeze_dir = root / "freeze"
        self.code_version = "0.1.0"

    def get(self, *keys, default=None):
        return default


def make_cand(code, family=None, company=None, style="bond_short", score=50.0,
              qualified=True, selected=False, reason=None):
    return {"fcode": code, "family_id": family or code,
            "company_name": company, "style_code": style, "score": score,
            "qualified": qualified, "selected": selected,
            "excluded_reason": reason}


def engine_cand(code, family=None, company=None, style="bond_short"):
    return engine.Candidate({"fcode": code, "family_id": family or code,
                             "company_name": company, "style_code": style})


def pick(code, rank, score=90.0):
    return {"fcode": code, "rank": rank,
            "scores": {"rank_score": score, "formal_score": score}}


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.cfg = StubCfg(self.root)
        self.conn = db.connect(self.cfg)
        db.migrate(self.conn)

    def tearDown(self):
        try:
            self.conn.close()
        finally:
            self.tmp.cleanup()


class Migration0074(Base):
    """0074 只 CREATE，且可重复执行。"""

    def test_applied_once_then_idempotent(self):
        row = self.conn.execute(
            "SELECT version FROM schema_migration WHERE version=?",
            ("0074_board_quota_shadow.sql",)).fetchone()
        self.assertIsNotNone(row)
        # 二次迁移：已应用的全跳过，返回空列表
        self.assertEqual(db.migrate(self.conn), [])

    def test_fresh_db_reports_0074(self):
        with tempfile.TemporaryDirectory() as other:
            cfg = StubCfg(Path(other))
            conn = db.connect(cfg)
            try:
                done = db.migrate(conn)
                self.assertIn("0074_board_quota_shadow.sql", done)
            finally:
                conn.close()

    def test_table_shape_and_index(self):
        cols = {r["name"]: r for r in self.conn.execute(
            "PRAGMA table_info(board_quota_shadow)")}
        for name in ("run_id", "board", "cap", "selected", "shadow_selected",
                     "blocked_reason", "detail_json", "created_at"):
            self.assertIn(name, cols)
        # 主键必须是 (run_id, board)：同一 run 重复写入走 UPSERT，不产重复行
        pk = [name for name, c in sorted(cols.items(), key=lambda kv: kv[1]["pk"])
              if c["pk"]]
        self.assertEqual(pk, ["run_id", "board"])
        names = [r["name"] for r in self.conn.execute(
            "SELECT name FROM sqlite_master WHERE type=? AND tbl_name=?",
            ("index", "board_quota_shadow"))]
        self.assertIn("idx_bqs_run_board", names)

    def test_migration_only_creates(self):
        sql = (Path(db.MIGRATIONS) / "0074_board_quota_shadow.sql").read_text(
            encoding="utf-8")
        body = "\n".join(line for line in sql.splitlines()
                         if not line.strip().startswith("--"))
        for forbidden in ("ALTER TABLE", "UPDATE ", "DELETE FROM", "DROP "):
            self.assertNotIn(forbidden, body)
        self.assertIn("CREATE TABLE IF NOT EXISTS board_quota_shadow", body)


class QuotaArithmetic(unittest.TestCase):
    """compute_board_quota 的纯算术：只读入参、只收紧条件。"""

    POLICY = {"family_cap": 1, "company_cap": 2}

    def test_cap_hit(self):
        cands = [make_cand("C%03d" % i, company="co%d" % i, score=100 - i)
                 for i in range(60)]
        row = quota.compute_board_quota("bond_stable", cands, 50, self.POLICY)
        self.assertEqual(row["cap"], 50)
        self.assertEqual(row["selected"], 0)
        self.assertEqual(row["shadow_selected"], 50)
        self.assertIsNone(row["blocked_reason"])
        self.assertEqual(len(row["held_back"]), 10)
        self.assertEqual(row["detail"]["held_back_by_reason"]["cap"], 10)
        self.assertEqual(row["detail"]["cap_note"], "cap_filled")
        # 只截断、不重排：影子就是合格顺序的前 50 只
        self.assertEqual(row["detail"]["shadow_codes"],
                         row["detail"]["eligible_codes"][:50])

    def test_insufficient_qualified_no_fabrication(self):
        cands = [make_cand("A"), make_cand("B"), make_cand("C")]
        row = quota.compute_board_quota("bond_stable", cands, 50, self.POLICY)
        self.assertEqual(row["shadow_selected"], 3)
        self.assertEqual(row["blocked_reason"], "insufficient_qualified")
        self.assertEqual(row["detail"]["cap_shortfall"], 47)
        # 绝不补造：影子成员只能是真实合格候选
        self.assertEqual(sorted(row["detail"]["shadow_codes"]), ["A", "B", "C"])
        self.assertEqual(row["held_back"], [])

    def test_family_dedupe_not_relaxed(self):
        cands = [make_cand("A1", family="F1"), make_cand("A2", family="F1"),
                 make_cand("B", family="F2")]
        row = quota.compute_board_quota("bond_stable", cands, 50, self.POLICY)
        self.assertEqual(row["detail"]["shadow_codes"], ["A1", "B"])
        held = {h["code"]: h for h in row["held_back"]}
        self.assertEqual(held["A2"]["reason"], "family_dedupe")
        self.assertEqual(held["A2"]["source_reason"], "family_cap")

    def test_company_cap_not_relaxed(self):
        cands = [make_cand("A", company="长城"), make_cand("B", company="长城"),
                 make_cand("C", company="长城")]
        row = quota.compute_board_quota("bond_stable", cands, 50, self.POLICY)
        self.assertEqual(row["detail"]["shadow_codes"], ["A", "B"])
        held = {h["code"]: h for h in row["held_back"]}
        self.assertEqual(held["C"]["reason"], "company_cap")

    def test_style_cap_not_relaxed(self):
        cands = [make_cand("S1", score=90), make_cand("S2", score=80),
                 make_cand("S3", score=70)]
        policy = {"family_cap": 1, "company_cap": 2,
                  "style_caps": {"bond_short": 2}}
        row = quota.compute_board_quota("bond_core", cands, 50, policy)
        self.assertEqual(row["detail"]["shadow_codes"], ["S1", "S2"])
        held = {h["code"]: h for h in row["held_back"]}
        self.assertEqual(held["S3"]["reason"], "style_cap")

    def test_quality_gate_never_enters_shadow(self):
        cands = [make_cand("OK1"), make_cand("OK2"),
                 make_cand("BAD1", qualified=False, reason="core_not_full_3y"),
                 make_cand("BAD2", qualified=False, reason="risk_gate")]
        row = quota.compute_board_quota("bond_stable", cands, 50, self.POLICY)
        self.assertEqual(sorted(row["detail"]["shadow_codes"]), ["OK1", "OK2"])
        self.assertEqual(row["blocked_reason"], "insufficient_qualified")
        reasons = {h["code"]: h["reason"] for h in row["held_back"]}
        self.assertEqual(reasons["BAD1"], "quality_gate")
        self.assertEqual(reasons["BAD2"], "quality_gate")

    def test_upstream_window_keeps_order(self):
        cands = [make_cand("A"), make_cand("B"), make_cand("C", selected=True)]
        rules = {"eligible_codes": ["B", "C", "A"], "formal_selected": ["C"]}
        row = quota.compute_board_quota("bond_stable", cands, 3, self.POLICY, rules)
        self.assertEqual(row["detail"]["dedupe_applied"], "upstream")
        self.assertEqual(row["detail"]["shadow_codes"], ["B", "C", "A"])
        self.assertEqual(row["selected"], 1)
        self.assertEqual(row["detail"]["gained"], ["B", "A"])

    def test_shadow_never_drops_formal_member(self):
        cands = [make_cand("A", selected=True), make_cand("B"), make_cand("C")]
        rules = {"eligible_codes": ["A", "B", "C"], "formal_selected": ["A"]}
        row = quota.compute_board_quota("bond_stable", cands, 2, self.POLICY, rules)
        self.assertEqual(row["detail"]["lost"], [])
        self.assertEqual(row["detail"]["warnings"], [])
        # 病态输入：正式成员不在合格窗口里 -> 必须报出来，而不是静默丢掉
        rules2 = {"eligible_codes": ["B", "C"], "formal_selected": ["A"]}
        row2 = quota.compute_board_quota("bond_stable", cands, 2, self.POLICY, rules2)
        self.assertEqual(row2["detail"]["lost"], ["A"])
        self.assertIn("shadow_lost_formal_member", row2["detail"]["warnings"])

    def test_zero_cap(self):
        row = quota.compute_board_quota("bond_stable", [make_cand("A")], 0,
                                        self.POLICY)
        self.assertEqual(row["shadow_selected"], 0)
        self.assertIsNone(row["blocked_reason"])
        self.assertEqual(row["detail"]["cap_note"], "cap_zero")

    def test_summarize(self):
        rows = [quota.compute_board_quota("bond_stable", [make_cand("A")], 50,
                                          self.POLICY)]
        out = quota.summarize(rows)
        self.assertEqual(out["bond_stable"]["cap"], 50)
        self.assertEqual(out["bond_stable"]["shadow_selected"], 1)
        self.assertEqual(out["bond_stable"]["blocked_reason"],
                         "insufficient_qualified")


class CatalogQuota(unittest.TestCase):
    """board_catalog 暴露 cap 与 dedupe，且不破坏既有键。"""

    def test_every_board_exposes_cap_and_dedupe(self):
        for row in board_catalog.catalog():
            self.assertIn("cap", row, row["board"])
            self.assertIn("dedupe", row, row["board"])
            self.assertIsInstance(row["cap"], int)
            self.assertIsInstance(row["dedupe"], dict)
            # 既有键一个都不能少（API 只加不删）
            for key in ("board", "label", "objective", "risk_position",
                        "horizon_days", "pool", "sort", "parent",
                        "evidence_level", "note"):
                self.assertIn(key, row, row["board"])

    def test_stable_and_enhanced_caps_are_independent(self):
        caps = board_catalog.caps()
        self.assertEqual(caps["bond_stable"], quota.DEFAULT_DISPLAY_CAP)
        self.assertEqual(caps["bond_enhanced"], quota.DEFAULT_DISPLAY_CAP)
        # 其余榜沿用既有配额常量，不借影子实现改业务口径
        self.assertEqual(caps["bond_core10"], 10)
        self.assertEqual(caps["bond_long"], 20)
        self.assertEqual(caps["bond_rookie"], 30)

    def test_unknown_board_is_not_guessed(self):
        self.assertEqual(board_catalog.display_cap("bond_nope"), 0)
        self.assertEqual(board_catalog.dedupe_policy("bond_nope"), {})

class _Row:
    def __init__(self, value):
        self.value = value

    def fetchone(self):
        return self.value


class _FailOnceConn:
    """第一次 executemany 抛错、第二次成功的假连接：验证 shadow_failed 回写。"""

    def __init__(self):
        self.payloads = []
        self.commits = 0
        self.rollbacks = 0

    def execute(self, sql, params=()):
        return _Row(("board_quota_shadow",))

    def executemany(self, sql, rows):
        self.payloads.append(list(rows))
        if len(self.payloads) == 1:
            raise RuntimeError("disk I/O error")

    def commit(self):
        self.commits += 1

    def rollback(self):
        self.rollbacks += 1


class EngineShadow(Base):
    """engine 侧：只算不决、落库失败不阻断。"""

    def _fixture(self, n_formal=4, n_tail=6, extra_family=1):
        cands = []
        decisions = {}
        stable = []
        for i in range(n_formal):
            code = "F%03d" % i
            cands.append(engine_cand(code, company="co%03d" % i))
            decisions[code] = {"scores": {"rank_score": 90 - i / 100.0},
                               "style_code": "bond_short"}
            stable.append(pick(code, i + 1, 90 - i / 100.0))
        dropped = []
        for i in range(n_tail):
            code = "T%03d" % i
            cands.append(engine_cand(code, company="tco%03d" % i))
            decisions[code] = {"scores": {"rank_score": 80 - i / 100.0},
                               "style_code": "bond_short"}
            dropped.append({"board": engine.T.BOARD_STABLE, "fcode": code,
                            "reason": "formal_target_trim"})
        for i in range(extra_family):
            code = "X%03d" % i
            # 与 F000 同一家族、不同公司：家族折叠必须先于公司上限生效
            cands.append(engine_cand(code, family="F000",
                                     company="xco%03d" % i))
            decisions[code] = {"scores": {"rank_score": 70 - i / 100.0},
                               "style_code": "bond_short"}
            dropped.append({"board": engine.T.BOARD_STABLE, "fcode": code,
                            "reason": "family_rep_lost"})
        picks = {engine.T.BOARD_STABLE: stable,
                 engine.T.BOARD_ENHANCED: [],
                 "_dropped": dropped}
        return picks, decisions, cands

    def test_rows_expand_qualified_window(self):
        picks, decisions, cands = self._fixture()
        rows = engine._quota_shadow_rows("run1", picks, decisions, cands)
        by_board = {r["board"]: r for r in rows}
        self.assertEqual(set(by_board), set(board_catalog.caps()))
        row = by_board[engine.T.BOARD_STABLE]
        self.assertEqual(row["cap"], 50)
        self.assertEqual(row["selected"], 4)
        # 4 只正式 + 6 只被配额截断的尾部 = 10 只合格窗口
        self.assertEqual(row["shadow_selected"], 10)
        self.assertEqual(len(row["detail"]["gained"]), 6)
        self.assertEqual(row["blocked_reason"], "insufficient_qualified")
        self.assertEqual(row["detail"]["window"], "truncation_tail")
        held = {h["code"]: h for h in row["held_back"]}
        self.assertEqual(held["X000"]["reason"], "family_dedupe")
        self.assertEqual(row["detail"]["binding_limits"], ["family_rep_lost"])

    def test_rows_respect_cap(self):
        picks, decisions, cands = self._fixture(n_formal=40, n_tail=30,
                                                extra_family=0)
        rows = engine._quota_shadow_rows("run1", picks, decisions, cands)
        row = {r["board"]: r for r in rows}[engine.T.BOARD_STABLE]
        self.assertEqual(row["selected"], 40)
        self.assertEqual(row["shadow_selected"], 50)
        self.assertIsNone(row["blocked_reason"])
        self.assertEqual(row["detail"]["held_back_by_reason"]["cap"], 20)

    def test_rows_do_not_mutate_picks_or_decisions(self):
        picks, decisions, cands = self._fixture()
        before = json.dumps([picks, decisions], sort_keys=True, default=str)
        engine._quota_shadow_rows("run1", picks, decisions, cands)
        after = json.dumps([picks, decisions], sort_keys=True, default=str)
        self.assertEqual(before, after)

    def test_rows_never_lose_a_formal_member(self):
        picks, decisions, cands = self._fixture()
        rows = engine._quota_shadow_rows("run1", picks, decisions, cands)
        for row in rows:
            self.assertEqual(row["detail"]["lost"], [], row["board"])
            formal = set(row["detail"]["selected_codes"])
            self.assertTrue(formal.issubset(set(row["detail"]["shadow_codes"])),
                            row["board"])

    def test_persist_writes_and_upserts(self):
        picks, decisions, cands = self._fixture()
        rows = engine._quota_shadow_rows("run1", picks, decisions, cands)
        out = engine._persist_quota_shadow(self.conn, "run1", rows)
        self.assertTrue(out["written"], out)
        first = self.conn.execute(
            "SELECT COUNT(*) AS n FROM board_quota_shadow WHERE run_id=?",
            ("run1",)).fetchone()["n"]
        self.assertEqual(first, len(rows))
        # 重复写入走 UPSERT，不产生重复行
        again = engine._persist_quota_shadow(self.conn, "run1", rows)
        self.assertTrue(again["written"])
        second = self.conn.execute(
            "SELECT COUNT(*) AS n FROM board_quota_shadow WHERE run_id=?",
            ("run1",)).fetchone()["n"]
        self.assertEqual(second, first)
        stable = self.conn.execute(
            "SELECT cap, selected, shadow_selected, blocked_reason, detail_json"
            " FROM board_quota_shadow WHERE run_id=? AND board=?",
            ("run1", engine.T.BOARD_STABLE)).fetchone()
        self.assertEqual((stable["cap"], stable["selected"],
                          stable["shadow_selected"]), (50, 4, 10))
        self.assertEqual(stable["blocked_reason"], "insufficient_qualified")
        self.assertIn("gained", json.loads(stable["detail_json"]))

    def test_persist_without_migration_does_not_raise(self):
        picks, decisions, cands = self._fixture()
        rows = engine._quota_shadow_rows("run1", picks, decisions, cands)
        with tempfile.TemporaryDirectory() as other:
            cfg = StubCfg(Path(other))
            conn = db.connect(cfg)          # 故意不迁移：表不存在
            try:
                out = engine._persist_quota_shadow(conn, "run1", rows)
                self.assertFalse(out["written"])
                self.assertIn("0074", out["reason"] or "")
            finally:
                conn.close()

    def test_run_quota_shadow_records_shadow_failed(self):
        picks, decisions, cands = self._fixture()
        conn = _FailOnceConn()
        summary, write = engine._run_quota_shadow(conn, "run1", picks, decisions,
                                                   cands)
        self.assertFalse(write["written"])
        self.assertEqual(summary[engine.T.BOARD_STABLE]["selected"], 4)
        # 第二次写入只带失败标记，把错误写进 detail
        self.assertEqual(len(conn.payloads), 2)
        for row in conn.payloads[1]:
            self.assertEqual(row[5], "shadow_failed")
            self.assertIn("error", json.loads(row[6]))
        self.assertEqual(conn.rollbacks, 1)

    def test_run_screen_returns_shadow_summary(self):
        src = engine.run_screen.__code__.co_consts
        self.assertIn("board_quota_shadow", src)


if __name__ == "__main__":
    unittest.main()
