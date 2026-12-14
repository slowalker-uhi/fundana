"""Stage 6.20 §7 / D-122 + D-123：health 文本必须与已生效口径一致。

三条底线：
1) 无官方年表的年份不是"按工作日推断出的交易日"——返回 calendar_unknown_year 并阻断；
2) health 任何文本/reasons 都不得再把"工作日即交易日"当事实；
3) 覆盖率文本一律 strict（真实到期义务 + 未知生命周期，不含 grace_new_fund，97%），
   due/full/旧 90% 只作诊断。
"""
import json
import pathlib
import unittest
from datetime import date, datetime

from fundana import cn_calendar, coverage_policy, ops_health

FORBIDDEN = "工作日即交易日"
ROOT = pathlib.Path(__file__).resolve().parents[1]
PKG = ROOT / "fundana"


def _rows(n=100, covered=100, **kw):
    base = {"in_pool": 1, "due": 1, "nav_on_date": 1, "evidence_kind": "proven",
            "schedule_class": coverage_policy.DAILY, "expected_on_date": 1,
            "usable": 1, "overdue_candidate": 0, "overdue": 0, "verified": 1,
            "pool": "should_disclose", "pool_reason": "included",
            "excluded_reason": None, "obs": 30, "last_nav_date": "2026-12-10",
            "due_basis": "calendar", "weekly_stale": 0,
            "evidence_level": "verified_disclosed", "median_gap_td": 1,
            "median_gap_natural": 1, "share_le3_td": 1.0, "share_4_7_td": 0.0,
            "first_nav_date": "2024-01-01"}
    rows = []
    for i in range(n):
        row = dict(base)
        row["nav_on_date"] = 1 if i < covered else 0
        row.update(kw)
        rows.append(row)
    return rows


class CalendarUnknownIsUnknownNotWeekdayTest(unittest.TestCase):
    """(a) 无官方年表 → unknown + 阻断，绝不默认是交易日。"""

    def test_trading_day_state_is_unknown_outside_official_years(self):
        self.assertEqual(cn_calendar.trading_day_state(date(2027, 1, 1)),
                         cn_calendar.UNKNOWN)
        self.assertEqual(cn_calendar.trading_day_state(date(2026, 6, 1)),
                         cn_calendar.TRADING)

    def test_expected_business_day_refuses_to_invent_a_date(self):
        exp = ops_health._expected_business_day(date(2027, 1, 5))
        self.assertIsNone(exp["date"])
        self.assertEqual(exp["state"], "unknown")
        self.assertEqual(exp["code"], coverage_policy.BLOCK_CALENDAR_UNKNOWN)
        self.assertIn("2027", exp["reason"])
        self.assertNotIn(FORBIDDEN, json.dumps(exp, ensure_ascii=False))

    def test_expected_business_day_resolves_inside_official_table(self):
        exp = ops_health._expected_business_day(date(2026, 12, 11))
        self.assertEqual(exp["state"], "official")
        self.assertEqual(exp["date"], date(2026, 12, 10))
        self.assertIsNone(exp["code"])

    def test_summarize_blocks_even_when_coverage_passes(self):
        out = coverage_policy.summarize(_rows(), "2027-03-01", "2027-03-01")
        self.assertTrue(out["due_attainment"]["pass"])
        self.assertIn(coverage_policy.BLOCK_CALENDAR_UNKNOWN, out["blocked_by"])
        self.assertFalse(out["qualified"])
        self.assertEqual(out["calendar"]["state"], "unknown")
        self.assertNotIn(FORBIDDEN, json.dumps(out, ensure_ascii=False, default=str))

    def test_unparsable_business_date_is_unknown_too(self):
        st = coverage_policy.calendar_state("not-a-date")
        self.assertEqual(st["state"], "unknown")
        self.assertEqual(st["code"], coverage_policy.BLOCK_CALENDAR_UNKNOWN)
        self.assertNotIn(FORBIDDEN, json.dumps(st, ensure_ascii=False))


class HealthTextSemanticsTest(unittest.TestCase):
    """(b) health 文本/reasons 不再出现「工作日即交易日」。"""

    def test_no_source_file_still_claims_weekday_equals_trading_day(self):
        hits = []
        for path in sorted(PKG.rglob("*.py")):
            text = path.read_text(encoding="utf-8", errors="ignore")
            if FORBIDDEN in text:
                hits.append(str(path.relative_to(ROOT)))
        self.assertEqual(hits, [], "仍把工作日当交易事实的文件：%s" % hits)

    def test_calendar_block_reports_gate_effect(self):
        out = ops_health._calendar_block(datetime(2026, 12, 13, 9, 0))
        self.assertIn("calendar_unknown_year", out["gate_effect"])
        self.assertIn("calendar_unknown_year", out["hint"])
        self.assertNotIn(FORBIDDEN, json.dumps(out, ensure_ascii=False))

    def test_calendar_state_detail_states_blocking_semantics(self):
        st = coverage_policy.calendar_state("2027-03-01")
        self.assertIn("calendar_unknown_year", st["detail"])
        self.assertIn("阻断", st["detail"])
        self.assertNotIn(FORBIDDEN, st["detail"])


class CoverageSemanticsIsStrictTest(unittest.TestCase):
    """(c) 覆盖率文本使用 strict 与 97%，due/full/90% 只作诊断。"""

    def test_threshold_constant_unchanged(self):
        self.assertEqual(coverage_policy.DUE_MIN, 0.97)
        self.assertEqual(coverage_policy.FULL_MIN, 0.88)
        self.assertEqual(coverage_policy.LEGACY_MIN, 0.90)

    def test_params_declare_strict_definition(self):
        out = coverage_policy.summarize(_rows(), "2026-12-11", "2026-12-11")
        params = out["params"]
        self.assertEqual(params["gate_basis"], "due_strict")
        self.assertEqual(params["gate_threshold_pct"], 97.0)
        self.assertIn("grace_new_fund", params["strict_definition"])
        self.assertIn("unknown_lifecycle", params["strict_definition"])
        self.assertIn("97", params["strict_definition"])
        self.assertIn("legacy_coverage_90", params["diagnostic_only"])

    def test_health_nav_semantics_block_is_strict(self):
        sem = ops_health._coverage_semantics()
        self.assertEqual(sem["gate_basis"], "due_strict")
        self.assertEqual(sem["gate_threshold_pct"], 97.0)
        self.assertIn("grace_new_fund", sem["strict_denominator"])
        self.assertEqual(sem["grace_excluded_reason"], "grace_new_fund")
        self.assertIn("legacy_coverage_90", sem["diagnostic_only"])
        self.assertIn("97", sem["note"])

    def test_health_source_text_names_strict_gate(self):
        for name in ("health.py", "ops_health.py", "universe.py"):
            text = (PKG / name).read_text(encoding="utf-8", errors="ignore")
            self.assertNotIn("90% 门槛只认这个", text)
            self.assertNotIn(FORBIDDEN, text)
        self.assertIn("strict 到期 97%", (PKG / "ops_health.py").read_text(encoding="utf-8"))
        self.assertIn("只作诊断", (PKG / "universe.py").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
