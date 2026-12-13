"""Stage 6.18 §5.3：发布指标快照（已发布快照 vs 最新修订）回归。

背景（生产事实）：fund_metric 主键是 (fcode, period_days, formula_contract)，没有
as_of。2026-12-13 17:41 的 F-94 重建把同一 end_date 的数值原地改写，而 Gen102 的
formal_score/rank_score 仍是 2026-12-12 22:57 算出来的 —— 榜单立刻变成"新数配旧分"。

本测试守三件事：
1. commit 时冻结的值读端必须原样返回（发布后重算不得改展示值）；
2. 发布后值变了要能在行上标出来（metric_state），不是静默换数；
3. 历史发布只允许用 fund_metric_invalid 的真实归档还原（computed_at<=发布时刻<invalid_at），
   发布后才算出来的值一律不取。
"""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from fundana import db
from fundana.publish import metric_snapshot as ms

CONTRACT = "fundana-risk-2026.12.1"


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


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.cfg = StubCfg(self.root)
        self.conn = db.connect(self.cfg)
        db.migrate(self.conn)

    def tearDown(self):
        self.conn.close()
        self.tmp.cleanup()

    def metric(self, code, period, end_date, *, annual, ret, computed_at,
               mdd=None, sharpe=None, contract=CONTRACT):
        self.conn.execute(
            "INSERT OR REPLACE INTO fund_metric(fcode, period_days, formula_contract,"
            " nav_sig, end_date, n_obs, years, total_return_pct, annual_dec, mdd_dec,"
            " sharpe, computed_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
            (code, period, contract, "sig-%s-%s" % (code, period), end_date, 250, 1.0,
             ret, annual, mdd, sharpe, computed_at))
        self.conn.commit()

    def archived(self, code, period, end_date, *, annual, ret, computed_at, invalid_at,
                 contract=CONTRACT, mdd=None, sharpe=None):
        cols = [r[1] for r in self.conn.execute("PRAGMA table_info(fund_metric_invalid)")]
        vals = {"fcode": code, "period_days": period, "formula_contract": contract,
                "nav_sig": "sig-old-%s-%s" % (code, period), "end_date": end_date,
                "n_obs": 250, "years": 1.0, "total_return_pct": ret,
                "annual_dec": annual, "mdd_dec": mdd, "sharpe": sharpe,
                "computed_at": computed_at, "invalid_at": invalid_at,
                "invalid_reason": "basis_reset"}
        names = [c for c in cols if c in vals]
        self.conn.execute(
            "INSERT INTO fund_metric_invalid(%s) VALUES(%s)"
            % (",".join(names), ",".join("?" for _ in names)),
            [vals[n] for n in names])
        self.conn.commit()

    def publication(self, run_id="r1", *, generation=102, created_at="2026-12-12T22:58:33+08:00",
                    metric_as_of="2026-12-11"):
        self.conn.execute(
            "INSERT OR REPLACE INTO publication(publication_id, run_id, generation, created_at,"
            " revision_path, manifest_sha256, status, screen_contract, formula_contract,"
            " nav_as_of, metric_as_of) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
            ("pub-%s" % run_id, run_id, generation, created_at, "runs/x", "sha", "committed",
             "screen-bond-v11-2026.12.7", CONTRACT, "2026-12-11", metric_as_of))
        self.conn.commit()


class WriteSnapshotTest(Base):
    def test_snapshot_freezes_seven_periods(self):
        for period in ms.PERIODS:
            self.metric("000001", period, "2026-12-11", annual=0.05, ret=0.05,
                        computed_at="2026-12-12T22:00:00+08:00")
        out = ms.write_snapshot(self.conn, "r1", formula_contract=CONTRACT,
                                metric_as_of="2026-12-11", codes=["000001"])
        self.assertEqual(out["status"], "ok")
        self.assertEqual(out["rows"], 7)
        snap = ms.read_snapshot(self.conn, "r1")
        self.assertEqual(len(snap), 7)
        self.assertEqual(snap[("000001", 365)]["annual_dec"], 0.05)

    def test_snapshot_excludes_lookahead_rows(self):
        self.metric("000002", 365, "2026-12-12", annual=0.09, ret=0.09,
                    computed_at="2026-12-12T22:00:00+08:00")
        out = ms.write_snapshot(self.conn, "r1", formula_contract=CONTRACT,
                                metric_as_of="2026-12-11", codes=["000002"])
        self.assertEqual(out["rows"], 0)
        self.assertEqual(ms.read_snapshot(self.conn, "r1"), {})

    def test_missing_table_degrades(self):
        self.conn.execute("DROP TABLE publication_metric_snapshot")
        self.conn.commit()
        out = ms.write_snapshot(self.conn, "r1", formula_contract=CONTRACT, codes=["000001"])
        self.assertEqual(out["status"], "no_table")
        self.assertFalse(ms.available(self.conn))


class ApplyRankingRowsTest(Base):
    def _row(self, code):
        return {"fcode": code, "annual_1y": 0.99, "ret_1y_pct": 0.99,
                "sharpe_1y": 9.9, "mdd_1y": 0.99, "metric_end_date": "2026-12-11"}

    def test_displayed_values_come_from_snapshot(self):
        self.metric("000003", 365, "2026-12-11", annual=0.041, ret=0.041,
                    computed_at="2026-12-12T22:00:00+08:00", mdd=0.012, sharpe=1.5)
        ms.write_snapshot(self.conn, "r1", formula_contract=CONTRACT,
                          metric_as_of="2026-12-11", codes=["000003"])
        # 发布后重算：数值被原地改写
        self.metric("000003", 365, "2026-12-11", annual=0.005, ret=0.005,
                    computed_at="2026-12-13T17:41:00+08:00", mdd=0.012, sharpe=0.3)
        rows = [self._row("000003")]
        meta = ms.apply_ranking_rows(self.conn, "r1", rows, formula_contract=CONTRACT,
                                     metric_as_of="2026-12-11")
        self.assertEqual(meta["source"], "publication_snapshot")
        self.assertEqual(rows[0]["annual_1y"], 0.041)   # 不是 0.005
        self.assertEqual(rows[0]["sharpe_1y"], 1.5)
        # 只有 365 期有快照，7/30/90/180/1095/1825 缺失 → 只能算 partial；
        # 关键是展示值必须是发布快照值，且修订被识别出来。
        self.assertEqual(rows[0]["metric_state"], ms.STATE_PARTIAL)
        self.assertEqual(meta["revised_codes"], 1)

    def test_no_snapshot_falls_back_and_says_so(self):
        self.metric("000004", 365, "2026-12-11", annual=0.03, ret=0.03,
                    computed_at="2026-12-13T17:41:00+08:00")
        rows = [self._row("000004")]
        meta = ms.apply_ranking_rows(self.conn, "r1", rows, formula_contract=CONTRACT,
                                     metric_as_of="2026-12-11")
        self.assertEqual(meta["status"], "no_snapshot")
        self.assertEqual(rows[0]["metric_state"], ms.STATE_LIVE)
        self.assertEqual(rows[0]["annual_1y"], 0.99)    # 实时值保持原样

    def test_partial_periods_marked(self):
        self.metric("000005", 365, "2026-12-11", annual=0.03, ret=0.03,
                    computed_at="2026-12-12T22:00:00+08:00")
        ms.write_snapshot(self.conn, "r1", formula_contract=CONTRACT,
                          metric_as_of="2026-12-11", codes=["000005"])
        rows = [{"fcode": "000005", "annual_1y": 0.5, "annual_3y": 0.7}]
        meta = ms.apply_ranking_rows(self.conn, "r1", rows, formula_contract=CONTRACT,
                                     metric_as_of="2026-12-11")
        self.assertEqual(rows[0]["annual_1y"], 0.03)
        self.assertEqual(rows[0]["annual_3y"], 0.7)
        self.assertEqual(rows[0]["metric_state"], ms.STATE_PARTIAL)
        self.assertEqual(meta["partial_rows"], 1)


class ReconstructTest(Base):
    def test_uses_archive_visible_at_publication(self):
        # 发布时可见：computed_at 早于发布、invalid_at 晚于发布
        self.archived("000006", 365, "2026-12-11", annual=0.0287, ret=0.0287,
                      computed_at="2026-12-11T22:50:00+08:00",
                      invalid_at="2026-12-13T17:11:24+08:00", mdd=0.01, sharpe=1.2)
        # 发布后才算出来的值：computed_at 晚于发布 → 必须被拒
        self.metric("000006", 365, "2026-12-11", annual=0.00045, ret=0.00045,
                    computed_at="2026-12-13T17:41:00+08:00", mdd=0.01, sharpe=0.1)
        out = ms.reconstruct(self.conn, "r1", published_at="2026-12-12T22:58:33+08:00",
                             formula_contract=CONTRACT, metric_as_of="2026-12-11",
                             codes=["000006"])
        self.assertEqual(out["rows"], 1)
        self.assertEqual(out["reconstructed"], 1)
        snap = ms.read_snapshot(self.conn, "r1")
        self.assertEqual(snap[("000006", 365)]["annual_dec"], 0.0287)

    def test_live_row_still_visible_is_used(self):
        self.metric("000007", 365, "2026-12-11", annual=0.04, ret=0.04,
                    computed_at="2026-12-11T22:50:00+08:00")
        out = ms.reconstruct(self.conn, "r1", published_at="2026-12-12T22:58:33+08:00",
                             formula_contract=CONTRACT, metric_as_of="2026-12-11",
                             codes=["000007"])
        self.assertEqual(out["live_used"], 1)
        self.assertEqual(ms.read_snapshot(self.conn, "r1")[("000007", 365)]["annual_dec"], 0.04)

    def test_post_publication_only_leaves_gap(self):
        self.metric("000008", 365, "2026-12-11", annual=0.01, ret=0.01,
                    computed_at="2026-12-13T17:41:00+08:00")
        out = ms.reconstruct(self.conn, "r1", published_at="2026-12-12T22:58:33+08:00",
                             formula_contract=CONTRACT, metric_as_of="2026-12-11",
                             codes=["000008"])
        self.assertEqual(out["rows"], 0)
        # 每只基金扫 7 个周期，全部只存在"发布后才算出"的行 → 7 次全部拒绝
        self.assertEqual(out["skipped_lookahead"], 7)


class CompareFundTest(Base):
    def test_reports_revision_after_publication(self):
        self.publication()
        self.metric("000009", 365, "2026-12-11", annual=0.0432, ret=0.0432,
                    computed_at="2026-12-12T22:00:00+08:00", mdd=0.02, sharpe=1.1)
        ms.write_snapshot(self.conn, "r1", formula_contract=CONTRACT,
                          metric_as_of="2026-12-11", codes=["000009"])
        self.metric("000009", 365, "2026-12-11", annual=0.0045, ret=0.0045,
                    computed_at="2026-12-13T17:41:00+08:00", mdd=0.02, sharpe=0.2)
        out = ms.compare_fund(self.conn, "000009", formula_contract=CONTRACT)
        self.assertIsNotNone(out)
        self.assertEqual(out["generation"], 102)
        self.assertEqual(out["state"], "revised_after_publication")
        p365 = [p for p in out["periods"] if p["period_days"] == 365][0]
        self.assertEqual(p365["published"]["annual_dec"], 0.0432)
        self.assertEqual(p365["current"]["annual_dec"], 0.0045)
        fields = {d["field"] for d in p365["diffs"]}
        self.assertIn("annual_dec", fields)
        self.assertIn("sharpe", fields)

    def test_same_metric_is_not_flagged(self):
        self.publication()
        self.metric("000010", 365, "2026-12-11", annual=0.05, ret=0.05,
                    computed_at="2026-12-12T22:00:00+08:00", mdd=0.02, sharpe=1.1)
        ms.write_snapshot(self.conn, "r1", formula_contract=CONTRACT,
                          metric_as_of="2026-12-11", codes=["000010"])
        out = ms.compare_fund(self.conn, "000010", formula_contract=CONTRACT)
        self.assertEqual(out["state"], "same")


class CodesStateTest(Base):
    """对比页/决策页只标口径、不回放值（§5.3）。"""

    def test_same_marks_publication_snapshot(self):
        self.publication()
        self.metric("000011", 365, "2026-12-11", annual=0.05, ret=0.05,
                    computed_at="2026-12-12T22:00:00+08:00", mdd=0.02, sharpe=1.1)
        ms.write_snapshot(self.conn, "r1", formula_contract=CONTRACT,
                          metric_as_of="2026-12-11", codes=["000011"])
        out = ms.codes_state(self.conn, ["000011"], formula_contract=CONTRACT)
        self.assertEqual(out["status"], "snapshot")
        self.assertEqual(out["states"]["000011"], ms.STATE_SNAPSHOT)
        self.assertEqual(out["generation"], 102)
        self.assertEqual(out["publication_id"], "pub-r1")

    def test_revision_marks_live_revised(self):
        self.publication()
        self.metric("000012", 365, "2026-12-11", annual=0.0432, ret=0.0432,
                    computed_at="2026-12-12T22:00:00+08:00", mdd=0.02, sharpe=1.1)
        ms.write_snapshot(self.conn, "r1", formula_contract=CONTRACT,
                          metric_as_of="2026-12-11", codes=["000012"])
        self.metric("000012", 365, "2026-12-11", annual=0.0045, ret=0.0045,
                    computed_at="2026-12-13T17:41:00+08:00", mdd=0.02, sharpe=0.2)
        out = ms.codes_state(self.conn, ["000012"], formula_contract=CONTRACT)
        self.assertEqual(out["states"]["000012"], ms.STATE_REVISED)
        self.assertIn("当前研究口径", out["note"])

    def test_no_publication_is_live(self):
        self.metric("000013", 365, "2026-12-11", annual=0.05, ret=0.05,
                    computed_at="2026-12-12T22:00:00+08:00", mdd=0.02, sharpe=1.1)
        out = ms.codes_state(self.conn, ["000013"], formula_contract=CONTRACT)
        self.assertEqual(out["states"]["000013"], ms.STATE_LIVE)
        self.assertEqual(out["source"], "none")

    def test_publication_without_snapshot_is_live(self):
        self.publication()
        self.metric("000014", 365, "2026-12-11", annual=0.05, ret=0.05,
                    computed_at="2026-12-12T22:00:00+08:00", mdd=0.02, sharpe=1.1)
        out = ms.codes_state(self.conn, ["000014"], formula_contract=CONTRACT)
        self.assertEqual(out["status"], "no_snapshot")
        self.assertEqual(out["states"]["000014"], ms.STATE_LIVE)


if __name__ == "__main__":
    unittest.main()
