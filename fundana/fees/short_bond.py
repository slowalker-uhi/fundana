"""短债基金风险特征研究（F-124，D-121）。

背景
----
生产 short_bond 风格 1,053 只，可算 365 天 Sortino 的 925 只，其中 918 只满足
n_obs>=180；这 918 只里 577 只（62.85%）触到契约封顶 10.0。封顶不是数据错误——
短债的下行波动极小，Sortino 分子/分母比天然极大——但一旦 62.9% 的样本都等于 10.0，
"用 10.0 当入选阈值"就不再是筛选，而是抽签：生产 batch daily-2026-12-11-v11 的
sortino_min enter=10.0 / exit=9.9 正好压在封顶值上。

本模块只做**分析**与**报告数据结构**：
- 不改指标公式（封顶仍是 CAPS["sortino"]=10.0，契约 fundana-risk-2026.12.2 不动）；
- 不改筛选阈值；
- 输出"封顶比例 / 封顶前后的信息量 / 分桶后是否恢复区分度 / 字段可得性"，
  让上层决定是分区、改用 raw_sortino，还是把短债移出统一阈值体系。

字段可得性（生产实测）
- beta_duration：fund_style.evidence_json，可得（短债 909/918）
- duration_bucket：同上，字符串标签
- asset_scale_billion：fund_profile，可得
- 信用暴露：fund_holding_bond 只有前五大持仓（holding_credit_pct），partial
- 杠杆：schema 无字段 → unavailable（不得用持仓占比反推）
"""
from __future__ import annotations

import json
import sqlite3

from dataclasses import dataclass, field
from typing import Any, Callable, Iterable, Sequence

from fundana.metrics.contract import CAPS

SORTINO_CAP = float(CAPS["sortino"])
STYLE_SHORT_BOND = "bond_short"
PERIOD_DAYS = 365
MIN_OBS_DEFAULT = 180

SATURATED = "saturated"
MIXED = "mixed"
DISCRIMINATING = "discriminating"

CAP_SHARE_SATURATED = 0.5
CAP_SHARE_MIXED = 0.2

QUANTILES: tuple[float, ...] = (0.01, 0.05, 0.10, 0.25, 0.50, 0.75, 0.90, 0.95, 0.99)

DURATION_BUCKETS: tuple[tuple[float, float | None, str], ...] = (
    (0.0, 0.3, "0-0.3"),
    (0.3, 0.6, "0.3-0.6"),
    (0.6, 1.0, "0.6-1.0"),
    (1.0, None, ">=1.0"),
)
SCALE_BUCKETS: tuple[tuple[float, float | None, str], ...] = (
    (0.0, 2.0, "<2亿"),
    (2.0, 10.0, "2-10亿"),
    (10.0, 50.0, "10-50亿"),
    (50.0, None, ">=50亿"),
)


@dataclass(frozen=True)
class Sample:
    fcode: str
    sortino: float | None
    raw_sortino: float | None
    cap_hit: bool
    n_obs: int | None
    annual_dec: float | None = None   # 年化收益（小数），fund_metric.annual_dec
    mdd_dec: float | None = None
    beta_duration: float | None = None
    duration_bucket: str | None = None
    asset_scale_billion: float | None = None
    credit_pct: float | None = None
    rate_pct: float | None = None

    @property
    def capped(self) -> bool:
        if self.cap_hit:
            return True
        return self.sortino is not None and self.sortino >= SORTINO_CAP


def quantile(values: Sequence[float], q: float) -> float | None:
    """线性插值分位（与审计脚本同一口径，便于与历史数字对齐）。"""
    xs = sorted(float(v) for v in values)
    if not xs:
        return None
    if len(xs) == 1:
        return xs[0]
    pos = (len(xs) - 1) * q
    lo = int(pos)
    frac = pos - lo
    hi = min(lo + 1, len(xs) - 1)
    return xs[lo] + (xs[hi] - xs[lo]) * frac


def quantiles(values: Sequence[float]) -> dict[str, float | None]:
    out: dict[str, float | None] = {}
    for q in QUANTILES:
        value = quantile(values, q)
        out["p%g" % (q * 100)] = None if value is None else round(value, 4)
    return out


def _bucket_label(value: float | None, spec: Sequence[tuple[float, float | None, str]]) -> str:
    if value is None:
        return "unknown"
    for lo, hi, label in spec:
        if value >= lo and (hi is None or value < hi):
            return label
    return "unknown"


def _cap_stats(samples: Sequence[Sample]) -> dict[str, Any]:
    scored = [s for s in samples if s.sortino is not None]
    capped = [s for s in scored if s.capped]
    uncapped = [s for s in scored if not s.capped]
    share = len(capped) / len(scored) if scored else 0.0
    if share >= CAP_SHARE_SATURATED:
        saturation = SATURATED
    elif share >= CAP_SHARE_MIXED:
        saturation = MIXED
    else:
        saturation = DISCRIMINATING
    raw_capped = [s.raw_sortino for s in capped if s.raw_sortino is not None]
    raw_uncapped = [s.raw_sortino for s in uncapped if s.raw_sortino is not None]
    return {
        "n": len(scored),
        "capped": len(capped),
        "cap_pct": round(share * 100.0, 2),
        "cap": SORTINO_CAP,
        "saturation": saturation,
        "display_quantiles": quantiles([s.sortino for s in scored]),
        "raw_quantiles": quantiles([s.raw_sortino for s in scored if s.raw_sortino is not None]),
        "capped_raw_quantiles": quantiles(raw_capped),
        "uncapped_raw_quantiles": quantiles(raw_uncapped),
        "uncapped_display_max": round(max((s.sortino for s in uncapped), default=0.0), 4)
        if uncapped else None,
        "cap_collapses_information": bool(
            raw_capped and raw_uncapped and quantile(raw_capped, 0.5) is not None
            and quantile(raw_capped, 0.5) > (max(s.sortino for s in uncapped) if uncapped else 0.0)
        ),
    }


def _bucket_report(samples: Sequence[Sample],
                   keyfunc: Callable[[Sample], str]) -> dict[str, Any]:
    groups: dict[str, list[Sample]] = {}
    for sample in samples:
        groups.setdefault(keyfunc(sample), []).append(sample)
    out: dict[str, Any] = {}
    for label in sorted(groups):
        members = groups[label]
        scored = [s for s in members if s.sortino is not None]
        capped = [s for s in scored if s.capped]
        out[label] = {
            "n": len(members),
            "scored": len(scored),
            "capped": len(capped),
            "cap_pct": round(len(capped) / len(scored) * 100.0, 2) if scored else None,
            "display_median": quantiles([s.sortino for s in scored]).get("p50") if scored else None,
            "raw_median": quantiles([s.raw_sortino for s in scored
                                     if s.raw_sortino is not None]).get("p50"),
        }
    return out


def partition_verdict(by_bucket: dict[str, Any]) -> dict[str, Any]:
    """分桶是否恢复区分度：看每个桶的封顶比例与展示中位数是否仍然压顶。"""
    usable = [v for k, v in by_bucket.items() if k != "unknown" and v["scored"]]
    if not usable:
        return {"verdict": "no_data", "note": "分桶后无可用样本"}
    shares = [v["cap_pct"] for v in usable if v["cap_pct"] is not None]
    medians = [v["display_median"] for v in usable if v["display_median"] is not None]
    all_at_cap = all(m is not None and m >= SORTINO_CAP - 1e-9 for m in medians)
    if all_at_cap and min(shares) >= CAP_SHARE_SATURATED * 100:
        verdict = "cap_saturates_every_bucket"
        note = "每个桶的展示中位数都等于封顶值，分桶不能恢复区分度"
    elif min(shares) >= CAP_SHARE_SATURATED * 100:
        verdict = "every_bucket_saturated"
        note = "每个桶封顶比例都过半，统一阈值仍接近抽签"
    elif max(shares) - min(shares) <= 20.0:
        verdict = "partition_flat"
        note = "桶间封顶比例差 <=20pp，分桶收益有限"
    else:
        verdict = "partition_differs"
        note = "桶间封顶比例差异明显，可考虑分区阈值"
    return {"verdict": verdict, "note": note,
            "min_cap_pct": round(min(shares), 2), "max_cap_pct": round(max(shares), 2),
            "all_bucket_medians_at_cap": all_at_cap}


def _evidence(row: sqlite3.Row) -> dict[str, Any]:
    raw = row["evidence_json"] if "evidence_json" in row.keys() else None
    if not raw:
        return {}
    try:
        data = json.loads(raw)
    except (TypeError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _sample_from_row(row: sqlite3.Row) -> Sample:
    ev = _evidence(row)
    beta = ev.get("beta_duration")
    try:
        beta_duration = float(beta) if beta is not None else None
    except (TypeError, ValueError):
        beta_duration = None
    credit = ev.get("holding_credit_pct")
    rate = ev.get("holding_rate_pct")
    return Sample(
        fcode=str(row["fcode"]),
        sortino=float(row["sortino"]) if row["sortino"] is not None else None,
        raw_sortino=float(row["raw_sortino"]) if row["raw_sortino"] is not None else None,
        cap_hit=bool(row["sortino_cap_hit"]) if row["sortino_cap_hit"] is not None else False,
        n_obs=int(row["n_obs"]) if row["n_obs"] is not None else None,
        annual_dec=float(row["annual_dec"]) if row["annual_dec"] is not None else None,
        mdd_dec=float(row["mdd_dec"]) if row["mdd_dec"] is not None else None,
        beta_duration=beta_duration,
        duration_bucket=str(ev.get("duration_bucket")) if ev.get("duration_bucket") else None,
        asset_scale_billion=float(row["asset_scale_billion"])
        if row["asset_scale_billion"] is not None else None,
        credit_pct=float(credit) if isinstance(credit, (int, float)) else None,
        rate_pct=float(rate) if isinstance(rate, (int, float)) else None,
    )


_SAMPLE_SQL = """
SELECT m.fcode, m.sortino, m.raw_sortino, m.sortino_cap_hit, m.n_obs,
       m.annual_dec, m.mdd_dec, s.evidence_json, p.asset_scale_billion
  FROM fund_metric m
  JOIN fund_style s ON s.fcode = m.fcode AND s.style_code = ?
  LEFT JOIN fund_profile p ON p.fcode = m.fcode
 WHERE m.period_days = ?
   AND m.computed_at = (SELECT MAX(x.computed_at) FROM fund_metric x
                         WHERE x.fcode = m.fcode AND x.period_days = m.period_days
                           AND x.formula_contract = m.formula_contract)
"""


def load_samples(conn: sqlite3.Connection, *, style: str = STYLE_SHORT_BOND,
                 period_days: int = PERIOD_DAYS,
                 min_obs: int = MIN_OBS_DEFAULT) -> list[Sample]:
    """读出样本；只看 sortino 非空且 n_obs 达标的观测。"""
    try:
        rows = list(conn.execute(_SAMPLE_SQL, (style, period_days)))
    except sqlite3.OperationalError:
        return []
    samples = []
    for row in rows:
        sample = _sample_from_row(row)
        if sample.sortino is None:
            continue
        if min_obs and (sample.n_obs is None or sample.n_obs < min_obs):
            continue
        samples.append(sample)
    return samples


def analyze(conn: sqlite3.Connection, *, style: str = STYLE_SHORT_BOND,
            period_days: int = PERIOD_DAYS,
            min_obs: int = MIN_OBS_DEFAULT) -> dict[str, Any]:
    """短债风险特征报告（只读）。"""
    samples = load_samples(conn, style=style, period_days=period_days, min_obs=min_obs)
    if not samples:
        return {"style": style, "sample": {"n": 0}, "notes": ["no_samples"]}

    by_duration = _bucket_report(samples, lambda s: _bucket_label(s.beta_duration, DURATION_BUCKETS))
    by_scale = _bucket_report(samples, lambda s: _bucket_label(s.asset_scale_billion, SCALE_BUCKETS))
    availability = {
        "beta_duration": sum(1 for s in samples if s.beta_duration is not None),
        "duration_bucket_label": sum(1 for s in samples if s.duration_bucket),
        "asset_scale_billion": sum(1 for s in samples if s.asset_scale_billion is not None),
        "credit_exposure_pct": sum(1 for s in samples if s.credit_pct is not None),
        "rate_exposure_pct": sum(1 for s in samples if s.rate_pct is not None),
        "leverage": 0,
        "credit_scope": "top5_holdings_partial",
        "leverage_scope": "unavailable_in_schema",
    }
    return {
        "style": style,
        "sample": {"n": len(samples), "period_days": period_days, "min_obs": min_obs,
                   "sortino_cap": SORTINO_CAP},
        "cap": _cap_stats(samples),
        "by_duration": by_duration,
        "by_scale": by_scale,
        "availability": availability,
        "partition": partition_verdict(by_duration),
        "notes": [
            "封顶来自契约 CAPS['sortino']，指标公式未改动",
            "分桶只做诊断；阈值是否分区由上层决策，本模块不改 screen_threshold",
            "杠杆字段在 schema 中不存在，不得用持仓占比反推",
            "信用暴露仅前五大持仓，partial，不能当作全组合久期/信用敞口",
        ],
    }


def cap_by_style(conn: sqlite3.Connection, *, period_days: int = PERIOD_DAYS,
                 min_obs: int = MIN_OBS_DEFAULT) -> list[dict[str, Any]]:
    """跨风格封顶率对比：证明"统一阈值"只在短债上失效。"""
    sql = """
    SELECT s.style_code, COUNT(*) AS n,
           SUM(CASE WHEN m.sortino >= ? THEN 1 ELSE 0 END) AS capped
      FROM fund_metric m
      JOIN fund_style s ON s.fcode = m.fcode
     WHERE m.period_days = ?
       AND m.sortino IS NOT NULL
       AND m.n_obs >= ?
       AND m.computed_at = (SELECT MAX(x.computed_at) FROM fund_metric x
                             WHERE x.fcode = m.fcode AND x.period_days = m.period_days
                               AND x.formula_contract = m.formula_contract)
     GROUP BY s.style_code
     ORDER BY n DESC
    """
    out: list[dict[str, Any]] = []
    try:
        rows = list(conn.execute(sql, (SORTINO_CAP, period_days, min_obs)))
    except sqlite3.OperationalError:
        return out
    for row in rows:
        n = int(row["n"] or 0)
        capped = int(row["capped"] or 0)
        out.append({"style_code": str(row["style_code"]), "n": n, "capped": capped,
                    "cap_pct": round(capped / n * 100.0, 2) if n else None})
    return out


def cap_by_period(conn: sqlite3.Connection, *, style: str = STYLE_SHORT_BOND,
                  min_obs: int = MIN_OBS_DEFAULT) -> list[dict[str, Any]]:
    """同一只基金在不同窗口上的封顶率：区分"品类特征"与"窗口选择"。"""
    sql = """
    SELECT m.period_days, COUNT(*) AS n,
           SUM(CASE WHEN m.sortino >= ? THEN 1 ELSE 0 END) AS capped
      FROM fund_metric m
      JOIN fund_style s ON s.fcode = m.fcode AND s.style_code = ?
     WHERE m.sortino IS NOT NULL AND m.n_obs >= ?
       AND m.computed_at = (SELECT MAX(x.computed_at) FROM fund_metric x
                             WHERE x.fcode = m.fcode AND x.period_days = m.period_days
                               AND x.formula_contract = m.formula_contract)
     GROUP BY m.period_days ORDER BY m.period_days
    """
    out: list[dict[str, Any]] = []
    try:
        rows = list(conn.execute(sql, (SORTINO_CAP, style, min_obs)))
    except sqlite3.OperationalError:
        return out
    for row in rows:
        n = int(row["n"] or 0)
        capped = int(row["capped"] or 0)
        out.append({"period_days": int(row["period_days"]), "n": n, "capped": capped,
                    "cap_pct": round(capped / n * 100.0, 2) if n else None})
    return out
