"""F-129：迁移台账三态（ok / no_ledger / unreadable）与安全拒绝。

旧实现把任何 sqlite 异常吞掉后返回「全部迁移都 pending」：坏库/无权限/缺台账
会被当成"只是没迁移"，可能触发在坏库上硬迁，或让健康检查给出错误结论。
"""
import sqlite3
import tempfile
import types
import unittest
from pathlib import Path

from fundana import db, guards


def _cfg(path):
    return types.SimpleNamespace(db_path=Path(path))


class TestMigrationState(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.addCleanup(self.tmp.cleanup)

    def test_missing_db_is_explicit(self):
        st = db.migration_state(_cfg(self.dir / "nope.db"))
        self.assertEqual(st["state"], "missing_db")
        self.assertEqual(len(st["pending"]), len(list(db.MIGRATIONS.glob("*.sql"))))

    def test_empty_db_is_fresh(self):
        p = self.dir / "fresh.db"
        sqlite3.connect(p).close()
        st = db.migration_state(_cfg(p))
        self.assertEqual(st["state"], "fresh")
        self.assertIsNotNone(st["pending"])

    def test_migrated_db_is_ok(self):
        p = self.dir / "ok.db"
        conn = sqlite3.connect(p)
        conn.row_factory = sqlite3.Row
        db.migrate(conn)
        conn.close()
        st = db.migration_state(_cfg(p))
        self.assertEqual(st["state"], "ok")
        self.assertEqual(st["pending"], [])

    def test_tables_without_ledger_is_refused(self):
        p = self.dir / "no_ledger.db"
        conn = sqlite3.connect(p)
        conn.execute("CREATE TABLE foo(x INTEGER)")
        conn.commit()
        conn.close()
        st = db.migration_state(_cfg(p))
        self.assertEqual(st["state"], "no_ledger")
        self.assertIsNone(st["pending"])            # 不是"全部待迁移"
        with self.assertRaises(db.MigrationStateError) as cm:
            db.pending_migrations(_cfg(p))
        self.assertEqual(cm.exception.state, "no_ledger")

    def test_unreadable_db_is_refused(self):
        p = self.dir / "broken.db"
        p.write_bytes(b"this is not a sqlite database" * 100)
        st = db.migration_state(_cfg(p))
        self.assertEqual(st["state"], "unreadable")
        self.assertIsNone(st["pending"])
        with self.assertRaises(db.MigrationStateError):
            db.pending_migrations(_cfg(p))

    def test_guard_refuses_on_bad_ledger(self):
        p = self.dir / "no_ledger2.db"
        conn = sqlite3.connect(p)
        conn.execute("CREATE TABLE foo(x INTEGER)")
        conn.commit()
        try:
            with self.assertRaises(guards.GuardBlocked) as cm:
                guards.assert_migrations_applied(conn, _cfg(p))
            self.assertIn("迁移台账不可判定", str(cm.exception))
        finally:
            conn.close()


if __name__ == "__main__":
    unittest.main()
