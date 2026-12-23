"""Stage 6.40：单一历史表现名单规则测试。"""
from __future__ import annotations

import io
import sqlite3
import tarfile
import tempfile
import unittest
from pathlib import Path

from fundana import backup, db, forward, holdings_repair
from fundana.fuse import style as style_mod
from fundana.screen import performance as P


def _cand(code, annual, mdd, *, style="bond_pure", family=None, fee=0.4,
          end="2026-12-21", lock="none", purchase="开放申购", year_quality="primary",
          identity="ok", flags=None, years=2.9979):
    return {
        "fcode": code, "name": code, "identity_status": identity,
        "family_id": family or ("fam-" + code), "company_name": "测试基金",
        "estab_date": "2020-01-01", "style_code": style, "style_confidence": "structured_confirmed",
        "recurring_fee_pct": fee, "max_sub_fee_pct": 0.8, "has_discount": True,
        "purchase_status": purchase, "buyable_state": "confirmed_yes",
        "lockup_type": lock, "effective_days": 0, "metric_flags": list(flags or []),
        "metrics": {
            365: {"annual_dec": annual, "mdd_dec": mdd / 2, "total_return_pct": annual * 100,
                  "end_date": end, "years": 1.0, "basis_quality": "primary"},
            1095: {"annual_dec": annual, "mdd_dec": mdd, "total_return_pct": annual * 300,
                   "end_date": end, "start_date": "2023-12-25", "years": years,
                   "n_obs": 726, "basis_quality": year_quality, "unconfirmed_steps": 0,
                   "computed_at": "2026-12-22T07:35:00+08:00"},
        },
    }


class PerformanceRuleTest(unittest.TestCase):
    def setUp(self):
        self.conn = sqlite3.connect(":memory:")
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("CREATE TABLE fund_style_history(fcode TEXT, as_of_date TEXT, style_code TEXT)")
        self.conn.execute("CREATE TABLE fund_share_class(fcode TEXT, family_id TEXT, class_letter TEXT, is_primary INTEGER)")
        self.conn.executemany(
            "INSERT INTO fund_share_class VALUES(?,?,?,?)",
            [("A", "fam-A", "A", 1)])
        self.conn.execute("INSERT INTO fund_style_history VALUES('A','2026-12-21','bond_pure')")

    def tearDown(self):
        self.conn.close()

    def _base(self):
        out = []
        # 24 只同类；中位年化 2.35%，mdd 均低于上限
        for i in range(24):
            code = "F%03d" % i
            annual = 0.01 + i * 0.001
            out.append(_cand(code, annual, 0.005, family="fam-" + code))
        self.conn.execute("INSERT INTO fund_share_class VALUES('F023','fam-F023','A',1)")
        return out

    def test_selects_positive_above_median_and_below_cap(self):
        cands = self._base()
        r = P.evaluate_candidates(self.conn, cands, "2026-12-21")
        # 中位 2.35%；年化 >2.35% 且回撤 <=1.382% 者入选
        self.assertTrue(r["decisions"]["F023"]["passed"])
        self.assertFalse(r["decisions"]["F011"]["passed"])
        self.assertIn("performance_annual_below_median", r["decisions"]["F011"]["reasons"])
        self.assertEqual(r["decisions"]["F023"]["scores"]["category_rank"], 1)
        self.assertEqual(r["decisions"]["F023"]["scores"]["total_return_3y_pct"], 9.9)
        self.assertTrue(all(d["scores"]["strategy"] == "performance_v1"
                            for d in r["decisions"].values()))

    def test_drawdown_cap_and_negative(self):
        cands = self._base()
        cands[-1] = _cand("F023", 0.12, 0.02)  # 收益最高但超回撤上限
        cands[22] = _cand("F022", -0.01, 0.001)
        r = P.evaluate_candidates(self.conn, cands, "2026-12-21")
        self.assertFalse(r["decisions"]["F023"]["passed"])
        self.assertIn("performance_mdd_above_cap", r["decisions"]["F023"]["reasons"])
        self.assertFalse(r["decisions"]["F022"]["passed"])
        self.assertIn("performance_annual_non_positive", r["decisions"]["F022"]["reasons"])

    def test_family_one_fixed_representative_not_best_return(self):
        cands = self._base()
        # 同族 C 费率更低；即使 A 收益更高也选 C 作代表
        cands[-1] = _cand("F023", 0.08, 0.005, family="fam-F023", fee=0.6)
        cands.append(_cand("F023C", 0.03, 0.005, family="fam-F023", fee=0.2))
        r = P.evaluate_candidates(self.conn, cands, "2026-12-21")
        self.assertTrue(r["decisions"]["F023C"]["passed"])
        self.assertFalse(r["decisions"]["F023"]["passed"])
        self.assertIn("performance_family_representative_only",
                      r["decisions"]["F023"]["reasons"])

    def test_missing_institution_exchange_and_noncomparable_are_excluded(self):
        cands = self._base()
        cands[23] = _cand("F023", 0.08, 0.005, identity="quarantined")
        cands.append(_cand("X1", 0.2, 0.001, style="bond_rate", purchase="场内交易"))
        cands.append(_cand("X2", 0.2, 0.001, style="bond_rate", lock="periodic_open"))
        cands.append(_cand("X3", 0.2, 0.001, style="bond_rate", end="2026-12-18"))
        cands.append(_cand("X4", 0.2, 0.001, style="bond_rate", flags=["return_proxy"]))
        r = P.evaluate_candidates(self.conn, cands, "2026-12-21")
        self.assertIn("performance_identity_quarantined", r["decisions"]["F023"]["reasons"])
        self.assertIn("performance_exchange_traded", r["decisions"]["X1"]["reasons"])
        self.assertIn("performance_not_open_end", r["decisions"]["X2"]["reasons"])
        self.assertIn("performance_metric_end_mismatch", r["decisions"]["X3"]["reasons"])
        self.assertIn("performance_metric_flags", r["decisions"]["X4"]["reasons"])
        self.assertNotIn("bond_rate", r["category_stats"])

    def test_institution_share_is_excluded(self):
        cands = self._base()
        self.conn.execute("INSERT INTO fund_share_class VALUES('F023','fam-F023','T',0)")
        r = P.evaluate_candidates(self.conn, cands, "2026-12-21")
        self.assertIn("performance_institution_share", r["decisions"]["F023"]["reasons"])

    def test_small_category_is_not_ranked(self):
        cands = [_cand("S1", 0.05, 0.001, style="bond_credit"),
                 _cand("S2", 0.06, 0.001, style="bond_credit")]
        r = P.evaluate_candidates(self.conn, cands, "2026-12-21")
        self.assertIn("performance_category_too_small", r["decisions"]["S1"]["reasons"])
        self.assertEqual(r["selected_codes"], set())


class DailyReportPerformanceTransitionTest(unittest.TestCase):
    """Gen118→Gen120 日报不得再把旧观察/受限/新锐榜当作正式榜进出。"""

    def setUp(self):
        self.conn = sqlite3.connect(":memory:")
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("CREATE TABLE screen_run(run_id TEXT, screen_contract TEXT)")
        self.conn.execute("CREATE TABLE screen_pick(run_id TEXT, board TEXT, fcode TEXT, rank INTEGER)")
        self.conn.executemany("INSERT INTO screen_run VALUES(?,?)", [
            ("legacy", "screen-bond-v12.1-2026.12.15"),
            ("perf", "screen-bond-v13-performance-2026.12.22"),
        ])
        self.conn.executemany("INSERT INTO screen_pick VALUES(?,?,?,?)", [
            ("legacy", "bond_stable", "A", 1),
            ("legacy", "bond_stable", "B", 2),
            ("legacy", "bond_enhanced", "C", 1),
            ("legacy", "bond_watch", "D", 1),
            ("legacy", "bond_rookie", "E", 1),
            ("perf", "bond_stable", "A", 1),
            ("perf", "bond_stable", "B", 2),
            ("perf", "bond_stable", "F", 3),
        ])

    def tearDown(self):
        self.conn.close()

    def _changes(self):
        from fundana import daily_report
        prev = {"facts": {"formal_publication": {"generation": 118, "run_id": "legacy"}}}
        facts = {"formal_publication": {"generation": 120, "run_id": "perf"}}
        return daily_report._board_changes(self.conn, prev, facts)

    def test_legacy_to_performance_compares_formal_only(self):
        lines = self._changes()
        self.assertEqual(len(lines), 1)
        self.assertIn("进入 1 条、退出 1 条", lines[0])
        self.assertIn("债券基金表现榜 +1/-1", lines[0])
        for old in ("观察", "新锐", "增强"):
            self.assertNotIn(old, lines[0])

    def test_performance_to_performance_uses_single_board(self):
        from fundana import daily_report
        self.conn.execute("INSERT INTO screen_run VALUES('perf2','screen-bond-v13-performance-2026.12.23')")
        self.conn.executemany("INSERT INTO screen_pick VALUES(?,?,?,?)", [
            ("perf2", "bond_stable", "B", 1),
            ("perf2", "bond_stable", "G", 2),
        ])
        prev = {"facts": {"formal_publication": {"generation": 120, "run_id": "perf"}}}
        facts = {"formal_publication": {"generation": 121, "run_id": "perf2"}}
        lines = daily_report._board_changes(self.conn, prev, facts)
        self.assertIn("进入 1 条、退出 2 条", lines[0])
        self.assertIn("债券基金表现榜 +1/-2", lines[0])


class PerformanceForwardCohortTest(unittest.TestCase):
    """表现规则 cohort：正式=债券基金表现榜，控制组=仅规则失败的可比较代表。"""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)

        class Cfg:
            def __init__(self, r):
                self.root = str(r)
                self.app = {"db": {"busy_timeout_ms": 15000, "wal": False}}
                self.db_path = r / "t.db"
                self.raw_dir = r / "raw"
                self.report_root = r / "reports"
                self.freeze_dir = r / "freeze"
                self.code_version = "1.8.10"
                self.sources = []
                self.config_hash = "hash-p"

            def get(self, *keys, default=None):
                return default

        self.cfg = Cfg(root)
        self.conn = db.connect(self.cfg)
        db.migrate(self.conn)
        run = "perf-run"
        self.conn.execute(
            "INSERT INTO screen_run(run_id, business_date, nav_as_of, metric_as_of, profile,"
            " formula_contract, screen_contract, config_hash, code_version, universe_count,"
            " base_pass_count, context_id, batch_id) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (run, "2026-12-21", "2026-12-21", "2026-12-21", "bond_performance_v1",
             "fundana-risk-2026.12.6", "screen-bond-v13-performance-2026.12.22",
             "hash-p", "1.8.10", 6, 4, "ctx-perf", "batch-perf"))
        self.conn.executemany(
            "INSERT INTO screen_pick(run_id, board, rank, fcode, formal_score)"
            " VALUES(?,?,?,?,?)",
            [(run, "bond_stable", 1, "F1", 80.0), (run, "bond_stable", 2, "F2", 70.0)])
        self.conn.executemany(
            "INSERT INTO screen_decision(run_id, fcode, layer_reached, passed,"
            " reason_codes_json, style_code) VALUES(?,?,?,?,?,?)", [
                (run, "F1", "selected", 1, "[]", "bond_pure"),
                (run, "F2", "selected", 1, "[]", "bond_pure"),
                (run, "C1", "excluded", 0, '["performance_annual_below_median"]', "bond_pure"),
                (run, "C2", "excluded", 0, '["performance_mdd_above_cap"]', "bond_credit"),
                (run, "X1", "excluded", 0, '["performance_no_3y_metric"]', "bond_pure"),
                (run, "X2", "excluded", 0,
                 '["performance_annual_below_median","performance_not_open_end"]', "bond_pure"),
            ])
        self.conn.executemany(
            "INSERT INTO fund_metric(fcode, period_days, formula_contract, vol_dec, mdd_dec,"
            " end_date) VALUES(?,365,?,?,?,?)",
            [(c, "fundana-risk-2026.12.6", 0.8, 1.0, "2026-12-21")
             for c in ("F1", "F2", "C1", "C2", "X1", "X2")])
        self.conn.commit()

    def tearDown(self):
        self.conn.close()
        self.tmp.cleanup()

    def test_performance_cohort_uses_rule_failed_reps_as_controls(self):
        out = forward.create_cohort(self.conn, self.cfg, "perf-run",
                                    business_date="2026-12-21",
                                    publication_id="pub-perf")
        self.assertEqual(out["formal"], 2)
        self.assertEqual(out["control_style"], 2)
        self.assertEqual(out["control_risk"], 2)
        rows = self.conn.execute(
            "SELECT fcode, role, matched_to FROM forward_member"
            " WHERE cohort_id='perf-run' ORDER BY role, fcode, matched_to").fetchall()
        roles = [(r[0], r[1]) for r in rows]
        self.assertIn(("F1", "formal"), roles)
        self.assertIn(("F2", "formal"), roles)
        self.assertIn(("C1", "control_style"), roles)
        self.assertIn(("C2", "control_style"), roles)
        self.assertNotIn(("X1", "control_style"), roles)
        self.assertNotIn(("X2", "control_style"), roles)
        self.assertNotIn(("X1", "control_risk"), roles)
        self.assertNotIn(("X2", "control_risk"), roles)


class BackupWindowsRestoreTest(unittest.TestCase):
    """Windows 恢复 reports 时，带冒号的 manual 日报文件名必须被安全改名。"""

    def test_colon_names_are_sanitized_only_when_requested(self):
        buf = io.BytesIO()
        name = "reports/daily/runs/manual-2026-12-20T18:06:46+08:00.json"
        with tarfile.open(fileobj=buf, mode="w:gz") as tf:
            data = b'{"ok": true}'
            info = tarfile.TarInfo(name)
            info.size = len(data)
            tf.addfile(info, io.BytesIO(data))
        buf.seek(0)
        with tarfile.open(fileobj=buf, mode="r:gz") as tf:
            same, renamed = backup._safe_tar_members(tf, sanitize_windows=False)
            self.assertEqual(renamed, [])
            self.assertEqual(same[0].name, name)
        buf.seek(0)
        with tarfile.open(fileobj=buf, mode="r:gz") as tf:
            members, renamed = backup._safe_tar_members(tf, sanitize_windows=True)
            self.assertEqual(len(renamed), 1)
            self.assertNotIn(":", members[0].name)
            self.assertIn("manual-2026-12-20T18_06_46+08_00.json", members[0].name)
            with tempfile.TemporaryDirectory() as d:
                tf.extractall(d, members=members)
                self.assertTrue((Path(d) / members[0].name).is_file())


class HoldingsRepairDuplicateTest(unittest.TestCase):
    """同报告期同一 bond_code 多行：聚合敞口后写入唯一键。"""

    def test_duplicate_bond_codes_merge_weights_and_values(self):
        rows = [
            ("120002", "18中原EB", 7.32, 653.54),
            ("120002", "18中原EB", 6.84, 739.33),
            ("155036", "18电投12", 4.52, 403.72),
        ]
        merged, dup = holdings_repair._merge_duplicate_bonds(rows)
        self.assertEqual(dup, 1)
        self.assertEqual(len(merged), 2)
        by = {r[0]: r for r in merged}
        self.assertEqual(by["120002"][2], 14.16)
        self.assertEqual(by["120002"][3], 1392.87)
        self.assertEqual(by["155036"][2], 4.52)

    def test_missing_side_is_not_filled_with_zero(self):
        rows = [("X1", "测试债", 1.0, None), ("X1", "测试债", 2.0, 100.0)]
        merged, dup = holdings_repair._merge_duplicate_bonds(rows)
        self.assertEqual(dup, 1)
        self.assertEqual(merged[0][2], 3.0)
        self.assertIsNone(merged[0][3])


class ClassificationBenchmarkFallbackTest(unittest.TestCase):
    """style-2026.12.4：显式权重无 >=50% 主导类时不关键词兜底；混合二级不被信用/利率基准覆盖。"""

    def test_mixed_weights_below_50_return_none(self):
        text = ("中债企业债总全价指数收益率×45%+中信标普可转债指数收益率×45%"
                "+中债国债总指数收益率×10%")
        self.assertIsNone(style_mod.classify_benchmark(text))
        # >=50% 主导类仍照常返回
        self.assertEqual(style_mod.classify_benchmark(
            "中债-高等级信用债财富(1-3年)指数收益率*80%+一年期定期存款基准利率*15%"
            "+中证高等级可转债及可交换债券指数收益率*5%"), "credit")

    def test_270044_falls_back_to_legal_type_primary(self):
        out = style_mod.classify(
            "广发双债添利债券A", "债券型-混合一级", [],
            "中债企业债总全价指数收益率×45%+中信标普可转债指数收益率×45%"
            "+中债国债总指数收益率×10%")
        self.assertEqual(out["style_code"], "bond_primary_enhanced")
        self.assertEqual(out["evidence"]["rule"], "type_primary")

    def test_mixed_secondary_with_credit_or_rate_benchmark_stays_secondary(self):
        out = style_mod.classify(
            "汇添富稳健回报债券A", "债券型-混合二级", [],
            "中债-1-3年政策性金融债财富(总值)指数*80%+中证800指数收益率*15%"
            "+金融机构人民币活期存款利率(税后)*5%")
        self.assertEqual(out["style_code"], "bond_secondary_enhanced")
        self.assertEqual(out["evidence"]["rule"], "type_secondary")
        out2 = style_mod.classify(
            "招商安和债券A", "债券型-混合二级", [],
            "中债-优选投资级信用债全价(1-3年)指数收益率*85%+中证红利低波动指数收益率*7%"
            "+恒生综合指数收益率*3%+活期存款基准利率*5%")
        self.assertEqual(out2["style_code"], "bond_secondary_enhanced")
        self.assertEqual(out2["evidence"]["rule"], "type_secondary")


if __name__ == "__main__":
    unittest.main()
