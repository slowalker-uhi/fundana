"""RATIO-02 / D-147 比率口径影子：同一母体、同一经济输入下 capped 与 raw 的差异。

**只读研究工具**：不写 screen_decision / screen_batch / publication，也不改任何阈值。
它的作用是把「换口径会不会改变分位与阈值」这件事量化成可复核的数字，供报告引用，
而不是靠"最后只剩 2 只、结果一样"来推断两种口径等价。

口径事实（必须写进报告，不能混）：

* 正式当前计算 = capped（`thresholds.RATIO_BASIS`，与原 v11 同尺度，但复用已修好的分位算法）；
* raw = 独立候选（`SCREEN_SHADOW_CONTRACTS["raw"]`），需要独立 batch_id 才不复用正式冻结阈值；
* `cap_hit` 只认存储的 `*_cap_hit` 列（RATIO-01），不从"数值等于 cap"反推。

影子对比用的母体是本轮 `screen_decision` 里出现过的基金，指标取该轮 `formula_contract`
与 `metric_as_of` 的同一份日快照；跨契约行一律不并入（D-158）。
"""
from __future__ import annotations

from typing import Any

from . import scoring, thresholds as T

METRICS = (("sharpe", "sharpe", "raw_sharpe", "sharpe_cap_hit"),
           ("sortino", "sortino", "raw_sortino", "sortino_cap_hit"),
           ("calmar", "calmar_dec", "raw_calmar", "calmar_cap_hit"))


def _num(value):
    try:
        return None if value is None else float(value)
    except (TypeError, ValueError):
        return None


def _stats(values: list[float]) -> dict[str, Any]:
    if not values:
        return {"n": 0, "min": None, "p50": None, "p90": None, "max": None, "mean": None}
    vs = sorted(values)
    return {"n": len(vs),
            "min": round(vs[0], 6),
            "p50": round(scoring.quantile(vs, 0.50), 6),
            "p90": round(scoring.quantile(vs, 0.90), 6),
            "max": round(vs[-1], 6),
            "mean": round(sum(vs) / len(vs), 6)}


def _spearman(a: list[float], b: list[float]) -> float | None:
    """秩相关（并列取平均名次）。样本 <3 或无方差时返回 None，不硬凑 0。"""
    n = len(a)
    if n < 3:
        return None

    def ranks(xs: list[float]) -> list[float]:
        order = sorted(range(n), key=lambda i: xs[i])
        out = [0.0] * n
        i = 0
        while i < n:
            j = i
            while j + 1 < n and xs[order[j + 1]] == xs[order[i]]:
                j += 1
            avg = (i + j) / 2.0 + 1.0
            for k in range(i, j + 1):
                out[order[k]] = avg
            i = j + 1
        return out

    ra, rb = ranks(a), ranks(b)
    ma, mb = sum(ra) / n, sum(rb) / n
    va = sum((v - ma) ** 2 for v in ra)
    vb = sum((v - mb) ** 2 for v in rb)
    if va == 0 or vb == 0:
        return None
    cov = sum((ra[i] - ma) * (rb[i] - mb) for i in range(n))
    return round(cov / (va ** 0.5 * vb ** 0.5), 6)


def profile(conn, run_id: str, *, period_days: int = 365) -> dict[str, Any]:
    """计算某轮筛选的比率口径差异。库结构/数据缺失时如实返回 unknown 字段。"""
    run = conn.execute("SELECT * FROM screen_run WHERE run_id=?", (run_id,)).fetchone()
    if run is None:
        raise ValueError("run_id 不存在: %s" % run_id)
    run = dict(run)
    as_of = run.get("metric_as_of") or run.get("nav_as_of")
    contract = run.get("formula_contract")
    if not as_of:
        return {"run_id": run_id, "ok": False, "reason": "no_metric_as_of"}
    rows = conn.execute(
        "SELECT d.fcode, d.style_code, d.layer_reached, d.passed,"
        " m.sharpe, m.sortino, m.calmar_dec, m.raw_sharpe, m.raw_sortino, m.raw_calmar,"
        " m.sharpe_cap_hit, m.sortino_cap_hit, m.calmar_cap_hit"
        " FROM screen_decision d JOIN fund_metric_daily m"
        "   ON m.fcode = d.fcode AND m.as_of = ? AND m.period_days = ?"
        "      AND m.formula_contract = ?"
        " WHERE d.run_id = ?", (as_of, int(period_days), contract, run_id)).fetchall()
    rows = [dict(r) for r in rows]

    by_style: dict[str, list[dict]] = {}
    for r in rows:
        by_style.setdefault(r.get("style_code") or "unknown", []).append(r)

    cap_hit = {m[0]: sum(1 for r in rows if (r.get(m[3]) or 0) == 1) for m in METRICS}
    paired_all = {m[0]: 0 for m in METRICS}
    raw_missing = {m[0]: 0 for m in METRICS}
    shifts: list[float] = []
    spearman_min = None

    out_styles: dict[str, Any] = {}
    for style, members in sorted(by_style.items()):
        per_metric: dict[str, Any] = {}
        for name, capped_col, raw_col, _hit in METRICS:
            capped = {r["fcode"]: _num(r.get(capped_col)) for r in members}
            raw = {r["fcode"]: _num(r.get(raw_col)) for r in members}
            both = [k for k in capped if capped[k] is not None and raw[k] is not None]
            for k in capped:
                if capped[k] is not None and raw[k] is None:
                    raw_missing[name] += 1
            paired_all[name] += len(both)
            pct_c = scoring.percentile_ranks({r["fcode"]: capped[r["fcode"]] for r in members},
                                             True)
            pct_r = scoring.percentile_ranks({r["fcode"]: raw[r["fcode"]] for r in members},
                                             True)
            deltas = [abs(pct_r[k] - pct_c[k]) for k in both if k in pct_c and k in pct_r]
            shifts.extend(deltas)
            sp = _spearman([capped[k] for k in both], [raw[k] for k in both])
            if sp is not None:
                spearman_min = sp if spearman_min is None else min(spearman_min, sp)
            per_metric[name] = {
                "n": len(members),
                "paired_n": len(both),
                "capped": _stats([capped[k] for k in both]),
                "raw": _stats([raw[k] for k in both]),
                "spearman": sp,
                "tie_at_max_capped": (sum(1 for k in both
                                          if capped[k] == max(v for v in capped.values()
                                                              if v is not None))
                                      if both else 0),
                "percentile_shift": (round(max(deltas), 4) if deltas else None),
                "shift_ge_0_05": sum(1 for d in deltas if d >= 0.05),
            }
        out_styles[style] = {"n": len(members), "per_metric": per_metric}

    return {
        "run_id": run_id,
        "ok": True,
        "as_of": as_of,
        "period_days": int(period_days),
        "formula_contract": contract,
        "screen_contract": run.get("screen_contract") or T.SCREEN_CONTRACT,
        "batch_id": run.get("batch_id"),
        "formal_basis": T.RATIO_BASIS,
        "shadow_basis": T.RATIO_SHADOW_BASIS,
        "shadow_contract": T.SCREEN_SHADOW_CONTRACTS.get(T.RATIO_SHADOW_BASIS),
        "decisions": len(rows),
        "styles": len(out_styles),
        "paired_n": paired_all,
        "raw_missing_n": raw_missing,
        "cap_hit": cap_hit,
        "by_style": out_styles,
        "summary": {
            "max_percentile_shift": round(max(shifts), 4) if shifts else None,
            "mean_percentile_shift": round(sum(shifts) / len(shifts), 4) if shifts else None,
            "shift_ge_0_05": sum(1 for d in shifts if d >= 0.05),
            "paired_observations": len(shifts),
            "min_spearman": spearman_min,
            "note": ("只比较分位/截断影响；不是完整影子重筛。raw 与 capped 的最终榜相同"
                     "不能证明口径等价（L8H 等后置门会掩盖前层变化）。"),
        },
    }
