"""Stage 6.18 前瞻修复回归：唯一经济观察、幂等重算、完整输入指纹与修订台账（D-119 / F-105~F-109）。

背景（生产只读核实，2026-12-13）：
- forward_observation 218,064 行；旧写法 JOIN forward_member 读到 224,620 行（历史 cohort
  口径），差 23,428 = 5,857 × 4 horizon；全量口径 242,580 vs 218,064 差 24,516 = 6,129 × 4。
- 差额唯一来源是 member 行的合法多角色：4,207 个 (cohort,fcode) 同时是 control_style 与
  control_risk，另有 1,922 行是 control_risk 同角色多 matched_to。多角色不能删、不能唯一化，
  只能按经济观察（cohort+fcode+horizon）聚合。
- 0069 加了 input_hash 但 218,064 行全 NULL：字段存在 ≠ 已接线。

本文件锁定 5 条规则：
1. 多 role / 多 matched_to 不产生行数扇出，但每个角色各算一次业务观察；
2. 同一 cohort 重复 evaluate 幂等：不新增修订、观察行载荷不变；
3. 输入变而结论不变：只更新计算指纹，computed_at / last_value_changed_at 不动；
4. 输入变且结论变：新修订 + last_value_changed_at / computed_at 前进；
5. 历史 NULL input_hash 不被回填（0069 之前是 unknown，不是"无输入"）；
6. summary 的 last_revision_at（台账修订时刻）与 last_computed_at（观察重算时刻）不混用。
"""
import sqlite3
import unittest
from datetime import date, timedelta

from fundana import db, forward


def _nav_series(conn, fcode, start: date, days: int, step: float = 0.001):
    """插入 days 天净值。growth_pct 留 NULL，让 _chain 用 unit_nav 推算 —— 这样改净值
    必然改收益，便于构造"输入变、结果也变"。"""
    for i in range(1, days + 1):
        conn.execute(
            "INSERT INTO fund_nav_daily(fcode, nav_date, unit_nav, acc_nav, nav_source)"
            " VALUES(?,?,?,?,?)",
            (fcode, (start + timedelta(days=i)).isoformat(), 1.0 + i * step,
             1.0 + i * step, "test"))


class _Base(unittest.TestCase):
    def setUp(self):
        self.conn = sqlite3.connect(":memory:")
        self.conn.row_factory = sqlite3.Row
        db.migrate(self.conn)
        self.today = date.fromisoformat(db.today_cn())
        self.biz = (self.today - timedelta(days=60)).isoformat()
        self.conn.execute(
            "INSERT INTO forward_cohort(cohort_id, run_id, publication_id, business_date,"
            " source, formula_contract, universe_count, investable_count, freeze_json, created_at)"
            " VALUES(?,?,?,?,?,?,?,?,?,?)",
            ("c1", "r1", "pub-1", self.biz, "live", "fundana-risk-2026.12.2", 10, 5,
             '{"formula_contract": "fundana-risk-2026.12.2",'
             ' "config_hash": "cfghash-abc", "code_version": "1.0.29",'
             ' "risk_free_rate": 0.0164, "frozen_at": "2026-12-13T07:30:00+08:00"}',
             db.now_iso()))
        # 生产形态：A 是 formal；B 同时是 control_style 与 control_risk，且 control_risk
        # 有两条 matched_to（两个 formal 都把它当风险近邻）。
        for fcode, role, matched in (
                ("000001", "formal", "000001"),
                ("000002", "control_style", ""),
                ("000002", "control_risk", "000001"),
                ("000002", "control_risk", "000003")):
            self.conn.execute(
                "INSERT INTO forward_member(cohort_id, fcode, role, matched_to)"
                " VALUES(?,?,?,?)", ("c1", fcode, role, matched))
        _nav_series(self.conn, "000001", date.fromisoformat(self.biz), 60, 0.001)
        _nav_series(self.conn, "000002", date.fromisoformat(self.biz), 60, 0.0005)
        self.conn.commit()

    def _evaluate(self, **kw):
        cfg = {"forward": {"horizons_days": kw.pop("horizons", [30])}}
        return forward.evaluate(self.conn, cfg, cohort_id=kw.pop("cohort_id", "c1"),
                                today=self.today.isoformat(), **kw)

    def _obs(self, fcode="000001", horizon=30):
        return self.conn.execute(
            "SELECT * FROM forward_observation WHERE cohort_id='c1' AND fcode=?"
            " AND horizon_days=?", (fcode, horizon)).fetchone()

    def _rev_count(self):
        return self.conn.execute(
            "SELECT COUNT(*) FROM forward_observation_revision").fetchone()[0]


class FanoutTest(_Base):
    def test_multi_role_members_do_not_fan_out_but_count_per_role(self):
        out = self._evaluate()
        # 4 条 member 行 → 2 个经济主体 → 2 条观察（每个 horizon 一条），不是 4 条。
        self.assertEqual(out["member_rows"], 4)
        self.assertEqual(out["distinct_members"], 2)
        self.assertEqual(out["fanout_suppressed"], 2)
        self.assertEqual(out["matured"], 2)
        n = self.conn.execute("SELECT COUNT(*) FROM forward_observation").fetchone()[0]
        self.assertEqual(n, 2, "同一 (cohort,fcode,horizon) 只能有一条经济观察")

        row = forward.summary(self.conn)["rows"][0]
        self.assertEqual(row["observation_rows"], 2)
        self.assertEqual(row["distinct_observation"], 2)
        self.assertEqual(row["member_rows"], 4)
        self.assertEqual(row["distinct_member"], 2)
        self.assertEqual(row["joined_rows_legacy"], 4, "旧 JOIN 会读到 4 行")
        self.assertEqual(row["fanout_excess_rows"], 2)
        self.assertEqual(sum(row["status_counts"].values()), 2)
        self.assertEqual(row["multi_role_observations"], 1)
        self.assertEqual(row["role_observations"],
                         {"formal": 1, "control_style": 1, "control_risk": 1})
        # 每个角色各算一次，但同一观察不会被复制成多条统计。
        self.assertEqual(row["formal"]["n"], 1)
        self.assertEqual(row["control_style"]["n"], 1)
        self.assertEqual(row["control_risk"]["n"], 1)

        rec = forward.summary(self.conn)["reconciliation"]
        self.assertEqual(rec["member_rows"], 4)
        self.assertEqual(rec["distinct_member"], 2)
        self.assertEqual(rec["observation_rows"], 2)
        self.assertEqual(rec["joined_rows_legacy"], 4)
        self.assertEqual(rec["fanout_excess_rows"], 2)
        self.assertEqual(rec["matured_observations"], 2)

    def test_matured_formal_counts_observation_once(self):
        self._evaluate()
        out = forward.summary(self.conn)
        self.assertEqual(out["matured_formal_observations"], 1,
                         "B 同时是两种对照，仍只算 formal 一次（A）")


class IdempotencyTest(_Base):
    def test_repeat_evaluate_adds_no_revision_and_keeps_payload(self):
        first = self._evaluate()
        self.assertEqual(first["revisions"], 2)          # 两条首写修订
        before = dict(self._obs())
        revs = self._rev_count()

        second = self._evaluate()
        self.assertEqual(second["revisions"], 0)
        self.assertEqual(second["idempotent"], 2, "同输入重算必须走幂等分支")
        self.assertEqual(second["fingerprint_updates"], 0)
        self.assertEqual(self._rev_count(), revs, "幂等重算不得新增修订")
        after = dict(self._obs())
        for k in ("status", "computed_at", "last_value_changed_at", "revision_no",
                  "input_hash", "total_return_pct"):
            self.assertEqual(after[k], before[k], "幂等重算改动了 %s" % k)
        self.assertGreaterEqual(after["last_attempted_at"], before["last_attempted_at"])
        self.assertEqual(after["revision_no"], 1)


class FingerprintTest(_Base):
    def test_input_change_without_value_change_only_updates_fingerprint(self):
        self._evaluate(inputs_version="pub-1")
        before = dict(self._obs())
        revs = self._rev_count()

        out = self._evaluate(inputs_version="pub-2")
        after = dict(self._obs())
        self.assertEqual(out["revisions"], 0)
        self.assertEqual(out["fingerprint_updates"], 2)
        self.assertEqual(out["idempotent"], 0)
        self.assertEqual(self._rev_count(), revs, "结论没变就不该写修订")
        self.assertNotEqual(after["input_hash"], before["input_hash"],
                            "输入版本变了，指纹必须变")
        self.assertEqual(after["computed_at"], before["computed_at"],
                         "值没变，computed_at 不能动")
        self.assertEqual(after["last_value_changed_at"], before["last_value_changed_at"],
                         "值没变，last_value_changed_at 不能动")
        self.assertEqual(after["revision_no"], before["revision_no"])
        self.assertEqual(after["total_return_pct"], before["total_return_pct"])

    def test_fingerprint_covers_events_fees_and_window_rules(self):
        self._evaluate()
        h1 = self._obs()["input_hash"]
        self.assertTrue(h1 and len(h1) == 64)
        # 公司行为变化 → 输入变化（即使净值一行没动）
        # 事件日期放在本轮观察窗口之外（target 之后），只验证指纹覆盖事件版本、
        # 不改变已算出的窗口收益；固定日期会随系统日期跨过 target 而失效。
        self.conn.execute(
            "INSERT INTO fund_corporate_action(event_id, fcode, event_type, ex_date,"
            " cash_per_unit, source, observed_at) VALUES(?,?,?,?,?,?,?)",
            ("ev1", "000001", "dividend", self.today.isoformat(), 0.05, "test", db.now_iso()))
        self.conn.commit()
        out = self._evaluate()
        h2 = self._obs()["input_hash"]
        self.assertNotEqual(h1, h2, "公司行为版本必须进指纹")
        self.assertEqual(out["revisions"], 0, "事件登记本身不改变已算出的收益")
        # 费率档位变化同样进指纹
        self.conn.execute(
            "INSERT INTO fund_fee_tier(fcode, kind, tier_no, rate_pct, observed_at)"
            " VALUES(?,?,?,?,?)", ("000001", "redemption", 1, 0.5, db.now_iso()))
        self.conn.commit()
        self._evaluate()
        h3 = self._obs()["input_hash"]
        self.assertNotEqual(h2, h3, "费率快照必须进指纹")

    def test_input_change_with_value_change_writes_revision(self):
        self._evaluate()
        before = dict(self._obs())
        # 改窗口内一天的净值 → 收益路径变 → 结论变
        self.conn.execute(
            "UPDATE fund_nav_daily SET unit_nav = unit_nav + 0.05"
            " WHERE fcode='000001' AND nav_date=?",
            ((date.fromisoformat(self.biz) + timedelta(days=30)).isoformat(),))
        self.conn.commit()
        import time
        time.sleep(1.05)                      # 让 computed_at 严格前进（秒级时间戳）
        out = self._evaluate()
        after = dict(self._obs())
        self.assertEqual(out["revisions"], 1, "只有 000001 的收益路径变了")
        self.assertEqual(self._rev_count(), 3, "2 条首写 + 1 条真变更")
        self.assertNotEqual(after["total_return_pct"], before["total_return_pct"])
        self.assertGreater(after["last_value_changed_at"], before["last_value_changed_at"])
        self.assertGreater(after["computed_at"], before["computed_at"])
        self.assertEqual(after["revision_no"], 2)

        rev = self.conn.execute(
            "SELECT * FROM forward_observation_revision WHERE observation_id=?"
            " ORDER BY revision_no DESC LIMIT 1",
            (forward.observation_id("c1", "000001", 30),)).fetchone()
        self.assertEqual(rev["revision_no"], 2)
        self.assertEqual(rev["is_initial"], 0)
        self.assertEqual(rev["formula_contract"], "fundana-risk-2026.12.2")
        self.assertEqual(rev["config_hash"], "cfghash-abc")
        self.assertEqual(rev["input_hash"], after["input_hash"])
        self.assertEqual(rev["prev_input_hash"], before["input_hash"])
        self.assertTrue(rev["trigger"])
        self.assertTrue(rev["supersedes_revision_id"])
        self.assertEqual(rev["same_day_revision_of"], rev["supersedes_revision_id"])


class TimeSemanticsTest(_Base):
    def test_last_revision_at_is_not_last_computed_at(self):
        self._evaluate()                        # 首写：2 条观察 → 2 条 initial 修订
        s1 = forward.summary(self.conn)["revisions"]
        self.assertTrue(s1["trail_available"])
        self.assertEqual(s1["revision_rows"], 2)
        rev_at = s1["last_revision_at"]
        self.assertTrue(rev_at)
        # 首写时两者同源（同一次计算），但含义不同：一个读台账，一个读观察侧
        self.assertEqual(s1["last_computed_at"], rev_at)

        # 只改输入（事件版本），结论不变 → 观察被重算，台账不新增
        self.conn.execute(
            "INSERT INTO fund_corporate_action(event_id, fcode, event_type, ex_date,"
            " cash_per_unit, source, observed_at) VALUES(?,?,?,?,?,?,?)",
            ("ev9", "000002", "dividend", "2026-11-25", 0.02, "test", db.now_iso()))
        self.conn.commit()
        import time
        time.sleep(1.05)
        out = self._evaluate()
        self.assertEqual(out["revisions"], 0, "输入变、结论不变：不得新增修订")
        s2 = forward.summary(self.conn)["revisions"]
        self.assertEqual(s2["last_revision_at"], rev_at,
                         "last_revision_at 是台账 MAX(computed_at)，重算不得推进它")
        self.assertGreater(s2["last_computed_at"], rev_at,
                           "last_computed_at 是观察侧真实重算时间，必须前进")


class HistoricalNullTest(_Base):
    def test_null_input_hash_is_never_backfilled(self):
        # 模拟 0069 之前落库的历史行：有值、无指纹、revision_no=0。
        self.conn.execute(
            "INSERT INTO forward_observation(cohort_id, fcode, horizon_days, status,"
            " start_date, end_date, n_obs, total_return_pct, computed_at, revision_no)"
            " VALUES('c1','000001',30,'matured','2026-11-02','2026-12-01',30,1.5,?,0)",
            ("2026-12-01T07:30:00+08:00",))
        self.conn.commit()
        forward.summary(self.conn)
        self.assertIsNone(self._obs()["input_hash"], "summary 不得回填历史指纹")

        # due_only 路径：已 matured 直接跳过，历史行原样保留。
        out = self._evaluate(due_only=True)
        self.assertGreaterEqual(out["skipped"]["already_matured"], 1)
        self.assertIsNone(self._obs()["input_hash"], "跳过的历史行不得被补写指纹")

        # 迁移本身也不许有批量 UPDATE（0069 的回填只补时间戳，不碰 input_hash）。
        from pathlib import Path
        sql = (Path(__file__).resolve().parents[1] / "fundana" / "migrations"
               / "0071_forward_revision_input_contract.sql").read_text(encoding="utf-8")
        body = "\n".join(line for line in sql.splitlines() if not line.strip().startswith("--"))
        self.assertNotIn("UPDATE", body.upper(), "0071 只加列与索引，不得回填历史指纹")


if __name__ == "__main__":
    unittest.main()
