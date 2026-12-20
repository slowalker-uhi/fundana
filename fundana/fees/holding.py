"""持有期总成本（holding-period total cost，ADR-059）。

审查结论（F8）：旧口径只用"经常性费率"（管理+托管+销售服务费），A 类与 C 类不在同一把尺子上——
A 类申购费一次性支付、持有越久摊得越薄；C 类不收申购费但每年多收销售服务费。用经常性费率比较，
A 类系统性占优（002073 A=0.40% vs 002074 C=0.80%），而用户实际付出的成本取决于**持有多久**。

口径：
    cost(h) = 经常性费率 + 申购费有效值 / (h / 365)

* 申购费有效值 = max_sub_fee_pct × 折扣系数；`has_discount` 为真时按 1 折（第三方平台通行），
  否则按挂牌价全额。缺 `has_discount` 数据按"无折扣"处理（保守，不美化）。
* 赎回费**只按真实阶梯表**取（Stage 6.11 §12.3）：找到覆盖该持有天数的档位就用该档费率，没有档位覆盖
  （含阶梯表止于 365 天、或根本没有阶梯表）一律返回 None 表示未知。旧实现把"满 1 年"当无条件免费，
  与生产数据冲突——`fund_fee_meta` 里 **753 只基金**在 365 天档位仍收赎回费（000004 在 365–729 天 0.05%）。
  赎回费**不进入筛选门槛**，
  只做展示/审计与 /cost 情景。门槛衡量持续持有成本，不把“是否持有满 1 年”这个行为变量混进质量分；
  页面必须写明赎回费另见费用页签。
* 管理费/托管费/销售服务费已在每日净值中计提，本函数只做横向比较，不再从收益里二次扣除。
"""
from __future__ import annotations

from typing import Any

DISCOUNT_FACTOR = 0.1          # 第三方平台常见 1 折
# 短持有期（30/90/180 天）用于回答"拿不久会不会被赎回费和申购费吃掉"，
# 1/3/5 年用于长期成本比较。顺序即展示顺序。
DEFAULT_HORIZONS = (30, 90, 180, 365, 1095, 1825)
# 不再假定"满一年免收"：是否免费由阶梯表本身决定（§12.3）。
# 门槛只比较持续持有成本，不把赎回费计入质量分。


def _col(row: Any, key: str) -> Any:
    """同时接受 sqlite3.Row / dict / 对象。"""
    if row is None:
        return None
    try:
        return row[key]
    except (KeyError, IndexError, TypeError):
        return getattr(row, key, None)


def redemption_rate(tiers: Any, horizon_days: int) -> float | None:
    """按真实阶梯表取赎回费率（%），不做任何"满一年免收"的假定。

    * 取 days_lo <= h < days_hi 的档；多档命中取 days_lo 最大者；
    * 没有任何档位覆盖该天数 → None（未知，不用 0 冒充免费）；阶梯表止于 365 天同样 None；
    * 没有阶梯表（tiers 为 None 或空）→ None。
    """
    if horizon_days <= 0 or tiers is None:
        return None
    best: tuple[float, float] | None = None
    for t in tiers:
        lo = _col(t, "days_lo")
        hi = _col(t, "days_hi")
        rate = _col(t, "rate_pct")
        if rate is None:
            continue
        # 定期开放/封闭期基金的档位天然没有天数上下界（如"同一开放期内赎回""持有满一个封闭期"），
        # 这类档位无法用持有天数判定 → 跳过，最终返回 None（未知），不能拿 1.5% 或 0% 冒充。
        if lo is None and hi is None:
            continue
        lo_f = float(lo or 0)
        hi_f = float(hi) if hi is not None else float("inf")
        # §12.3：与 fees.model.pick_redemption 同一档位语义（上界含）——两处口径不一致会让
        # fund_fee_meta.redemption_1y_pct 与 /cost 展示对同一基金给出不同费率。
        if lo_f <= horizon_days <= hi_f:
            if best is None or lo_f >= best[0]:
                best = (lo_f, float(rate))
    return best[1] if best else None


def holding_cost(recurring_pct: float | None, max_sub_fee_pct: float | None,
                 has_discount: bool | None, horizon_days: int,
                 discount_factor: float = DISCOUNT_FACTOR,
                 redemption_pct: float | None = None,
                 purchase_fee_pct: float | None = None) -> dict[str, Any] | None:
    """单档持有期成本。

    purchase_fee_pct 是已从真实费率阶梯取到的有效申购费率（%）；给出时直接使用，
    不再根据 has_discount 统一按 1 折估算。未给出时保留旧调用兼容口径。
    """
    if recurring_pct is None or horizon_days <= 0:
        return None
    if purchase_fee_pct is not None:
        purchase = float(purchase_fee_pct)
    else:
        sub = float(max_sub_fee_pct or 0.0)
        purchase = sub * discount_factor if has_discount else sub
    discounted = bool(has_discount) if purchase_fee_pct is None else None
    years = horizon_days / 365.0
    amortized = purchase / years
    total = float(recurring_pct) + amortized
    red_amort = None if redemption_pct is None else (float(redemption_pct) / years)
    return {
        "horizon_days": int(horizon_days),
        "recurring_pct": round(float(recurring_pct), 4),
        "purchase_effective_pct": round(purchase, 4),
        "amortized_purchase_pct": round(amortized, 4),
        "total_pct": round(total, 4),
        "discount_applied": discounted,
        "redemption_pct": None if redemption_pct is None else round(float(redemption_pct), 4),
        "redemption_amortized_pct": None if red_amort is None else round(red_amort, 4),
        "total_with_redemption_pct": None if red_amort is None else round(total + red_amort, 4),
    }


def effective_purchase_fees(conn, amount_cny: float = 10000.0) -> dict[str, dict[str, Any]]:
    """按真实费率阶梯计算每只基金在指定申购金额下的有效申购费率（%）。

    优先 purchase，其次 subscription；有 discount_pct 用折后费率，无折扣字段
    用 rate_pct 原价（绝不默认一折）；fixed_cny 按 fixed/amount 折算。
    """
    out: dict[str, dict[str, Any]] = {}
    try:
        cols = {r[1] for r in conn.execute("PRAGMA table_info(fund_fee_tier)")}
        raw_expr = "raw_label" if "raw_label" in cols else "NULL AS raw_label"
        rows = conn.execute(
            "SELECT fcode, kind, tier_no, amount_lo_cny, amount_hi_cny, rate_pct,"
            " discount_pct, fixed_cny, " + raw_expr + " FROM fund_fee_tier"
            " WHERE kind IN ('purchase','subscription') ORDER BY fcode,"
            " CASE kind WHEN 'purchase' THEN 0 ELSE 1 END, tier_no").fetchall()
    except Exception:                                        # noqa: BLE001
        return out
    best: dict[str, tuple[int, float, dict[str, Any]]] = {}
    amt = float(amount_cny)
    for r in rows:
        d = dict(r) if hasattr(r, "keys") else {
            k: r[i] for i, k in enumerate(("fcode", "kind", "tier_no", "amount_lo_cny",
                                           "amount_hi_cny", "rate_pct", "discount_pct",
                                           "fixed_cny", "raw_label"))}
        fcode = str(d.get("fcode") or "")
        lo = d.get("amount_lo_cny")
        hi = d.get("amount_hi_cny")
        lo = 0.0 if lo is None else float(lo)
        hi = float("inf") if hi is None else float(hi)
        if not (lo <= amt < hi):
            continue
        if d.get("amount_lo_cny") is None and d.get("amount_hi_cny") is None \
                and d.get("rate_pct") is None and d.get("discount_pct") is None \
                and d.get("fixed_cny") is not None:
            continue
        kind_rank = 0 if d.get("kind") == "purchase" else 1
        rate = None
        basis = None
        if d.get("discount_pct") is not None:
            rate, basis = float(d["discount_pct"]), "tier_discount_pct"
        elif d.get("rate_pct") is not None:
            rate, basis = float(d["rate_pct"]), "tier_rate_pct"
        elif d.get("fixed_cny") is not None and amt > 0:
            rate, basis = float(d["fixed_cny"]) / amt * 100.0, "tier_fixed_cny"
        if rate is None:
            continue
        cur = best.get(fcode)
        if cur is None or (kind_rank, lo) < (cur[0], cur[1]):
            best[fcode] = (kind_rank, lo, {
                "purchase_fee_pct": round(rate, 6), "basis": basis,
                "tier_no": d.get("tier_no"), "amount_cny": amt,
                "raw_label": d.get("raw_label"),
            })
    for fcode, (_kr, _lo, val) in best.items():
        out[fcode] = val
    return out


def cost_sql(fcode_expr: str, alias: str = "fp", horizon_days: int = 365,
             discount_alias: str = "fm", use_purchase_col: bool = False) -> str:
    """同口径 SQL 表达式；use_purchase_col=True 时读取快照列 purchase_fee_pct。"""
    factor = 365.0 / float(horizon_days)
    if use_purchase_col:
        return ("ROUND(%s.recurring_fee_pct + COALESCE(%s.purchase_fee_pct,"
                " %s.max_sub_fee_pct * (CASE WHEN %s.has_discount THEN %.2f ELSE 1.0 END)) * %.6f, 4)"
                % (alias, alias, alias, discount_alias, DISCOUNT_FACTOR, factor))
    return ("ROUND(%s.recurring_fee_pct + COALESCE(%s.max_sub_fee_pct, 0)"
            " * (CASE WHEN %s.has_discount THEN %.2f ELSE 1.0 END) * %.6f, 4)"
            % (alias, alias, discount_alias, DISCOUNT_FACTOR, factor))


def cost_profile(recurring_pct: float | None, max_sub_fee_pct: float | None,
                 has_discount: bool | None,
                 horizons: tuple[int, ...] = DEFAULT_HORIZONS,
                 redemption_tiers: Any = None,
                 purchase_fee_pct: float | None = None) -> dict[int, dict[str, Any]]:
    """????????purchase_fee_pct ?????????????"""
    out: dict[int, dict[str, Any]] = {}
    for h in horizons:
        red = redemption_rate(redemption_tiers, h) if redemption_tiers is not None else None
        row = holding_cost(recurring_pct, max_sub_fee_pct, has_discount, h,
                           redemption_pct=red, purchase_fee_pct=purchase_fee_pct)
        if row is not None:
            out[int(h)] = row
    return out
