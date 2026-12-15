"""HOLD-02：早退分支（覆盖/日期门禁跳过、等待披露、无新有效日）仍要跑独立任务。

Stage 6.22 只把发布后任务抽成 `_post_publish_independent`，但 daily 在 run_context
门禁、deferred_pending_disclosure、skip_decision 处提前 return，走不到 hold 分支，
维护采集/raw 证据/生命周期/成熟前瞻全部停摆。这里验证早退路径确实调用同一函数。
"""
import sqlite3
import unittest
from unittest import mock

from fundana import daily, db


class _Cfg:
    def get(self, *args, **kwargs):
        return kwargs.get("default")


class TestEarlyExitTasks(unittest.TestCase):
    def test_helper_calls_independent_tasks_without_screen_run(self):
        stages = []
        calls = {}

        def fake(cfg, conn, run_id, as_of, screen_run, stages_, say, *,
                 publication_id=None, verbose=False, fetcher=None):
            calls.update({"run_id": run_id, "as_of": as_of, "screen_run": screen_run,
                          "publication_id": publication_id})
            stages_.append({"stage": "maintenance", "ok": True, "status": "not_due"})
            return {"ok": True}

        with mock.patch.object(daily, "_post_publish_independent", side_effect=fake):
            daily._early_exit_tasks(_Cfg(), None, "run-1", "2026-12-14", stages,
                                    lambda m: None)
        self.assertEqual(calls["screen_run"], None)
        self.assertEqual(calls["publication_id"], None)
        self.assertEqual(calls["as_of"], "2026-12-14")
        self.assertTrue(any(s.get("stage") == "independent_tasks_on_early_exit"
                            and s.get("ok") for s in stages))

    def test_helper_never_raises_on_failure(self):
        stages = []

        def boom(*a, **k):
            raise RuntimeError("maintenance exploded")

        with mock.patch.object(daily, "_post_publish_independent", side_effect=boom):
            daily._early_exit_tasks(_Cfg(), None, "run-1", "2026-12-14", stages,
                                    lambda m: None)
        stage = [s for s in stages if s.get("stage") == "independent_tasks_on_early_exit"][0]
        self.assertFalse(stage["ok"])
        self.assertIn("maintenance exploded", stage["error"])

    def test_independent_tasks_skip_shadow_rank_without_screen_run(self):
        conn = sqlite3.connect(":memory:")
        conn.row_factory = sqlite3.Row
        db.migrate(conn)
        stages = []
        daily._post_publish_independent(_Cfg(), conn, "run-1", "2026-12-14", None,
                                        stages, lambda m: None, publication_id=None)
        sr = [s for s in stages if s.get("stage") == "shadow_rank"][0]
        self.assertTrue(sr["ok"])
        self.assertEqual(sr["skipped"], "no_screen_run")
        sf = [s for s in stages if s.get("stage") == "shadow_forward"][0]
        self.assertEqual(sf.get("skipped"), "publication_hold")


if __name__ == "__main__":
    unittest.main()
