"""DUE-01：strict due 读数必须从 policy 进入证据，而不是被写成 unavailable/den=0。

12-15 首个恢复 run 的真实症状：pools_json.coverage_policy 里没有顶层 due_strict
（decide() 只拷了子集），coverage_evidence.build() 读不到 → 证据写成
`due_strict_97 = {den:0, source:"unavailable", pass:false}`，而真实读数
（7723/7987，差 25 只）其实在 policy["params"]["due_strict"] 里。
"""
import unittest
from unittest import mock

from fundana import coverage_evidence as CE
from fundana import coverage_policy as CP


def _report():
    return {
        "should_disclose": {"size": 8746, "covered": 7793, "effective_date": None,
                            "coverage_pct": None, "by_date": [
                                {"date": "2026-12-14", "funds": 7793, "coverage_pct": 89.1}]},
        "coverage_policy": {},
    }


class TestDueStrictEvidence(unittest.TestCase):
    def test_top_level_due_strict_reaches_evidence(self):
        policy = {"mode": "active_pilot", "qualified": False,
                  "blocked_by": ["due_strict_obligation_below_97"],
                  "target_date": "2026-12-14",
                  "exact_date_coverage": {"num": 7793, "den": 8746, "pct": 89.1036},
                  "verified_due_covered": 7723, "due_universe_size": 7925,
                  "by_class": {"daily": {"due": 7900}},
                  "due_strict": {"covered": 7723, "denominator": 7987, "needed": 7748,
                                 "shortfall": 25, "pass": False}}
        rep = _report(); rep["coverage_policy"] = policy
        ev = CE.build(rep, business_date="2026-12-15", nav_as_of="2026-12-14",
                      universe_hash="u", context_id="c", computed_at="t")
        ds = ev["due_strict_97"]
        self.assertEqual(ds["source"], "policy_due_strict")
        self.assertEqual(ds["num"], 7723)
        self.assertEqual(ds["den"], 7987)
        self.assertEqual(ds["shortfall"], 25)
        self.assertFalse(ds["pass"])
        self.assertAlmostEqual(ds["pct"], round(100.0 * 7723 / 7987, 4))

    def test_params_fallback_for_legacy_policy_shape(self):
        # 旧形状：顶层没有 due_strict，只在 params 里（12-15 真实 context 就是这样）
        policy = {"mode": "active_pilot", "qualified": False,
                  "blocked_by": ["due_strict_obligation_below_97"],
                  "target_date": "2026-12-14",
                  "exact_date_coverage": {"num": 7793, "den": 8746, "pct": 89.1036},
                  "verified_due_covered": 7723, "due_universe_size": 7925,
                  "params": {"due_strict": {"covered": 7723, "denominator": 7987,
                                            "needed": 7748, "shortfall": 25, "pass": False}}}
        rep = _report(); rep["coverage_policy"] = policy
        ev = CE.build(rep, business_date="2026-12-15", nav_as_of="2026-12-14",
                      universe_hash="u", context_id="c", computed_at="t")
        ds = ev["due_strict_97"]
        self.assertEqual(ds["source"], "policy_due_strict")
        self.assertEqual(ds["source_path"], "policy.params.due_strict")
        self.assertEqual(ds["den"], 7987)

    def test_no_due_strict_anywhere_is_still_unavailable(self):
        policy = {"mode": "active_pilot", "qualified": False, "blocked_by": [],
                  "target_date": "2026-12-14",
                  "exact_date_coverage": {"num": 7793, "den": 8746, "pct": 89.1036},
                  "verified_due_covered": 7723, "due_universe_size": 7925}
        rep = _report(); rep["coverage_policy"] = policy
        ev = CE.build(rep, business_date="2026-12-15", nav_as_of="2026-12-14",
                      universe_hash="u", context_id="c", computed_at="t")
        self.assertEqual(ev["due_strict_97"]["source"], "unavailable")
        self.assertEqual(ev["due_strict_97"]["den"], 0)

    def test_decide_propagates_due_strict_to_top_level(self):
        fake_res = {"qualified": False, "blocked_by": ["due_strict_obligation_below_97"],
                    "full_universe_size": 8746, "due_universe_size": 7925,
                    "verified_due_covered": 7723, "unknown_or_unverified_due": 202,
                    "exact_date_coverage": {"num": 7793, "den": 8746, "pct": 89.1036},
                    "expected_disclosure_coverage": {}, "usable_nav_coverage": {},
                    "overdue_disclosure_rate": {}, "unknown_schedule_count": 0,
                    "legacy_coverage_90": {}, "due_threshold": 0.97, "full_threshold": 0.88,
                    "due_pass": False, "full_pass": True, "by_class": {"daily": {"due": 7900}},
                    "due_strict": {"covered": 7723, "denominator": 7987, "needed": 7748,
                                   "shortfall": 25, "pass": False},
                    "due_strict_pass": False, "params": {"due_strict": {"covered": 7723}}}
        rep = _report()
        rep["should_disclose"]["by_date"] = [
            {"date": "2026-12-14", "funds": 7793, "coverage_pct": 89.1}]
        with mock.patch.object(CP, "evaluate_date", return_value=fake_res):
            out = CP.decide(None, None, rep, "2026-12-15")
        self.assertIn("due_strict", out)
        self.assertEqual(out["due_strict"]["denominator"], 7987)
        self.assertEqual(out["due_strict"]["shortfall"], 25)
        self.assertFalse(out["due_strict_pass"])
        self.assertIn("due_attainment", out)
        self.assertIn("grace_not_due", out)


if __name__ == "__main__":
    unittest.main()
