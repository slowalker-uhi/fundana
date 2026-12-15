"""D-147 / RATIO-02：比率口径的两种 basis 必须显式区分，且默认是 capped。

背景（Stage 6.21 审计）：bond_short 的 sortino cap=10，风格内 61.2% 的基金并列在
分位上界 69.409，动态阈值 q50 恒等于 cap 本身。截断是展示层的"≥10（评分截断）"，
不能反过来当"同风格中位"参与排名与门禁——所以算法要能算 raw。

但 Stage 6.22 / RATIO-02 纠正了上一轮越界：**正式当前计算回到 capped**（与原 v11
同尺度，复用修好的分位算法），raw + 2% 相对滞回只作为独立研究候选，必须显式传参、
用独立 batch_id。据此本文件的断言分两组：
* `ratio_basis="raw"` 显式传参时，raw 必须打破截断并列（研究路径的正确性）；
* 不传参时取正式口径 capped（那才是发布用的规则）。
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
        # 正式默认口径是 capped：不显式传 raw 时取截断列
        self.assertEqual(_raw(c, "sortino"), 10.0)
        self.assertEqual(_raw(c, "sortino", "raw"), 32.6)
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
        pct = compute_percentiles(self.cands, use_style=True, ratio_basis="raw")
        hi, mid, low = (pct[c["fcode"]]["sortino"] for c in
                        (self.cands[0], self.cands[1], self.cands[2]))
        self.assertGreater(hi, mid)
        self.assertGreater(mid, low)

    def test_formal_default_is_capped(self):
        pct = compute_percentiles(self.cands, use_style=True)
        self.assertEqual(pct["000001"]["sortino"], pct["000002"]["sortino"])

    def test_capped_basis_would_tie(self):
        pct = compute_percentiles(self.cands, use_style=True, ratio_basis="capped")
        self.assertEqual(pct["000001"]["sortino"], pct["000002"]["sortino"])


class ThresholdNotPinnedTest(unittest.TestCase):
    def test_style_quantile_exceeds_cap_on_raw_basis(self):
        # 20 只 bond_short，原始 sortino 8.0 → 27.5，全部在列里被截断到 10。
        cands = [cand("10%04d" % i, raw_sortino=8.0 + i * 1.0, sortino=10.0)
                 for i in range(20)]
        scores = {c["fcode"]: {"composite": 70.0} for c in cands}
        dyn = dynamic_thresholds(cands, scores, ratio_basis="raw")
        th = dyn["by_style"]["bond_short"]
        self.assertEqual(th["ratio_basis"], "raw")
        self.assertGreater(th["quantile_raw"]["sortino_1y"], 10.0)
        self.assertGreater(th["sortino_min"], 10.0)

    def test_formal_basis_is_capped(self):
        # 不传参 = 正式口径：阈值只能落在截断值尺度上（≤10），不会被 raw 拉到 27.5。
        cands = [cand("11%04d" % i, raw_sortino=8.0 + i * 1.0, sortino=10.0)
                 for i in range(20)]
        scores = {c["fcode"]: {"composite": 70.0} for c in cands}
        dyn = dynamic_thresholds(cands, scores)
        th = dyn["by_style"]["bond_short"]
        self.assertEqual(th["ratio_basis"], "capped")
        self.assertLessEqual(th["sortino_min"], 10.0)

    def test_raw_basis_recorded_in_params(self):
        cands = [cand("20%04d" % i, raw_sortino=10.0 + i, sortino=10.0) for i in range(5)]
        scores = {c["fcode"]: {"composite": 70.0} for c in cands}
        dyn = dynamic_thresholds(cands, scores, ratio_basis="raw")
        self.assertEqual(dyn["ratio_basis"], "raw")
        self.assertEqual(dyn["params"]["ratio_basis"], "raw")
        self.assertEqual(dyn["global"]["ratio_basis"], "raw")
        # raw 才叠加 2% 相对带；正式 capped 不得叠
        self.assertTrue(dyn["params"]["hysteresis_rel"])
        capped = dynamic_thresholds(cands, scores)
        self.assertEqual(capped["params"]["hysteresis_rel"], {})


class ApplyDynamicRawTest(unittest.TestCase):
    def _dyn(self, sortino_min):
        th = with_band({"ratio_basis": "raw", "composite_min": 62.0, "annual_min_pct": 1.0,
                        "sharpe_min": 0.5, "sortino_min": sortino_min, "calmar_min": 2.0,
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
    def test_relative_band_only_on_raw_basis(self):
        th = with_band({"ratio_basis": "raw", "sortino_min": 10.35, "sharpe_min": 0.5,
                        "calmar_min": 2.0})
        # 10.35 × 2% = 0.207 > 绝对量 0.10 → exit 取 10.143
        self.assertAlmostEqual(th["sortino_min_exit"], 10.143, places=6)
        # calmar 2.0 × 2% = 0.04 < 绝对量 0.30 → 仍用绝对量
        self.assertAlmostEqual(th["calmar_min_exit"], 1.7, places=6)

    def test_formal_capped_keeps_absolute_band(self):
        # 正式 capped 口径不叠加 2% 相对带：exit = 10.35 - 0.10
        th = with_band({"sortino_min": 10.35, "sharpe_min": 0.5, "calmar_min": 2.0})
        self.assertAlmostEqual(th["sortino_min_exit"], 10.25, places=6)


class ContractTest(unittest.TestCase):
    def test_contract_is_v12_1_capped(self):
        self.assertEqual(T.SCREEN_CONTRACT, "screen-bond-v12.1-2026.12.15")
        self.assertEqual(T.RATIO_BASIS, "capped")
        self.assertEqual(T.RATIO_SHADOW_BASIS, "raw")
        self.assertEqual(T.SCREEN_SHADOW_CONTRACTS["raw"], "screen-bond-v12raw-2026.12.14")
        self.assertEqual(T.SCREEN_CONTRACT_V11, "screen-bond-v11-2026.12.7")
