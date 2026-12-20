"""费用模型：从 jjfl 阶梯事实推导情景净收益。

边界（架构书 §14）：
- 只有"同份额 + 确定 NAV + 比例费 + 无其他费用"才可能 verified；本项目一律 scenario_assumed。
- 固定费（每笔 1000 元）单独走份额扣减，不得当成 0%，也不得混入比例公式。
- 不从 NAV 再扣管理费/托管费/销售服务费：这些已在每日净值中计提。
"""
from __future__ import annotations

import datetime as _dt
import sqlite3

from dataclasses import dataclass, field
from typing import Any, Sequence

RETURN_TYPE = "fee_net_scenario_assumed"
FEE_MODEL_STATE = "scenario_assumed"
ASSUMPTIONS = [
    "按 jjfl 页面当日公布的阶梯费率计算，未考虑平台额外折扣与活动",
    "持有期按自然日、赎回费按先进先出单笔计算",
    "未计入认/申购份额确认日与赎回款到账日的资金占用",
    "管理费/托管费/销售服务费已在每日净值中计提，不重复扣除",
]


@dataclass
class Tier:
    tier_no: int
    amount_lo_cny: float | None = None
    amount_hi_cny: float | None = None
    days_lo: int | None = None
    days_hi: int | None = None
    rate_pct: float | None = None
    discount_pct: float | None = None
    fixed_cny: float | None = None
    # D-151：天数区间双 NULL ≠ "0 到 ∞"。8,929 行赎回档没有任何天数边界，
    # 旧实现把它当无限区间 + 平局取首行 → 002603/005375 持 1000 天仍按 1.5% 计费。
    band_known: bool = True


@dataclass
class Quote:
    fcode: str
    amount_cny: float
    holding_days: int
    nav_return_pct: float | None = None
    nav_return_window_days: int | None = None
    purchase: Tier | None = None
    redemption: Tier | None = None
    net_return_pct: float | None = None
    net_return_discount_pct: float | None = None
    # 报价基础收益与详情/对比共用经济收益链；附带口径与截止日，前端必须显示，
    # 不能把 365 天参考值或旧供应商增长率链冒充请求持有期的复权收益。
    nav_return_end_date: str | None = None
    nav_return_basis: str | None = None
    nav_return_evidence: str | None = None
    return_type: str = "unknown"
    fee_model_state: str = "unavailable"
    user_fit: str = "compatible_with_cost_unknown"
    assumptions: list[str] = field(default_factory=list)
    reasons: list[str] = field(default_factory=list)
    # D-151：天数区间完全未披露的赎回档数量（0 = 档位边界都可判定）
    unknown_redemption_tiers: int = 0


def _in_amount(t: Tier, amount: float) -> bool:
    lo = t.amount_lo_cny if t.amount_lo_cny is not None else 0.0
    hi = t.amount_hi_cny
    return amount >= lo and (hi is None or amount < hi)


def _in_days(t: Tier, days: int) -> bool:
    if not t.band_known:
        # 天数区间未披露：既不能判"命中"，也不能判"不命中"，由调用方记 unknown。
        return False
    lo = t.days_lo if t.days_lo is not None else 0
    hi = t.days_hi
    return days >= lo and (hi is None or days <= hi)


def pick_purchase(tiers: Sequence[Tier], amount_cny: float) -> Tier | None:
    for t in tiers:
        # 2026-12-20：没有金额边界、也没有比例费率的“固定 N 元”档无法证明适用于
        # 默认 1 万元申购（如 010053 的固定 1000 元档）；不把它当 1 万元档。
        if (t.amount_lo_cny is None and t.amount_hi_cny is None
                and t.rate_pct is None and t.discount_pct is None
                and t.fixed_cny is not None):
            continue
        if _in_amount(t, amount_cny):
            return t
    return None


def band_known_of(days_lo: int | None, days_hi: int | None) -> bool:
    """天数区间是否可判定。

    单边缺失仍可判定：(None, 6) 按披露惯例是 0-6 天，(730, None) 是 730 天以上。
    双边都缺失才说明解析没取到区间（002603 / 005375 的三个档全是 NULL），
    此时任何"命中"都是猜的。
    """
    return not (days_lo is None and days_hi is None)


def pick_redemption(tiers: Sequence[Tier], holding_days: int) -> Tier | None:
    """取覆盖该天数的档位；多档命中时取 days_lo 最大者（最具体的一档）。

    旧实现是"第一个命中"，结果依赖 tier_no 顺序：档位表若把 0–∞ 的免费档排在前面，
    365 天就会命中免费档，掩盖了 365–729 天仍收 0.05% 的真实合同条款
    （Stage 6.11 §12.3：fund_fee_meta 记 753 只 >0，逐档核对只有 540 只）。
    """
    best: Tier | None = None
    for t in tiers:
        if not _in_days(t, holding_days):
            continue
        if best is None or (t.days_lo or 0) > (best.days_lo or 0):
            best = t
    return best


def net_return_decimal(nav_return_pct: float, f_in_pct: float, f_out_pct: float, *,
                       fixed_cny: float = 0.0, amount_cny: float = 0.0) -> float:
    """外扣模型：比例费 net=(1+R)*(1-f_out)/(1+f_in)-1；固定费按份额扣减。"""
    r = nav_return_pct / 100.0
    f_out = f_out_pct / 100.0
    if fixed_cny and fixed_cny > 0:
        if amount_cny <= fixed_cny:
            raise ValueError("fixed_fee_exceeds_amount")
        # 固定申购费：先从本金扣费，剩余资金按 NAV 买入
        invested_ratio = (amount_cny - fixed_cny) / amount_cny
        return invested_ratio * (1.0 + r) * (1.0 - f_out) - 1.0
    f_in = f_in_pct / 100.0
    return (1.0 + r) * (1.0 - f_out) / (1.0 + f_in) - 1.0


def _legacy_trailing_return_pct(conn, fcode: str, days: int) -> tuple[float | None, int, str | None]:
    """旧库/最小测试桩（净值表没有 unit_nav/acc_nav）兼容路径。

    只按供应商日增长率链式复利。生产库有完整净值列，不走这里；返回口径标为
    daily_growth_pct，避免把兼容路径误当成新的单位净值事件复权口径。
    """
    try:
        rows = conn.execute(
            "SELECT nav_date, growth_pct FROM fund_nav_daily"
            " WHERE fcode=? AND growth_pct IS NOT NULL ORDER BY nav_date", (fcode,)).fetchall()
    except sqlite3.OperationalError:
        return None, 0, None
    if len(rows) < 2:
        return None, len(rows), None
    try:
        end = _dt.date.fromisoformat(str(rows[-1]["nav_date"])[:10])
        cutoff = (end - _dt.timedelta(days=int(days))).isoformat()
    except ValueError:
        return None, len(rows), None
    wealth = 1.0
    n = 0
    for r in rows:
        d = str(r["nav_date"])[:10]
        if d > cutoff and d <= end.isoformat():
            wealth *= 1.0 + float(r["growth_pct"]) / 100.0
            n += 1
    if n < 2:
        return None, n, None
    return (wealth - 1.0) * 100.0, n, end.isoformat()


def _trailing_return_pct(conn, fcode: str, days: int, formula_contract: str | None = None,
                         *, max_gap_days: int | None = None,
                         coverage_grace_days: int = 7
                         ) -> tuple[float | None, int, dict[str, Any]]:
    """按请求持有期计算报价基础收益，与详情/对比共用经济收益合同。

    生产库（fund_nav_daily 含 unit_nav/acc_nav）走 metrics.engine.load_series +
    window.build_window + totalreturn.load_events + window.resolve_returns。结果
    不跨口径回退：空窗、点数不足、缺口、未确认步骤、事件库失败都返回 None 并带
    原因，由调用方展示；只有缺列的老库/最小测试桩才走供应商增长率兼容路径。

    返回 (pct, n_returns, meta)；meta 记录截止日、口径、证据状态与失败原因。
    """
    try:
        cols = {r[1] for r in conn.execute("PRAGMA table_info(fund_nav_daily)")}
    except sqlite3.Error:
        cols = set()
    if not {"unit_nav", "acc_nav"}.issubset(cols):
        pct, n, end = _legacy_trailing_return_pct(conn, fcode, days)
        meta = {"basis": "daily_growth_pct", "evidence": "legacy_schema",
                "end_date": end, "legacy_schema": True, "reasons": []}
        if pct is None:
            meta["reasons"] = ["nav_return_window_unavailable"]
        return pct, n, meta
    if days <= 0:
        return None, 0, {"basis": None, "evidence": "invalid", "end_date": None,
                         "legacy_schema": False, "reasons": ["nav_return_window_unavailable"]}
    latest_row = conn.execute(
        "SELECT MAX(nav_date) AS d FROM fund_nav_daily WHERE fcode=? AND unit_nav IS NOT NULL",
        (fcode,)).fetchone()
    latest = latest_row["d"] if latest_row else None
    if not latest:
        return None, 0, {"basis": None, "evidence": "no_series", "end_date": None,
                         "legacy_schema": False, "reasons": ["nav_return_window_unavailable"]}
    try:
        from ..metrics import contract as contract_mod
        from ..metrics import engine as metrics_engine
        from ..metrics import totalreturn
        from ..metrics import window as window_mod
        series = metrics_engine.load_series(conn, fcode, latest)
        if not series:
            return None, 0, {"basis": None, "evidence": "no_series", "end_date": None,
                             "legacy_schema": False, "reasons": ["nav_return_window_unavailable"]}
        events: dict[str, tuple[float, float]] = {}
        event_error = None
        try:
            events = totalreturn.load_events(conn, fcode, series[0].nav_date, latest)
        except Exception as exc:                              # noqa: BLE001
            event_error = "%s: %s" % (type(exc).__name__, str(exc)[:120])
        win = window_mod.build_window(
            series, int(days), latest, int(coverage_grace_days),
            int(max_gap_days) if max_gap_days else None)
        precision = (not formula_contract
                     or formula_contract in contract_mod.PRECISION_RETURN_CONTRACTS)
        returns, basis, _proxy = window_mod.resolve_returns(
            win, win.anchor_row, events, precision=precision)
    except Exception as exc:                                  # noqa: BLE001
        return None, 0, {"basis": None, "evidence": "invalid", "end_date": latest,
                         "legacy_schema": False,
                         "reasons": ["nav_return_window_unavailable",
                                     "nav_return_error:%s" % type(exc).__name__]}
    fatal = [r for r in (win.reasons or []) if r.startswith(
        ("empty_window", "insufficient_points", "coverage_gap", "gap_exceeded"))]
    reasons: list[str] = []
    if fatal or not returns:
        reasons.append("nav_return_window_unavailable")
    if event_error:
        reasons.append("nav_return_events_unavailable")
    if int(getattr(win, "unconfirmed_steps", 0) or 0) > 0:
        reasons.append("nav_return_unconfirmed_steps:%d" % int(win.unconfirmed_steps))
    if getattr(win, "distribution_model_rejected", False):
        reasons.append("nav_return_distribution_model_rejected")
    inferred = int(getattr(win, "distribution_inferred_rows", 0) or 0)
    if inferred > 0:
        reasons.append("nav_return_distribution_inferred:%d" % inferred)
    proxy_basis = basis in ("accum_proxy", "price_return_proxy")
    if proxy_basis:
        reasons.append("nav_return_basis_proxy:%s" % basis)
    valid = bool(returns) and not fatal and not event_error and not int(
        getattr(win, "unconfirmed_steps", 0) or 0)
    end_date = (getattr(win, "return_dates", None) or [None])[-1] if valid else None
    # 只要窗口里存在未公告分红推断或模型降级，就不能标 confirmed；与详情卡
    # 的「部分口径」一致，前端/API 分开显示，不让推断值冒充公告级确认。
    partial = bool(inferred or getattr(win, "distribution_model_rejected", False))
    meta = {
        "basis": basis, "evidence": ("invalid" if not valid
                                     else "proxy" if proxy_basis
                                     else "partial" if partial else "confirmed"),
        "end_date": end_date, "legacy_schema": False, "reasons": reasons,
        "events_applied": int(getattr(win, "events_applied", 0) or 0),
        "unconfirmed_steps": int(getattr(win, "unconfirmed_steps", 0) or 0),
        "n_obs": len(returns), "event_error": event_error,
    }
    if not valid:
        return None, len(returns), meta
    wealth = 1.0
    for r in returns:
        wealth *= 1.0 + float(r)
    return (wealth - 1.0) * 100.0, len(returns), meta


def quote(conn, fcode: str, amount_cny: float, holding_days: int,
          *, user_max_drawdown: float | None = None,
          formula_contract: str | None = None,
          max_gap_days: int | None = None,
          coverage_grace_days: int = 7) -> Quote:
    q = Quote(fcode=fcode, amount_cny=float(amount_cny), holding_days=int(holding_days))
    q.assumptions = list(ASSUMPTIONS)
    sql = ("SELECT total_return_pct, mdd_dec FROM fund_metric"
           " WHERE fcode=? AND period_days=365")
    params: list = [fcode]
    if formula_contract:
        sql += " AND formula_contract=?"
        params.append(formula_contract)
    metric = conn.execute(sql + " ORDER BY computed_at DESC LIMIT 1", params).fetchone()
    period_return, period_obs, ret_meta = _trailing_return_pct(
        conn, fcode, holding_days, formula_contract,
        max_gap_days=max_gap_days, coverage_grace_days=coverage_grace_days)
    q.nav_return_basis = ret_meta.get("basis")
    q.nav_return_evidence = ret_meta.get("evidence")
    q.nav_return_end_date = ret_meta.get("end_date")
    if period_return is not None:
        q.nav_return_pct = period_return
        q.nav_return_window_days = int(holding_days)
        for reason in ret_meta.get("reasons") or []:
            if reason not in q.reasons:
                q.reasons.append(reason)
    elif ret_meta.get("legacy_schema") and metric and metric["total_return_pct"] is not None:
        # 仅旧库/最小测试桩兼容：完整净值列的生产库不再用 365 天指标替代请求窗口。
        q.nav_return_pct = float(metric["total_return_pct"])
        q.nav_return_window_days = 365
        q.nav_return_end_date = None
        q.reasons.append("nav_return_window_proxy:365d")
    else:
        for reason in ret_meta.get("reasons") or ["nav_return_window_unavailable"]:
            if reason not in q.reasons:
                q.reasons.append(reason)
    lock_days = None
    try:
        policy = conn.execute("SELECT effective_days FROM fund_holding_policy WHERE fcode=?",
                              (fcode,)).fetchone()
        if policy and policy["effective_days"]:
            lock_days = int(policy["effective_days"])
    except sqlite3.OperationalError:
        lock_days = None
    if lock_days and int(holding_days) < lock_days:
        q.reasons.append("lockup_conflict:%dd" % lock_days)

    meta = conn.execute("SELECT * FROM fund_fee_meta WHERE fcode=?", (fcode,)).fetchone()
    if not meta:
        q.reasons.append("fee_schedule_unavailable")
        if lock_days and int(holding_days) < lock_days:
            q.user_fit = "conflict_lockup"
        return q
    purchase = [Tier(**{k: r[k] for k in r.keys() if k in Tier.__dataclass_fields__})
                for r in conn.execute(
                    "SELECT * FROM fund_fee_tier WHERE fcode=? AND kind='purchase' ORDER BY tier_no",
                    (fcode,))]
    redemption = []
    for r in conn.execute(
            "SELECT * FROM fund_fee_tier WHERE fcode=? AND kind='redemption' ORDER BY tier_no",
            (fcode,)):
        t = Tier(**{k: r[k] for k in r.keys() if k in Tier.__dataclass_fields__})
        if t.band_known and not band_known_of(t.days_lo, t.days_hi):
            t.band_known = False
        redemption.append(t)
    q.unknown_redemption_tiers = sum(1 for t in redemption if not t.band_known)
    q.purchase = pick_purchase(purchase, amount_cny)
    q.redemption = pick_redemption(redemption, holding_days)
    if q.purchase is None:
        q.reasons.append("purchase_tier_not_found")
    if q.redemption is None:
        if getattr(q, "unknown_redemption_tiers", 0):
            # 有档位但天数区间没披露：这不是「没找到档」，是「无法判定」，必须与
            # 真缺档分开，否则前端会把 1.5%（最贵档）当成合同条款展示。
            q.reasons.append("redemption_band_unknown:%d" % q.unknown_redemption_tiers)
        else:
            q.reasons.append("redemption_tier_not_found")

    if q.nav_return_pct is not None and q.purchase and q.redemption:
        try:
            if q.purchase.fixed_cny:
                base = net_return_decimal(q.nav_return_pct, 0.0, q.redemption.rate_pct or 0.0,
                                          fixed_cny=q.purchase.fixed_cny, amount_cny=amount_cny)
                q.net_return_pct = base * 100.0
            elif q.purchase.rate_pct is not None:
                q.net_return_pct = net_return_decimal(
                    q.nav_return_pct, q.purchase.rate_pct, q.redemption.rate_pct or 0.0) * 100.0
            if q.purchase.discount_pct is not None and q.redemption.rate_pct is not None:
                q.net_return_discount_pct = net_return_decimal(
                    q.nav_return_pct, q.purchase.discount_pct, q.redemption.rate_pct) * 100.0
            q.return_type = RETURN_TYPE
            q.fee_model_state = FEE_MODEL_STATE
        except ValueError as exc:
            q.reasons.append(str(exc))

    buyable = conn.execute(
        "SELECT buyable_state FROM fund_buyable_daily WHERE fcode=?"
        " AND business_date=(SELECT MAX(business_date) FROM fund_buyable_daily)",
        (fcode,)).fetchone()
    state = buyable["buyable_state"] if buyable else "unknown"
    mdd = float(metric["mdd_dec"]) if metric and metric["mdd_dec"] is not None else None

    if lock_days and int(holding_days) < lock_days:
        q.user_fit = "conflict_lockup"
    elif q.purchase is None or q.redemption is None or q.net_return_pct is None:
        q.user_fit = "compatible_with_cost_unknown"
    elif user_max_drawdown is not None and mdd is not None and mdd > user_max_drawdown:
        q.user_fit = "risk_budget_conflict"
    elif state != "confirmed_yes":
        q.user_fit = "unknown_or_unavailable"
    elif q.fee_model_state == FEE_MODEL_STATE:
        q.user_fit = "compatible_under_modeled_assumptions"
    return q


def as_dict(q: Quote) -> dict[str, Any]:
    def tier(t: Tier | None) -> dict[str, Any] | None:
        if t is None:
            return None
        return {"tier_no": t.tier_no, "amount_lo_cny": t.amount_lo_cny,
                "amount_hi_cny": t.amount_hi_cny, "days_lo": t.days_lo, "days_hi": t.days_hi,
                "rate_pct": t.rate_pct, "discount_pct": t.discount_pct, "fixed_cny": t.fixed_cny,
                "band_known": bool(getattr(t, "band_known", True))}

    return {
        "fcode": q.fcode, "amount_cny": q.amount_cny, "holding_days": q.holding_days,
        "nav_return_pct": q.nav_return_pct, "nav_return_window_days": q.nav_return_window_days,
        "nav_return_end_date": q.nav_return_end_date, "nav_return_basis": q.nav_return_basis,
        "nav_return_evidence": q.nav_return_evidence,
        "purchase": tier(q.purchase),
        "redemption": tier(q.redemption), "net_return_pct": q.net_return_pct,
        "net_return_discount_pct": q.net_return_discount_pct,
        "return_type": q.return_type, "fee_model_state": q.fee_model_state,
        "user_fit": q.user_fit, "assumptions": q.assumptions, "reasons": q.reasons,
        "unknown_redemption_tiers": q.unknown_redemption_tiers,
    }