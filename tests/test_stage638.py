# -*- coding: utf-8 -*-
"""Stage 6.38 回归：增强动态研究评分、等价清理、发布绑定复核。"""
from __future__ import annotations

import itertools
import json
import sqlite3
import unittest
from unittest import mock

from fundana.screen import dynamic_enhanced as D
from fundana.screen import engine as E
from fundana.screen import holdings_review as R
from fundana.screen import thresholds as T


def _share(code, family, total_return, mdd, cost=0.5, wins=None, fee=True,
           redemption=0.0):
    net = round(total_return - cost, 4) if fee else None
    return {
        "fcode": code, "name": "样本" + code, "family_id": family,
        "style_code": "bond_secondary_enhanced",
        "manager_tenure_min_days": 1000,
        "asset_scale_billion": 10.0, "share_scale_billion": 5.0,
        "buyable_state": "confirmed_yes", "purchase_status": "开放申购",
        "_metric": {"365": {"total_return_pct": total_return, "mdd_dec": mdd}},
        "_cost": cost if fee else None,
        "_total_cost": cost if fee else None,
        "_transaction_cost": cost if fee else None,
        "_fee_ok": bool(fee),
        "_net_return": net,
        "_return": total_return,
        "_mdd": mdd * 100.0,
        "_chain_valid": True,
        "_chain": {"valid": True, "reason": None, "basis": "unit_nav_total_return",
                   "n_obs": 240, "events_applied": 0, "start": "2025-12-18",
                   "end": "2026-12-18", "source": "test"},
        "_history_3y_ok": True, "_scale_pit_ok": True,
        "_absolute_mdd_limit": 8.0,
        "_absolute_mdd_ok": bool(mdd * 100.0 <= 8.0),
        "_frozen_relative_mdd_pass": True,
        "_fees": {"cost_1y_pct": cost if fee else None,
                  "transaction_cost_pct": cost if fee else None,
                  "missing": [] if fee else ["redemption_1y_pct"],
                  "recurring_fee_pct": 0.3 if fee else 0.3,
                  "purchase_fee_pct": 0.2 if fee else 0.2,
                  "redemption_1y_pct": redemption if fee else None},
        "_windows": wins if wins is not None else [0.1, 0.2, 0.3, 0.4],
    }


class DynamicEnhancedScoringTest(unittest.TestCase):
    def test_negative_market_still_has_relative_pass_and_one_family_vote(self):
        shares = []
        for i in range(35):
            # All absolute returns are negative; the dynamic line must still
            # compare within-style relative performance.
            shares.append(_share("A%03d" % i, "F%03d" % i,
                                 -10.0 + i * 0.2, 0.02 + i * 0.001,
                                 wins=[-0.5 + i * 0.02, -0.4 + i * 0.02,
                                       -0.3 + i * 0.02, -0.2 + i * 0.02]))
        # An expensive C share must not become the family representative.
        shares.append(_share("C000", "F000", -10.0, 0.02, cost=1.0,
                             wins=[-0.5, -0.4, -0.3, -0.2]))
        out = D._score_style(shares, "bond_secondary_enhanced", None)
        self.assertEqual(out["status"], "ok")
        self.assertEqual(out["effective_families"], 35)
        self.assertLess(out["median_net_return_pct"], 0)
        self.assertIsNotNone(out["threshold"])
        passed = [c for c in out["candidates"] if c["dynamic_passed"]]
        self.assertTrue(passed)
        rep = next(c for c in out["candidates"] if c["fcode"] == "A000")
        best = next(c for c in out["candidates"] if c["fcode"] == "A034")
        # A000 is the family representative (same cost, lowest code) and also
        # the weakest member; the dynamic line must not be dragged below it.
        self.assertIn("A000", out["representative_codes"])
        self.assertLess(rep["composite"], out["threshold"])
        self.assertGreater(best["composite"], out["threshold"])
        self.assertNotIn("C000", out["representative_codes"])
        c000 = next(c for c in out["candidates"] if c["fcode"] == "C000")
        self.assertFalse(c000["dynamic_passed"])
        # All displayed facts are kept: absolute, net-of-fee and excess.
        self.assertLess(best["absolute_return_pct"], 0)
        self.assertLess(best["net_return_pct"], best["absolute_return_pct"])
        self.assertAlmostEqual(best["excess_pct"],
                               best["net_return_pct"] - out["median_net_return_pct"], places=3)

    def test_missing_fee_is_not_scored_as_free(self):
        shares = [_share("A%03d" % i, "F%03d" % i, -3.0 + i * 0.1,
                         0.02 + i * 0.001) for i in range(30)]
        shares.append(_share("BAD", "FBAD", 20.0, 0.0, fee=False))
        out = D._score_style(shares, "bond_secondary_enhanced", None)
        bad = next(c for c in out["candidates"] if c["fcode"] == "BAD")
        self.assertEqual(bad["status"], "missing_fee")
        self.assertIsNone(bad["composite"])
        self.assertFalse(bad["dynamic_passed"])
        self.assertEqual(out["score_status_counts"].get("missing_fee"), 1)

    def test_missing_redemption_fee_is_not_zero(self):
        row = {"recurring_fee_pct": 0.3, "purchase_fee_pct": 0.2,
               "redemption_1y_pct": None}
        fees = D._fee_breakdown(row)
        self.assertIsNone(fees["cost_1y_pct"])
        self.assertIn("redemption_1y_pct", fees["missing"])
        zero = D._fee_breakdown({**row, "redemption_1y_pct": 0.0})
        self.assertAlmostEqual(zero["cost_1y_pct"], 0.5)

    def test_missing_window_has_its_own_reason(self):
        shares = [_share("A%03d" % i, "F%03d" % i, 1.0 + i * 0.1, 0.02)
                  for i in range(30)]
        shares.append(_share("NOWIN", "FNOWIN", 9.0, 0.0, wins=None))
        shares[-1]["_windows"] = None
        out = D._score_style(shares, "bond_secondary_enhanced", None)
        row = next(c for c in out["candidates"] if c["fcode"] == "NOWIN")
        self.assertEqual(row["status"], "missing_window")
        self.assertIsNone(row["composite"])
        self.assertFalse(row["dynamic_passed"])

    def test_insufficient_families_does_not_emit_pass(self):
        shares = [_share("A%03d" % i, "F%03d" % i, 1.0 + i * 0.1, 0.02)
                  for i in range(10)]
        out = D._score_style(shares, "bond_secondary_enhanced", None)
        self.assertEqual(out["status"], "insufficient_peers")
        self.assertIsNone(out["threshold"])
        self.assertEqual(out["candidates"], [])

    def test_ties_get_half_credit_and_tie_threshold_passes(self):
        self.assertEqual(D._pct_rank([1.0, 1.0, 1.0], 1.0), 50.0)
        self.assertEqual(D._pct_rank([1.0, 2.0], 1.0), 25.0)
        # 30 identical families: median composite is the same tied value and
        # the dynamic line is inclusive (>= threshold).
        shares = [_share("A%03d" % i, "F%03d" % i, 1.0, 0.02,
                         wins=[0.1, 0.2, 0.3, 0.4]) for i in range(30)]
        out = D._score_style(shares, "bond_secondary_enhanced", None)
        self.assertEqual(out["status"], "ok")
        self.assertEqual(out["threshold_tie_count"], 30)
        self.assertTrue(all(c["dynamic_passed"] for c in out["candidates"]))
        self.assertTrue(all(abs(c["above_line"]) < 1e-9 for c in out["candidates"]))

    def test_family_representative_is_cheapest_then_lowest_code(self):
        shares = [_share("B100", "F1", 1.0, 0.02, cost=0.6) for _ in range(30)]
        for i in range(30):
            shares[i]["fcode"] = "B%03d" % i
            shares[i]["family_id"] = "G%03d" % i
        # Same family, two shares with equal cost: lowest code must be the rep.
        shares.append(_share("A999", "F1", 1.0, 0.02, cost=0.6))
        shares.append(_share("A001", "F1", 1.0, 0.02, cost=0.6))
        out = D._score_style(shares, "bond_secondary_enhanced", None)
        self.assertIn("A001", out["representative_codes"])
        self.assertNotIn("A999", out["representative_codes"])
        self.assertNotIn("B100", out["representative_codes"])

    def test_all_downstream_violation_has_no_research_candidate(self):
        stage, label = D._classify_downstream(False, "holdings_violation")
        self.assertEqual(stage, "holdings_violation")
        self.assertIn("超限", label)
        cands = [{"fcode": "A", "family_id": "F", "cost_1y_pct": 0.5,
                  "dynamic_passed": True, "stage": stage}]
        D._fold_qualified(cands)
        self.assertEqual(cands[0]["stage"], "holdings_violation")
        self.assertEqual(sum(1 for c in cands if c["stage"] == "research_candidate"), 0)

    def test_replay_downstream_all_violation_full_chain(self):
        conn = sqlite3.connect(":memory:")
        conn.execute("CREATE TABLE fund_profile(fcode TEXT, manager_career_min_days INTEGER)")
        conn.execute("INSERT INTO fund_profile VALUES('A', 2000)")
        cands = [{"fcode": "A", "name": "样本A", "style_code": "bond_secondary_enhanced",
                  "family_id": "F", "cost_1y_pct": 0.5, "dynamic_passed": True,
                  "manager_tenure_min_days": 2000}]
        elig = {"state": "holdings_violation", "label": "已知持仓超限",
                "unknown_constraints": [], "violated_constraints": ["top10"],
                "limited_constraints": [], "constraints": [], "report_period": "2026Q3",
                "holdings_scope": "top10", "holdings_coverage_pct": 60.0}
        risk = {"summary": {"blocked": False, "blocked_flags": [], "status": "watch"}}
        with mock.patch.object(D.risk_gate, "assess", return_value=risk), \
                mock.patch.object(D.screen_engine, "_holdings_gate",
                                  return_value=(elig, True)):
            D._replay_downstream(conn, cands, "2026-12-18")
        self.assertEqual(cands[0]["stage"], "holdings_violation")
        self.assertEqual(cands[0]["violated_constraints"], ["top10"])
        D._fold_qualified(cands)
        self.assertEqual(cands[0]["stage"], "holdings_violation")
        self.assertFalse(cands[0].get("family_representative"))
        conn.close()

    def test_window_split_uses_four_non_overlapping_buckets(self):
        from datetime import date, timedelta
        start = date(2025, 12, 18)
        end = date(2026, 12, 18)
        dates, returns = [], []
        cur = start + timedelta(days=1)
        while cur <= end:
            dates.append(cur.isoformat())
            returns.append(0.001)
            cur += timedelta(days=1)
        wins = D._split_window_returns(dates, returns, start, end)
        self.assertIsNotNone(wins)
        self.assertEqual(len(wins), 4)
        self.assertTrue(all(x > 0 for x in wins))
        # Missing any bucket's observations is not silently filled with zero.
        self.assertIsNone(D._split_window_returns(dates[:200], returns[:200], start, end))


class EngineEquivalenceTest(unittest.TestCase):
    def test_enhanced_strict_7_of_5_equals_6_of_4_when_scale_always_passes(self):
        for bits in itertools.product([True, False], repeat=6):
            seven = {f"c{i}": {"pass": bits[i]} for i in range(6)}
            seven["scale"] = {"pass": True}
            six = {f"c{i}": {"pass": bits[i]} for i in range(6)}
            old = E.enhanced_strict_overlay(seven, 5)
            new = E.enhanced_strict_overlay(six, 4, scale_removed=True,
                                            legacy_min=5, legacy_total=7)
            self.assertEqual(old["pass"], new["pass"], bits)
            self.assertEqual(old["pass"], sum(bits) >= 4, bits)
            self.assertEqual(new["legacy_min"], 5)
            self.assertEqual(new["legacy_total"], 7)
            self.assertTrue(new["scale_removed_by_l5"])

    def test_enhanced_scale_check_is_redundant_above_l5_floor(self):
        cand = {
            "fcode": "E1", "style_code": "bond_secondary_enhanced",
            "asset_scale_billion": 2.0, "recurring_fee_pct": 0.3,
            "purchase_fee_pct": 0.2, "max_sub_fee_pct": 0.5, "has_discount": 0,
            "metrics": {365: {"annual_dec": 0.06, "sharpe": 1.5, "calmar_dec": 3.0,
                              "mdd_dec": 0.03, "positive_ratio_pct": 60.0}},
        }
        peers = {"annual_min_pct": 1.0, "sharpe_min": 0.2, "calmar_min": 0.8,
                 "mdd_max": 0.08, "positive_min_pct": 51.0, "fee_max_pct": 1.2,
                 "scale_min": 1.0, "formal_score_min": 55.0}
        with_scale = E.enhanced_relative_checks(cand, "bond_secondary_enhanced", peers, 70.0)
        without = E.enhanced_relative_checks(cand, "bond_secondary_enhanced", peers, 70.0,
                                             include_scale=False)
        self.assertIn("scale", with_scale)
        self.assertNotIn("scale", without)
        self.assertTrue(with_scale["scale"]["pass"])
        self.assertEqual({k: v["pass"] for k, v in with_scale.items() if k != "scale"},
                         {k: v["pass"] for k, v in without.items()})
        strict7 = E.enhanced_checks(cand, "bond_secondary_enhanced")
        strict6 = E.enhanced_checks(cand, "bond_secondary_enhanced", include_scale=False)
        self.assertEqual(len(strict7), 7)
        self.assertEqual(len(strict6), 6)
        self.assertTrue(strict7["scale"]["pass"])
        self.assertEqual({k: v["pass"] for k, v in strict7.items() if k != "scale"},
                         {k: v["pass"] for k, v in strict6.items()})

    def test_stable_composite_is_compared_once_with_stricter_of_two_bounds(self):
        cand = {"fcode": "S1", "style_code": "bond_pure",
                "metrics": {365: {"annual_dec": 0.03, "sharpe": 1.2, "sortino": 2.0,
                                  "calmar_dec": 3.0, "non_negative_ratio_pct": 80.0,
                                  "mdd_dec": 0.01, "vol_dec": 0.02},
                            1095: {"years": 3.0}},
                "recurring_fee_pct": 0.3, "purchase_fee_pct": 0.2,
                "max_sub_fee_pct": 0.5, "has_discount": 0}
        for q70, comp, incumbent in ((55.0, 58.0, True), (55.0, 61.9, False),
                                     (70.0, 66.0, True), (70.0, 64.9, True),
                                     (70.0, 65.0, True)):
            th = {"composite_min": max(T.FIXED["composite_min"], q70),
                  "composite_min_exit": max(T.FIXED["composite_min"], q70) - 5.0}
            dyn = {"global": th, "by_style": {}, "ratio_basis": T.RATIO_BASIS}
            scores = {"composite": comp, "coverage": {"is_full_3y": True}}
            old_fixed = E.fixed_checks(cand, scores)
            new_fixed = E.fixed_checks(cand, scores, include_composite=False)
            old_pass = (all(v["pass"] for v in old_fixed.values())
                        and E.apply_dynamic(cand, {"composite": comp}, dyn,
                                            incumbent=incumbent)["composite"]["pass"])
            dc = E.apply_dynamic(cand, {"composite": comp}, dyn, incumbent=incumbent)
            new_pass = (not any(not v["pass"] for v in new_fixed.values())
                        and dc["composite"]["pass"])
            self.assertNotIn("composite", new_fixed)
            self.assertEqual(old_pass, new_pass, (q70, comp, incumbent))
            if incumbent and q70 <= 62.0:
                # Old fixed 62 beats the dynamic exit 57 for incumbents.
                self.assertEqual(dc["composite"]["min"], T.FIXED["composite_min"])
            if q70 > 62.0 and incumbent:
                # Dynamic exit (q70-5) beats the fixed floor when it is stricter.
                self.assertEqual(dc["composite"]["min"], q70 - 5.0)


class HoldingsReviewPublicationBindingTest(unittest.TestCase):
    def test_default_uses_committed_publication_not_newer_research_run(self):
        conn = sqlite3.connect(":memory:")
        conn.row_factory = sqlite3.Row
        conn.executescript("""
        CREATE TABLE fund(fcode TEXT PRIMARY KEY, name TEXT);
        CREATE TABLE publication(publication_id TEXT, run_id TEXT, generation INTEGER,
          status TEXT);
        CREATE TABLE screen_run(run_id TEXT PRIMARY KEY, created_at TEXT, nav_as_of TEXT,
          metric_as_of TEXT, formula_contract TEXT, screen_contract TEXT);
        CREATE TABLE screen_decision(run_id TEXT, fcode TEXT, layer_reached TEXT,
          passed INTEGER, reason_codes_json TEXT, style_code TEXT, risk_json TEXT);
        INSERT INTO publication VALUES('p1','old-run',1,'committed');
        INSERT INTO screen_run VALUES('old-run','2026-12-20T10:00:00+08:00','2026-12-18',
          '2026-12-18','c','s');
        INSERT INTO screen_run VALUES('new-research','2026-12-21T10:00:00+08:00','2026-12-18',
          '2026-12-18','c','s');
        INSERT INTO fund VALUES('A','正式快照'),('B','研究快照');
        """)
        hel = {"state": "holdings_unknown", "label": "待核", "holdings_scope": "top5",
               "holdings_coverage_pct": 20.0, "report_period": "2026Q3",
               "unknown_constraints": ["credit_issuer"], "violated_constraints": [],
               "limited_constraints": [], "constraints": []}
        for run, code in (("old-run", "A"), ("new-research", "B")):
            conn.execute("INSERT INTO screen_decision VALUES(?,?,?,?,?,?,?)",
                         (run, code, "L8H", 0, json.dumps(["holdings_unknown:credit_issuer"]),
                          "bond_pure", json.dumps({"holdings_eligibility": hel})))
        conn.commit()
        out = R.pending(conn, limit=50)
        self.assertEqual(out["run_id"], "old-run")
        self.assertEqual([x["fcode"] for x in out["items"]], ["A"])
        conn.close()

    def test_reason_filter_matches_single_constraint_inside_combination(self):
        conn = sqlite3.connect(":memory:")
        conn.row_factory = sqlite3.Row
        conn.executescript("""
        CREATE TABLE fund(fcode TEXT PRIMARY KEY, name TEXT);
        CREATE TABLE screen_run(run_id TEXT PRIMARY KEY, created_at TEXT, nav_as_of TEXT,
          metric_as_of TEXT, formula_contract TEXT, screen_contract TEXT);
        CREATE TABLE screen_decision(run_id TEXT, fcode TEXT, layer_reached TEXT,
          passed INTEGER, reason_codes_json TEXT, style_code TEXT, risk_json TEXT);
        INSERT INTO screen_run VALUES('r1','2026-12-20T10:00:00+08:00','2026-12-18',
          '2026-12-18','c','s');
        INSERT INTO fund VALUES('A','仅发行人'),('B','发行人+前十'),('C','仅前十');
        """)
        def hel(unknown):
            return {"state": "holdings_unknown", "label": "待核", "holdings_scope": "top5",
                    "holdings_coverage_pct": 20.0, "report_period": "2026Q3",
                    "unknown_constraints": unknown, "violated_constraints": [],
                    "limited_constraints": [], "constraints": []}
        for code, unknown in (("A", ["credit_issuer"]),
                              ("B", ["credit_issuer", "top10"]),
                              ("C", ["top10"])):
            conn.execute("INSERT INTO screen_decision VALUES(?,?,?,?,?,?,?)",
                         ("r1", code, "L8H", 0,
                          json.dumps(["holdings_unknown:" + x for x in unknown]),
                          "bond_pure",
                          json.dumps({"holdings_eligibility": hel(unknown)})))
        conn.commit()
        all_rows = R.pending(conn, "r1", limit=50)
        self.assertEqual([x["fcode"] for x in all_rows["items"]], ["A", "B", "C"])
        credit = R.pending(conn, "r1", limit=50, reason="credit_issuer")
        self.assertEqual([x["fcode"] for x in credit["items"]], ["A", "B"])
        self.assertEqual(credit["total_before_reason"], 3)
        self.assertEqual(credit["by_constraint"], {"credit_issuer": 2, "top10": 2})
        prefixed = R.pending(conn, "r1", limit=50, reason="unknown:top10")
        self.assertEqual([x["fcode"] for x in prefixed["items"]], ["B", "C"])
        enh = R.pending(conn, "r1", limit=50, reason="credit_issuer",
                        board="bond_enhanced")
        self.assertEqual([x["fcode"] for x in enh["items"]], [])
        self.assertEqual(enh["total_before_reason"], 0)
        conn.close()


if __name__ == "__main__":
    unittest.main()
