"""D-147：比率指标分位/阈值/滞回必须用原始值（raw_*），不得用截断值。

背景（Stage 6.21 审计）：bond_short 的 sortino cap=10，风格内 61.2% 的基金并列在
分位上界 69.409，动态阈值 q50 恒等于 cap 本身。截断是展示层的"≥10（评分截断）"，
不能反过来当"同风格中位"参与排名与门禁。
"""
import unittest

from fundana.screen import thresholds as T
from fundana.screen.engine import (RAW_RATIO_FIELDS, _raw, apply_dynamic,
                                   compute_percentiles, dynamic_thresholds,
                                   with_band)


def cand(code, *, style="bond_short", raw_sortino=None, raw_sharpe=None,
         raw_calmar=None, sortino=1.5, sharpe=1.2, calmar=3.0,
         annual=0.03, composite=None):
    m = {"annual_dec": annual, "total_return_pct": annual * 100, "sharpe": sharpe,
         "sortino": sortino, "calmar_dec": calmar, "mdd_dec": 0.01, "vol_dec": 0.02,
         "positive_ratio_pct": 60.0, "flat_ratio_pct": 10.0,
         "non_negative_ratio_pct": 70.0}
    if raw_sortino is not None:
        m["raw_sortino"] = raw_sortino
    if raw_sharpe is not None:
        m["raw_sharpe"] = raw_sharpe
    if raw_calmar is not None:
        m["raw_calmar"] = raw_calmar
    return {"fcode": code, "name": code, "style_code": style, "metrics": {365: m},
            "asset_scale_billion": 5.0, "recurring_fee_pct": 0.35, "mgr_fee_pct": 0.30,
            "trust_fee_pct": 0.05, "sales_fee_pct": 0.0}


class RawFieldTest(unittest.TestCase):
    def test_ratio_fields_map_to_raw_columns(self):
        c = cand("000001", raw_sortino=32.6, sortino=10.0)
        self.assertEqual(_raw(c, "sortino"), 32.6)
        self.assertEqual(_raw(c, "sortino", "capped"), 10.0)
        self.assertEqual(RAW_RATIO_FIELDS["calmar_dec"], "raw_calmar")

    def test_non_ratio_fields_untouched(self):
        c = cand("000001", raw_sortino=32.6)
        self.assertEqual(_raw(c, "annual_1y"), 0.03)


class PercentileBasisTest(unittest.TestCase):
    def setUp(self):
        # 三只同风格：前两只都被 cap 截断到 10，原始值 30 / 12。
        self.cands = [cand("000001", raw_sortino=30.0, sortino=10.0),
                      cand("000002", raw_sortino=12.0, sortino=10.0),
                      cand("000003", raw_sortino=3.0, sortino=3.0)]

    def test_raw_basis_breaks_the_cap_tie(self):
        pct = compute_percentiles(self.cands, use_style=True)
        hi, mid, low = (pct[c["fcode"]]["sortino"] for c in
                        (self.cands[0], self.cands[1], self.cands[2]))
        self.assertGreater(hi, mid)
        self.assertGreater(mid, low)

    def test_capped_basis_would_tie(self):
        pct = compute_percentiles(self.cands, use_style=True, ratio_basis="capped")
        self.assertEqual(pct["000001"]["sortino"], pct["000002"]["sortino"])


class ThresholdNotPinnedTest(unittest.TestCase):
    def test_style_quantile_exceeds_cap(self):
        # 20 只 bond_short，原始 sortino 8.0 → 27.5，全部在列里被截断到 10。
        cands = [cand("10%04d" % i, raw_sortino=8.0 + i * 1.0, sortino=10.0)
                 for i in range(20)]
        scores = {c["fcode"]: {"composite": 70.0} for c in cands}
        dyn = dynamic_thresholds(cands, scores)
        th = dyn["by_style"]["bond_short"]
        self.assertEqual(th["ratio_basis"], "raw")
        self.assertGreater(th["quantile_raw"]["sortino_1y"], 10.0)
        self.assertGreater(th["sortino_min"], 10.0)

    def test_raw_basis_recorded_in_params(self):
        cands = [cand("20%04d" % i, raw_sortino=10.0 + i, sortino=10.0) for i in range(5)]
        scores = {c["fcode"]: {"composite": 70.0} for c in cands}
        dyn = dynamic_thresholds(cands, scores)
        self.assertEqual(dyn["ratio_basis"], "raw")
        self.assertEqual(dyn["params"]["ratio_basis"], "raw")
        self.assertEqual(dyn["global"]["ratio_basis"], "raw")


class ApplyDynamicRawTest(unittest.TestCase):
    def _dyn(self, sortino_min):
        th = with_band({"composite_min": 62.0, "annual_min_pct": 1.0, "sharpe_min": 0.5,
                        "sortino_min": sortino_min, "calmar_min": 2.0,
                        "non_negative_min_pct": 40.0, "fee_max_pct": 1.0})
        return {"by_style": {"bond_short": dict(th, n=30)}, "global": dict(th, n=30),
                "ratio_basis": "raw"}

    def test_capped_fund_compared_on_raw_value(self):
        # 原始 11.2 被截断到 10.0：阈值 10.35 下必须通过。
        c = cand("000001", raw_sortino=11.2, sortino=10.0)
        checks = apply_dynamic(c, {"composite": 70.0}, self._dyn(10.35))
        self.assertEqual(checks["sortino"]["value"], 11.2)
        self.assertTrue(checks["sortino"]["pass"])
        self.assertEqual(checks["_meta"]["ratio_basis"], "raw")

    def test_below_raw_threshold_fails(self):
        c = cand("000001", raw_sortino=9.1, sortino=9.1)
        checks = apply_dynamic(c, {"composite": 70.0}, self._dyn(10.35))
        self.assertFalse(checks["sortino"]["pass"])


class HysteresisTest(unittest.TestCase):
    def test_relative_band_on_raw_scale(self):
        th = with_band({"sortino_min": 10.35, "sharpe_min": 0.5, "calmar_min": 2.0})
        # 10.35 × 2% = 0.207 > 绝对量 0.10 → exit 取 10.143
        self.assertAlmostEqual(th["sortino_min_exit"], 10.143, places=6)
        # calmar 2.0 × 2% = 0.04 < 绝对量 0.30 → 仍用绝对量
        self.assertAlmostEqual(th["calmar_min_exit"], 1.7, places=6)


class ContractTest(unittest.TestCase):
    def test_contract_bumped_to_v12(self):
        self.assertEqual(T.SCREEN_CONTRACT, "screen-bond-v12-2026.12.14")
        self.assertEqual(T.RATIO_BASIS, "raw")
