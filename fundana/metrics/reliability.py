"""风险调整比率的可解释性判定（Stage 6.19 / D-124、RATIO-01）。

这里**不改任何公式**，也不重新计算比率。它只回答三个问题：

1. 屏幕上的数是原始值，还是评分前的截断值？（cap 是存储级截断，raw_* 同存）
2. 这个比率的**分母**是否可靠到可以比较？（回撤/下行偏差是否接近报价精度）
3. 如果不可靠，是不可估计、窗口太短、频率太稀，还是样本不足？

判定依据全部来自 fund_metric 已落库字段：
period_days / n_obs / mdd_dec / annual_dec / obs_freq_days / max_gap_days /
risk_estimable / risk_estimable_reason / undefined_reasons_json /
raw_sharpe / raw_sortino / raw_calmar / *_cap_hit。

设计取舍：
- 阈值只用于**标记不可靠**，不用于改分、不改排序、不删样本。
- 报价精度按净值四位小数（0.0001）估计；净值约 1.0 时一个最小变动约 1bp。
  回撤小于 10bp 相当于只有十来个最小变动单位，Calmar 的分母因此不可辨识。
- 下行偏差用 (annual - mar) / raw_sortino 反推（代数恒等，不引入新口径）。
"""
from __future__ import annotations

import json
from typing import Any, Mapping

CAPS: dict[str, float] = {"sharpe": 5.0, "sortino": 10.0, "calmar": 20.0}
QUOTE = 1e-4                 # 净值四位小数
COARSE_MDD_BP = 10.0         # 回撤 < 10bp → 分母接近报价精度
COARSE_DOWNSIDE_BP = 50.0    # 年化下行偏差 < 50bp → Sortino 分母接近噪声
SHORT_SPAN_DAYS = 90         # ≤90 天窗口不足以估计年度风险
LOW_FREQ_DAYS = 3.0          # 观测间隔中位数 >3 天 = 周频或更稀

RATIO_FIELDS = {
    "sharpe": ("sharpe", "raw_sharpe", "sharpe_cap_hit"),
    "sortino": ("sortino", "raw_sortino", "sortino_cap_hit"),
    "calmar": ("calmar_dec", "raw_calmar", "calmar_cap_hit"),
}

RELIABILITY_CN = {
    "ok": "可用",
    "coarse_denominator": "分母接近报价精度",
    "short_span": "窗口过短，不足以估计年度风险",
    "low_frequency": "观测频率过稀（周频或更慢）",
    "insufficient_evidence": "样本不足，不能估计",
    "undefined": "不可估计",
}


def _num(v: Any) -> float | None:
    if isinstance(v, bool) or v is None:
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if f == f and abs(f) != float("inf") else None


def _reasons(row: Mapping[str, Any]) -> list[str]:
    raw = row.get("undefined_reasons_json")
    if not raw:
        return []
    if isinstance(raw, (list, tuple)):
        return [str(x) for x in raw]
    try:
        got = json.loads(raw)
    except (TypeError, ValueError):
        return []
    return [str(x) for x in got] if isinstance(got, list) else []


def _mdd_bp(mdd_dec: float | None) -> float | None:
    return None if mdd_dec is None else mdd_dec * 10000.0


def _downside_bp(annual_dec: float | None, raw_sortino: float | None,
                 mar: float) -> float | None:
    """年化下行偏差（bp）。由 (annual - mar) / raw_sortino 反推，与 risk.py 同源。"""
    if annual_dec is None or raw_sortino in (None, 0.0):
        return None
    return abs((annual_dec - mar) / raw_sortino) * 10000.0


def assess_ratio(name: str, row: Mapping[str, Any], *, mar: float) -> dict[str, Any]:
    """单个比率的显示状态。name ∈ {sharpe, sortino, calmar}。"""
    value_key, raw_key, hit_key = RATIO_FIELDS[name]
    cap = CAPS[name]
    value = _num(row.get(value_key))
    raw = _num(row.get(raw_key))
    hit = bool(row.get(hit_key) or 0)
    period_days = int(row.get("period_days") or 0)
    n_obs = int(row.get("n_obs") or 0)
    freq = _num(row.get("obs_freq_days"))
    max_gap = _num(row.get("max_gap_days"))
    mdd_bp = _mdd_bp(_num(row.get("mdd_dec")))
    annual = _num(row.get("annual_dec"))
    downside_bp = _downside_bp(annual, _num(row.get("raw_sortino")), mar) if name == "sortino" else None
    reasons = _reasons(row)
    out: dict[str, Any] = {
        "value": value, "raw": raw, "cap": cap, "cap_hit": hit,
        "mdd_bp": None if mdd_bp is None else round(mdd_bp, 2),
        "downside_bp": None if downside_bp is None else round(downside_bp, 2),
        "period_days": period_days, "n_obs": n_obs,
    }
    if value is None:
        out.update(state="undefined", reliability="undefined",
                   text="不可估计", note=_undefined_note(reasons))
        return out
    # 截断状态优先：cap_hit 来自存储时的严格大于判断，不能靠"等于 cap"反推。
    if hit and raw is not None and raw > 0:
        out["state"] = "capped_upper"
    elif hit and raw is not None and raw < 0:
        out["state"] = "capped_lower"
    else:
        out["state"] = "observed"
    reliability, note = _reliability(name, row, period_days, n_obs, freq, max_gap,
                                     mdd_bp, downside_bp, reasons)
    out["reliability"] = reliability
    out["note"] = note
    out["text"] = _text(out["state"], value, cap)
    return out


def _reliability(name: str, row: Mapping[str, Any], period_days: int, n_obs: int,
                 freq: float | None, max_gap: float | None, mdd_bp: float | None,
                 downside_bp: float | None, reasons: list[str]) -> tuple[str, str]:
    if row.get("risk_estimable") == 0:
        reason = row.get("risk_estimable_reason") or "insufficient_observations"
        return "insufficient_evidence", "样本不足：%s" % reason
    if period_days and period_days <= SHORT_SPAN_DAYS:
        return "short_span", "%d 天窗口的年化风险不是年度估计" % period_days
    if freq is not None and freq > LOW_FREQ_DAYS:
        return "low_frequency", "观测间隔中位 %.1f 天，比率对采样时点敏感" % freq
    if name == "calmar" and mdd_bp is not None and mdd_bp < COARSE_MDD_BP:
        return "coarse_denominator", "最大回撤仅 %.1fbp，接近四位净值报价精度" % mdd_bp
    if name == "sortino" and downside_bp is not None and downside_bp < COARSE_DOWNSIDE_BP:
        return "coarse_denominator", "年化下行偏差仅 %.0fbp，接近报价噪声" % downside_bp
    if n_obs and n_obs < 60:
        return "insufficient_evidence", "有效观测仅 %d 个" % n_obs
    if max_gap is not None and max_gap > 30:
        return "low_frequency", "最大观测间隔 %d 天" % int(max_gap)
    if reasons:
        return "ok", "定义完整；未使用原因：%s" % "、".join(reasons)
    return "ok", ""


def _text(state: str, value: float, cap: float) -> str:
    if state == "capped_upper":
        return "≥%.0f（评分截断）" % cap
    if state == "capped_lower":
        return "≤-%.0f（评分截断）" % cap
    return "%.2f" % value


def _undefined_note(reasons: list[str]) -> str:
    mapping = {
        "zero_drawdown": "窗口内最大回撤为 0，Calmar 无定义",
        "zero_downside": "没有低于目标收益的观测，Sortino 无定义",
        "zero_volatility": "波动为 0，Sharpe 无定义",
        "empty_window": "窗口内没有净值",
        "non_positive_span": "窗口跨度非正",
        "sharpe_undefined": "年化收益或波动不可用",
        "sortino_undefined": "年化收益不可用",
        "calmar_undefined": "年化收益或回撤不可用",
        "insufficient_observations": "有效观测不足",
        "zero_drawdown_short": "回撤为 0",
    }
    if not reasons:
        return "没有可用定义"
    return "、".join(mapping.get(r, r) for r in reasons)


def describe_row(row: Mapping[str, Any], *, mar: float) -> dict[str, Any]:
    """一行指标的三个比率状态 + 分母证据。"""
    out = {name: assess_ratio(name, row, mar=mar) for name in RATIO_FIELDS}
    out["mdd_bp"] = _mdd_bp(_num(row.get("mdd_dec")))
    if out["mdd_bp"] is not None:
        out["mdd_bp"] = round(out["mdd_bp"], 2)
    out["n_obs"] = int(row.get("n_obs") or 0)
    out["period_days"] = int(row.get("period_days") or 0)
    out["risk_estimable"] = row.get("risk_estimable")
    out["risk_estimable_reason"] = row.get("risk_estimable_reason")
    return out

# ── API 行适配 ────────────────────────────────────────────────
# 榜单/对比/详情三处的列别名不同（mdd_1y / mdd_dec、calmar / calmar_dec），
# 这里集中做一次映射，避免每个接口各自拼装时漏字段。
_ALIASES = {
    "n_obs": ("n_obs", "n_obs_1y"),
    "mdd_dec": ("mdd_dec", "mdd_1y"),
    "annual_dec": ("annual_dec", "annual_1y"),
    "obs_freq_days": ("obs_freq_days",),
    "max_gap_days": ("max_gap_days",),
    "risk_estimable": ("risk_estimable",),
    "risk_estimable_reason": ("risk_estimable_reason",),
    "raw_sharpe": ("raw_sharpe", "raw_sharpe_1y"),
    "sharpe": ("sharpe", "sharpe_1y"),
    "sharpe_cap_hit": ("sharpe_cap_hit",),
    "raw_sortino": ("raw_sortino",),
    "sortino": ("sortino",),
    "sortino_cap_hit": ("sortino_cap_hit",),
    "raw_calmar": ("raw_calmar",),
    "calmar_dec": ("calmar_dec", "calmar"),
    "calmar_cap_hit": ("calmar_cap_hit",),
    "undefined_reasons_json": ("undefined_reasons_json",),
}


def normalize_row(item: Mapping[str, Any], *, period_days: int = 365) -> dict[str, Any]:
    """把任意接口的行（列别名不同）规整成 assess_ratio 认识的形状。"""
    out: dict[str, Any] = {"period_days": int(item.get("period_days") or period_days)}
    for target, names in _ALIASES.items():
        for name in names:
            if name in item:
                out[target] = item[name]
                break
    return out


def view(item: Mapping[str, Any], *, mar: float, period_days: int = 365) -> dict[str, Any]:
    """接口行 → 三比率状态。period_days 只在行里没有该字段时用作兜底。"""
    return describe_row(normalize_row(item, period_days=period_days), mar=mar)
