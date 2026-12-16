"""多列排序：把 ?sort=a,b&order=desc,asc 解析成安全的 ORDER BY。

设计要点：
* 排序键必须在调用方给的**白名单**里，键只用于查表，永远不拼进 SQL；
* 未知键直接丢弃（不是整条拒绝），全部未知时回退 rank 升序，页面不会白屏；
* NULL 永远排最后：债基里大量指标是 NULL（历史不足），NULLS LAST 才不会把
  "没有数据"的基金顶到"最好"的位置；
* 最后一定补 rank 升序做 tiebreak，否则同分基金在多列排序下顺序不稳定，
  翻页会看到重复或漏项。
"""
from __future__ import annotations

MAX_SORT_KEYS = 3
DEFAULT_ORDER = "asc"


def parse(sort_raw: str | None, order_raw: str | None,
          allowed: dict, default_key: str = "rank") -> list[tuple[str, str]]:
    keys = [k.strip() for k in (sort_raw or "").split(",") if k.strip()]
    orders = [o.strip().lower() for o in (order_raw or "").split(",") if o.strip()]
    spec: list[tuple[str, str]] = []
    for i, key in enumerate(keys[:MAX_SORT_KEYS]):
        if key not in allowed:
            continue
        direction = orders[i] if i < len(orders) else (orders[-1] if orders else DEFAULT_ORDER)
        spec.append((key, "desc" if direction == "desc" else "asc"))
    if not spec:
        spec = [(default_key, "asc")]
    return spec


def order_sql(spec: list[tuple[str, str]], allowed: dict, tiebreak: str = "p.rank ASC") -> str:
    parts = []
    for key, direction in spec:
        if key == "rank":
            parts.append("p.rank ASC")
            continue
        parts.append("%s %s NULLS LAST" % (allowed[key], "DESC" if direction == "desc" else "ASC"))
    sql = ", ".join(parts)
    if spec[0][0] != "rank" and "p.rank ASC" not in sql:
        sql = sql + ", " + tiebreak
    return sql


def as_query(spec: list[tuple[str, str]]) -> dict:
    return {"sort": ",".join(k for k, _ in spec), "order": ",".join(d for _, d in spec)}


# 榜单排序键 → 行字段（apply_ranking_rows 之后的值，即页面真正展示的口径）。
# 必须与 server._rankings 的 SQL 白名单同步：新增排序键时两处都要登记。
ROW_SORT_FIELDS = {
    "rank": "rank", "formal_score": "formal_score", "rank_score": "rank_score",
    "long_score": "long_score", "confidence": "confidence",
    "annual_1y": "annual_1y", "sharpe": "sharpe_1y", "mdd": "mdd_1y",
    "sortino": "sortino", "calmar": "calmar", "positive": "positive",
    "flat": "flat", "non_negative": "non_negative",
    "mdd_3y": "mdd_3y", "worst90": "worst_rolling90d", "tail": "tail_completeness",
    "worst180": "worst_rolling180d_pct", "worst_day": "worst_day_pct",
    "worst_week": "worst_week_pct", "month_positive": "positive_month_ratio_pct",
    "underwater": "max_underwater_obs",
    "scale": "asset_scale_billion", "fee": "cost_1y_pct", "cost_1y": "cost_1y_pct",
    "cost_3y": "cost_3y_pct", "cost_5y": "cost_5y_pct",
    "redemption_1y": "redemption_1y_pct",
    "ret_1w": "ret_1w_pct", "ret_1m": "ret_1m_pct", "ret_3m": "ret_3m_pct",
    "ret_6m": "ret_6m_pct", "ret_1y": "ret_1y_pct",
    "annual_1w": "annual_1w_dec", "annual_1m": "annual_1m_dec",
    "annual_3m": "annual_3m_dec", "annual_6m": "annual_6m_dec",
    "annual_3y": "annual_3y", "mdd_3y_metric": "fund_mdd_3y",
    "vol_3y": "vol_3y", "sharpe_3y": "sharpe_3y",
    "annual_5y": "annual_5y", "mdd_5y_metric": "fund_mdd_5y",
    "vol_5y": "vol_5y", "sharpe_5y": "sharpe_5y",
    "share_scale": "share_scale_billion", "day_pct": "day_pct",
    "nav_date": "nav_date", "lockup_days": "lockup_days",
    "code": "fcode", "name": "name", "style": "style_code",
}


def sort_rows(rows: list[dict], spec: list[tuple[str, str]],
              fields: dict | None = None) -> list[dict]:
    """与 SQL ORDER BY 相同语义的行排序（NULLS LAST，末尾 rank 升序）。

    榜单展示的是发布快照值（apply_ranking_rows 之后），而 SQL 排序用的是实时
    fund_metric —— 先按实时值排序/分页再替换展示值，会出现“按收益降序、8.81%
    却排在第 19 行”的错序。所以排序必须在快照回放之后做。
    """
    fields = fields or ROW_SORT_FIELDS
    out = sorted(rows, key=lambda r: (r.get("rank") is None, r.get("rank") or 0))
    for key, direction in reversed(spec):
        if key == "rank":
            continue
        col = fields.get(key, key)

        def _num(r, col=col):
            v = r.get(col)
            if v is None:
                return None
            try:
                return (0, float(v))
            except (TypeError, ValueError):
                return (1, str(v))

        nonnull = [r for r in out if r.get(col) is not None]
        nulls = [r for r in out if r.get(col) is None]
        nonnull.sort(key=_num, reverse=(direction == "desc"))
        out = nonnull + nulls
    return out
