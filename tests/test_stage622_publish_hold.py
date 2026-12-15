"""Stage 6.22 / OPS-01 / D-157：独立发布暂停（publish hold）的契约测试。

覆盖任务书要求的真实反例：

1. 默认不暂停；旧库（表不存在）时 status() 返回 inactive 且 basis 可区分；
2. activate 必须给 reason + actor，缺一项拒绝；
3. **hold 生效时 commit() 必须抛 PublicationHeld**，`allow_older=True` 也不能绕过；
4. release 必须给 actor + reason + evidence，缺证据拒绝；
5. 解除后状态回到 inactive，事件台账保留 activate/release/blocked_attempt；
6. blocked_attempts 能数出被拦下的发布尝试（监控与报告要用）。
"""
import sqlite3
import unittest

from fundana import db
from fundana.publish import commit as publish_commit
from fundana.publish import hold as hold_mod


class TestPublishHold(unittest.TestCase):
    def setUp(self):
        self.conn = sqlite3.connect(":memory:")
        self.conn.row_factory = sqlite3.Row
        db.migrate(self.conn)

    def test_0081_migration_applied(self):
        row = self.conn.execute(
            "SELECT COUNT(*) FROM schema_migration WHERE version LIKE '0081%'").fetchone()
        self.assertEqual(int(row[0]), 1)
        self.assertTrue(self.conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='publish_hold'").fetchone())

    def test_default_inactive(self):
        st = hold_mod.status(self.conn)
        self.assertFalse(st["active"])
        self.assertIn(st["basis"], ("no_row", "table"))

    def test_status_survives_missing_table(self):
        self.conn.execute("DROP TABLE publish_hold")
        st = hold_mod.status(self.conn)
        self.assertFalse(st["active"])
        self.assertEqual(st["basis"], "table_missing")

    def test_activate_requires_reason_and_actor(self):
        with self.assertRaises(ValueError):
            hold_mod.activate(self.conn, "", actor="tester")
        with self.assertRaises(ValueError):
            hold_mod.activate(self.conn, "risk evidence pending", actor="")

    def test_activate_then_enforce_blocks(self):
        hold_mod.activate(self.conn, "F-156 holdings evidence review", actor="tester",
                          release_conditions="per-constraint evidence + restore point")
        self.assertTrue(hold_mod.status(self.conn)["active"])
        with self.assertRaises(hold_mod.PublicationHeld):
            hold_mod.enforce(self.conn, entrypoint="test", run_id="r1")

    def test_commit_is_held_even_with_allow_older(self):
        hold_mod.activate(self.conn, "hold for test", actor="tester")
        with self.assertRaises(hold_mod.PublicationHeld):
            publish_commit(cfg=None, built={}, run_id="r1", conn=self.conn,
                           allow_older=True)
        # 必须是 PublicationError 子类：CLI 既有的 except 分支能兜住
        from fundana.publish.verify import PublicationError
        self.assertTrue(issubclass(hold_mod.PublicationHeld, PublicationError))

    def test_blocked_attempts_counted(self):
        hold_mod.activate(self.conn, "hold for test", actor="tester")
        for _ in range(2):
            with self.assertRaises(hold_mod.PublicationHeld):
                hold_mod.enforce(self.conn, entrypoint="test", run_id="r1")
        self.assertEqual(hold_mod.blocked_attempts(self.conn), 2)

    def test_release_requires_evidence(self):
        hold_mod.activate(self.conn, "hold for test", actor="tester")
        with self.assertRaises(ValueError):
            hold_mod.release(self.conn, actor="tester", reason="done")
        with self.assertRaises(ValueError):
            hold_mod.release(self.conn, actor="", reason="done", evidence={"x": 1})
        with self.assertRaises(ValueError):
            hold_mod.release(self.conn, actor="tester", reason="", evidence={"x": 1})

    def test_release_clears_state_and_logs_events(self):
        hold_mod.activate(self.conn, "hold for test", actor="tester")
        st = hold_mod.release(self.conn, actor="tester", reason="evidence complete",
                              evidence={"coverage": "98.35%", "restore_point": "abc"})
        self.assertFalse(st["active"])
        actions = [e["action"] for e in hold_mod.events(self.conn, limit=10)]
        self.assertIn("activate", actions)
        self.assertIn("release", actions)
        hold_mod.enforce(self.conn, entrypoint="test", run_id="r1")

    def test_release_when_inactive_is_noop(self):
        st = hold_mod.release(self.conn, actor="tester", reason="noop",
                              evidence={"note": "nothing to release"})
        self.assertFalse(st["active"])
        self.assertEqual(hold_mod.events(self.conn, limit=5), [])


if __name__ == "__main__":
    unittest.main()
