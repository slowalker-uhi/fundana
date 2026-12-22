"""只读洞察接口：全局搜索、市场概览、同类分位、回撤曲线、基金对比。

设计约束与其余 API 一致：
- 只读，不写库；所有指标查询锁定 formula_contract（否则同一只基金出多行）。
- 缺失即 None，不填 0；分位在样本 < MIN_PEERS 时返回 None（不给虚假排名）。
"""
from __future__ import annotations

import json
import math
from datetime import date, timedelta

from .. import fundtypes
from ..fees.holding import cost_profile
from ..metrics.tail import TAIL_CONTRACT, TAIL_WINDOW_DAYS
from ..metrics import totalreturn, engine as metrics_engine, window as window_mod

MIN_PEERS = 20
MAX_COMPARE = 3
COMPARE_DAYS = 1095

# 同风格分位：key -> (中文名, 是否越大越好, 单位)
PEER_METRICS = (
    ("annual_dec", "1 年年化", True, "pct"),
    ("sharpe", "夏普比率", True, "num"),
    ("calmar_dec", "卡玛比率", True, "num"),
    ("mdd_dec", "1 年最大回撤", False, "pct"),
    ("non_negative_ratio_pct", "非负日占比", True, "pctpoint"),
)


def _cost_profile(profile, redemption_tiers=None, purchase_fee_pct=None) -> dict | None:
    """持有期总成本（ADR-059）：30/90/180/365/1095/1825 六档，口径同 fees.holding。

    purchase_fee_pct 必须来自与筛选引擎相同的真实费率档（1 万元档）或明确的挂牌价；
    两者都没有时返回 None，不能用统一一折或 0 冒充可计算成本。
    redemption_tiers 来自 fund_fee_tier(kind='redemption')；缺表时短持有期赎回费记未知，
    不用 0 冒充免费，也不把赎回费混进质量分口径的 total_pct。
    """
    if not profile:
        return None
    rec = profile["recurring_fee_pct"] if "recurring_fee_pct" in profile.keys() else None
    if rec is None:
        return None
    sub = profile["max_sub_fee_pct"] if "max_sub_fee_pct" in profile.keys() else None
    disc = profile["has_discount"] if "has_discount" in profile.keys() else None
    if purchase_fee_pct is None:
        if sub is None:
            return None
        purchase_fee_pct = 0.0 if float(sub) == 0.0 else float(sub)
    prof = cost_profile(rec, sub, disc, redemption_tiers=redemption_tiers,
                        purchase_fee_pct=purchase_fee_pct)
    return {str(k): v for k, v in prof.items()} or None


def _median(values):
    vals = sorted(v for v in values if v is not None)
    if not vals:
        return None
    mid = len(vals) // 2
    if len(vals) % 2:
        return vals[mid]
    return (vals[mid - 1] + vals[mid]) / 2.0


def _mean(values):
    vals = [v for v in values if v is not None]
    return sum(vals) / len(vals) if vals else None


def search(conn, q: str, limit: int = 8) -> list[dict]:
    """按代码前缀 / 名称片段搜索，代码精确命中排最前。"""
    q = (q or "").strip()
    if not q:
        return []
    like = f"%{q}%"
    rows = conn.execute(
        "SELECT f.fcode, f.name, f.type_text, s.style_code FROM fund f"
        " LEFT JOIN fund_style s ON s.fcode=f.fcode"
        " WHERE f.fcode LIKE ? OR f.name LIKE ?"
        " ORDER BY CASE WHEN f.fcode=? THEN 0 WHEN f.fcode LIKE ? THEN 1 ELSE 2 END, f.fcode"
        " LIMIT ?", (like, like, q, f"{q}%", limit)).fetchall()
    from ..labels import label_style
    return [{"fcode": r["fcode"], "name": r["name"], "type_text": r["type_text"],
             "style_code": r["style_code"], "style_label": label_style(r["style_code"])}
            for r in rows]


def market_summary(conn, contract: str, cfg=None) -> dict:
    """全市场债基横截面：1 年期收益分布、风格中位数、可申购比例。

    2026.12.6：只统计同实际截止日、收益已确认、风险可估计、收益模型未被拒绝且
    可比性表判可比的基金（旧口径混入 453 只截止日更早的样本 + 18 只降级模型）。
    """
    clause, tparams = fundtypes.where(cfg=cfg, column="f.type_group")
    base = ("SELECT s.style_code, m.annual_dec, m.mdd_dec, m.sharpe, m.calmar_dec,"
            " m.positive_ratio_pct"
            " FROM fund_metric m JOIN fund f ON f.fcode=m.fcode"
            " LEFT JOIN fund_style s ON s.fcode=m.fcode"
            f" WHERE m.period_days=365 AND m.formula_contract=? AND {clause}")
    as_of_row = conn.execute(
        "SELECT MAX(end_date) FROM fund_metric WHERE period_days=365 AND formula_contract=?",
        (contract,)).fetchone()
    as_of = as_of_row[0] if as_of_row else None
    all_rows = conn.execute(base, (contract, *tparams)).fetchall()
    rows = all_rows
    if as_of:
        try:
            rows = conn.execute(
                base + " AND m.end_date=? AND COALESCE(m.return_evidence,'confirmed')='confirmed'"
                " AND COALESCE(m.risk_estimable,1)=1"
                " AND COALESCE(m.undefined_reasons_json,'') NOT LIKE '%distribution_model_rejected%'"
                " AND COALESCE((SELECT c.is_comparable FROM fund_metric_comparability c"
                "   WHERE c.fcode=m.fcode AND c.period_days=365"
                "   AND c.formula_contract=m.formula_contract AND c.as_of=m.end_date), 1)=1",
                (contract, *tparams, as_of)).fetchall()
        except Exception:                                     # noqa: BLE001 - 旧库无可比表
            rows = all_rows
    annual = [r["annual_dec"] for r in rows]
    known = [v for v in annual if v is not None]
    n = len(known)
    positive = sum(1 for v in known if v > 0)
    buckets = [("< -2%", -99.0, -0.02), ("-2% ~ 0", -0.02, 0.0), ("0 ~ 2%", 0.0, 0.02),
               ("2% ~ 4%", 0.02, 0.04), ("4% ~ 6%", 0.04, 0.06), ("> 6%", 0.06, 99.0)]
    dist = []
    for label, lo, hi in buckets:
        dist.append({"label": label, "count": sum(
            1 for v in annual if v is not None and lo <= v < hi)})
    by_style: dict = {}
    for r in rows:
        by_style.setdefault(r["style_code"] or "unknown", []).append(r)
    styles = []
    from ..labels import label_style
    for code, items in by_style.items():
        ann = [x["annual_dec"] for x in items]
        pos = sum(1 for v in ann if v is not None and v > 0)
        known = sum(1 for v in ann if v is not None)
        styles.append({
            "style_code": code, "style_label": label_style(code), "n": len(items),
            "annual_median": _median(ann), "annual_mean": _mean(ann),
            "positive_share": (pos / known) if known else None,
            "mdd_median": _median([x["mdd_dec"] for x in items]),
            "sharpe_median": _median([x["sharpe"] for x in items]),
        })
    styles.sort(key=lambda s: (s["annual_median"] is None, -(s["annual_median"] or 0)))
    buyable = dict(conn.execute(
        "SELECT buyable_state, COUNT(*) AS c FROM fund_buyable_daily"
        " WHERE business_date=(SELECT MAX(business_date) FROM fund_buyable_daily)"
        " GROUP BY 1").fetchall())
    return {
        "n_metric": n,
        "annual_median": _median(annual),
        "annual_mean": _mean(annual),
        "annual_p25": _quantile(annual, 0.25),
        "annual_p75": _quantile(annual, 0.75),
        "positive_share": (positive / n) if n else None,
        "mdd_median": _median([r["mdd_dec"] for r in rows]),
        "sharpe_median": _median([r["sharpe"] for r in rows]),
        "distribution": dist,
        "styles": styles,
        "buyable": buyable,
        "as_of": as_of,
        "excluded": max(0, len(all_rows) - len(rows)),
        "unfiltered": len(all_rows),
    }


def _quantile(values, q: float):
    vals = sorted(v for v in values if v is not None)
    if not vals:
        return None
    idx = max(0, min(len(vals) - 1, int(round((len(vals) - 1) * q))))
    return vals[idx]


def peer_rank(conn, fcode: str, contract: str) -> dict:
    """同风格分位：返回每项指标“好于同风格多少比例”，样本不足不给分位。"""
    style = conn.execute("SELECT style_code FROM fund_style WHERE fcode=?", (fcode,)).fetchone()
    style_code = style["style_code"] if style else None
    mine = conn.execute(
        "SELECT end_date, annual_dec, sharpe, raw_sharpe, calmar_dec, raw_calmar,"
        " mdd_dec, non_negative_ratio_pct"
        " FROM fund_metric WHERE fcode=? AND period_days=365 AND formula_contract=?",
        (fcode, contract)).fetchone()
    if not mine or not style_code or not mine["end_date"]:
        return {"style_code": style_code, "n_peers": 0, "items": [], "as_of": None}
    # 同一横截面：同风格、同契约、同指标截止日、已确认收益且风险可估计；
    # 不能把 12-11 的旧值塞进 12-15 的分位母体。比率分位用未截断 raw_*。
    cutoff = mine["end_date"]
    sql_peers = (
        "SELECT m.annual_dec, COALESCE(m.raw_sharpe, m.sharpe) AS sharpe,"
        " COALESCE(m.raw_calmar, m.calmar_dec) AS calmar_dec, m.mdd_dec,"
        " m.non_negative_ratio_pct"
        " FROM fund_metric m JOIN fund_style s ON s.fcode=m.fcode"
        " JOIN fund ON fund.fcode=m.fcode AND fund.fund_status='active'"
        " WHERE s.style_code=? AND m.period_days=365 AND m.formula_contract=?"
        " AND m.end_date=? AND COALESCE(m.return_evidence,'confirmed')='confirmed'"
        " AND COALESCE(m.risk_estimable,1)=1")
    # 2026.12.6：分位母体排除收益模型被拒（降级）与可比性表判不可比的样本。
    # 旧口径让 18 只降级 + 120 只不可比样本留在同风格母体里。
    excluded = 0
    try:
        all_peers = conn.execute(sql_peers, (style_code, contract, cutoff)).fetchall()
        peers = conn.execute(
            sql_peers
            + " AND COALESCE(m.undefined_reasons_json,'') NOT LIKE '%distribution_model_rejected%'"
              " AND COALESCE((SELECT c.is_comparable FROM fund_metric_comparability c"
              "   WHERE c.fcode=m.fcode AND c.period_days=365"
              "   AND c.formula_contract=m.formula_contract AND c.as_of=m.end_date), 1)=1",
            (style_code, contract, cutoff)).fetchall()
        excluded = max(0, len(all_peers) - len(peers))
    except Exception:                                         # noqa: BLE001 - 旧库无新列/表
        peers = conn.execute(sql_peers, (style_code, contract, cutoff)).fetchall()
        excluded = 0
    items = []
    mine_vals = {
        "annual_dec": mine["annual_dec"],
        "sharpe": mine["raw_sharpe"] if mine["raw_sharpe"] is not None else mine["sharpe"],
        "calmar_dec": (mine["raw_calmar"] if mine["raw_calmar"] is not None
                       else mine["calmar_dec"]),
        "mdd_dec": mine["mdd_dec"],
        "non_negative_ratio_pct": mine["non_negative_ratio_pct"],
    }
    for key, label, higher_better, unit in PEER_METRICS:
        value = mine_vals.get(key)
        vals = [r[key] for r in peers if r[key] is not None]
        pct = None
        if value is not None and len(vals) >= MIN_PEERS:
            if higher_better:
                better = sum(1 for v in vals if v < value)
            else:
                better = sum(1 for v in vals if v > value)
            pct = better / len(vals)
        items.append({"key": key, "label": label, "value": value, "percentile": pct,
                      "higher_better": higher_better, "unit": unit, "n": len(vals)})
    return {"style_code": style_code, "n_peers": len(peers), "items": items,
            "as_of": cutoff, "basis": "raw_ratios_same_end_date_comparable",
            "excluded": excluded}


ECON_FATAL_PREFIXES = ("empty_window", "insufficient_points", "coverage_gap", "gap_exceeded")
ECON_MAX_PATH_POINTS = 260


def _fatal_reasons(win) -> list[str]:
    out = []
    for r in (getattr(win, "reasons", None) or []):
        if r == "no_observations" or r.startswith(ECON_FATAL_PREFIXES):
            out.append(r)
    return out


def _thin_path(points: list[dict], max_n: int = ECON_MAX_PATH_POINTS) -> list[dict]:
    """真实日期路径抽样：保留端点与全局极值点，避免等步长丢峰谷。"""
    if len(points) <= max_n:
        return list(points)
    vals = [float(p["dd_pct"] if p.get("value") is None and p.get("dd_pct") is not None
                  else (p.get("value") if p.get("value") is not None else 0.0))
            for p in points]
    hi = max(range(len(vals)), key=lambda i: vals[i])
    lo = min(range(len(vals)), key=lambda i: vals[i])
    keep = {0, len(points) - 1, hi, lo}
    # 2026.12.6：真实净值缺口（missing_trade_days>0）及其前一点必须保留，抽稀不能把缺口抹掉
    # （三年图抽稀后 11-18 的缺口标记消失，与一年图不一致）。
    for i, p in enumerate(points):
        if p.get("missing_trade_days"):
            keep.add(i)
            if i > 0:
                keep.add(i - 1)
    slots = max_n - len(keep)
    if slots <= 0:
        return [points[i] for i in sorted(keep) if 0 <= i < len(points)]
    step = (len(points) - 1) / float(slots)
    for k in range(1, slots + 1):
        keep.add(int(round(k * step)))
    return [points[i] for i in sorted(keep) if 0 <= i < len(points)]


def _economic_series(conn, cfg, fcode: str, as_of: str, days: int,
                     *, precision: bool = False) -> dict | None:
    """与生产 metrics_engine 同一输入/窗口/事件/收益还原链，返回可画财富路径的序列。

    不再吞掉事件加载失败、不再回退到未对齐的窗口：失败信息随结果带回，由
    `_econ_payload` 判为不可用（valid=False），对比页不展示数字。
    """
    series = metrics_engine.load_series(conn, fcode, as_of)
    if not series:
        return None
    event_meta: dict = {}
    events: dict = {}
    events_error = None
    try:
        events = totalreturn.load_events(conn, fcode, series[0].nav_date, as_of, meta=event_meta)
    except Exception as exc:              # noqa: BLE001 —— 事件库故障 = 证据不可用，不是空事件
        events = {}
        events_error = "%s: %s" % (type(exc).__name__, str(exc)[:160])
    grace = int(cfg.get("risk", "coverage_grace_days", default=7)) if cfg else 7
    gap_cap = int(cfg.get("risk", "max_gap_days", default=0) or 0) if cfg else 0
    win = window_mod.build_window(series, int(days), as_of, grace, gap_cap or None)
    returns, basis, proxy = window_mod.resolve_returns(
        win, win.anchor_row, events, precision=precision)
    return {"win": win, "returns": returns, "basis": basis, "proxy_rows": proxy,
            "events_error": events_error, "event_meta": event_meta,
            "distribution_inferred_rows": int(getattr(win, "distribution_inferred_rows", 0) or 0),
            "distribution_model_rejected": bool(getattr(win, "distribution_model_rejected", False))}


def _path_start(s: dict | None) -> str | None:
    if not s or not s.get("win"):
        return None
    win = s["win"]
    if getattr(win, "base_date", None):
        return win.base_date
    if getattr(win, "anchor_date", None):
        return win.anchor_date
    rows = getattr(win, "rows", None) or []
    return rows[0].nav_date if rows else None


def _missing_trade_days(a: str, b: str) -> int:
    """(a,b) 之间按交易所日历仍是交易日、却没有观测的天数；长假不算缺口。"""
    from .. import cn_calendar
    try:
        d0 = date.fromisoformat(a) + timedelta(days=1)
        d1 = date.fromisoformat(b)
    except (TypeError, ValueError):
        return 0
    n = 0
    while d0 < d1:
        if cn_calendar.trading_day_state(d0) == cn_calendar.TRADING:
            n += 1
        d0 += timedelta(days=1)
    return n


def _econ_payload(s: dict | None, *, start: str | None, end: str | None,
                  common_days: int | None, days: int) -> dict | None:
    """把一条经济收益还原结果变成可披露的对比载荷。

    与 engine.compute_fund 同一有效性契约：empty_window / insufficient_points /
    coverage_gap / gap_exceeded / unconfirmed_steps 任一命中即不出数字；事件库
    加载失败同样不出数字。quality=primary 只代表收益口径本身，不等于已验证。
    """
    if s is None:
        return None
    win = s["win"]
    returns = list(s.get("returns") or [])
    fatal = _fatal_reasons(win)
    unconfirmed = int(getattr(win, "unconfirmed_steps", 0) or 0)
    events_error = s.get("events_error")
    reasons = list(getattr(win, "reasons", None) or [])
    if unconfirmed and ("unconfirmed_steps:%d" % unconfirmed) not in reasons:
        reasons.append("unconfirmed_steps:%d" % unconfirmed)
    dates = list(getattr(win, "return_dates", None) or [])
    dates_ok = len(dates) == len(returns)
    valid = bool(returns) and not fatal and not unconfirmed and not events_error and dates_ok
    basis_key = s.get("basis") or "none"
    proxy_basis = basis_key in ("accum_proxy", "price_return_proxy")
    warnings = []
    if proxy_basis:
        warnings.append("proxy_basis")
    if events_error:
        warnings.append("events_unavailable")
    if not dates_ok:
        warnings.append("return_dates_mismatch")
    for k, v in (s.get("event_meta") or {}).items():
        if v:
            warnings.append("%s:%s" % (k, v))
    if getattr(win, "dropped_obs", 0):
        warnings.append("dropped_obs:%d" % win.dropped_obs)
    if getattr(win, "reconstructed_rows", 0):
        warnings.append("reconstructed_rows:%d" % win.reconstructed_rows)
    if s.get("distribution_inferred_rows"):
        warnings.append("distribution_inferred_rows:%d" % s["distribution_inferred_rows"])
    if s.get("distribution_model_rejected") or getattr(win, "distribution_model_rejected", False):
        warnings.append("distribution_model_rejected")
    if getattr(win, "split_unproven", 0):
        warnings.append("split_unproven:%d" % win.split_unproven)
    for r in reasons:
        if r not in warnings:
            warnings.append(r)
    return_evidence = ("none" if (not returns or fatal)
                       else "unconfirmed" if unconfirmed else "confirmed")
    span = getattr(win, "return_span_days", None) or getattr(win, "span_days", None) or 0
    base_date = None
    if valid:
        # 与 resolve_returns 的 base_date 对齐（缺失时退回 anchor / 首行）
        if getattr(win, "base_date", None):
            base_date = win.base_date
        elif getattr(win, "anchor_date", None):
            base_date = win.anchor_date
        else:
            rows = getattr(win, "rows", None) or []
            base_date = rows[0].nav_date if rows else None
    payload = {
        "valid": valid,
        "verified": valid and not proxy_basis,
        "return_evidence": return_evidence,
        "events_available": events_error is None,
        "start": base_date if valid else None,
        "end": dates[-1] if (valid and dates) else None,
        "span_days": span if valid else None,
        "total_return_pct": None,
        "cagr_pct": None,
        "mdd_pct": None,
        "max_dd_peak_date": None,
        "max_dd_trough_date": None,
        "current_dd_pct": None,
        "n_obs": len(returns),
        "basis": {basis_key: len(returns)},
        "basis_key": basis_key,
        "basis_quality": window_mod.basis_quality(basis_key),
        "quality": "invalid",
        "events_seen": int(getattr(win, "events_applied", 0) or 0),
        "events_applied": int(getattr(win, "events_applied", 0) or 0),
        "event_rows": int(getattr(win, "event_returns", 0) or 0),
        "events_orphan": int(getattr(win, "events_orphan", 0) or 0),
        "dropped": int(getattr(win, "dropped_obs", 0) or 0),
        "unconfirmed_steps": unconfirmed,
        "fatal_reasons": fatal,
        "reasons": reasons,
        "window_reasons": reasons,
        "warnings": warnings,
        "events_error": events_error,
        "quality_note": ("收益口径：" + str(basis_key)),
        "aligned_start": start,
        "aligned_end": end,
        "aligned_days": common_days,
        "requested_days": days,
        "window": {
            "requested_days": days,
            "aligned_start": start,
            "aligned_end": end,
            "aligned_days": common_days,
            "start": getattr(win, "start_date", None),
            "end": getattr(win, "end_date", None),
            "anchor_date": getattr(win, "anchor_date", None),
            "base_date": getattr(win, "base_date", None),
            "span_days": getattr(win, "span_days", None),
            "return_span_days": getattr(win, "return_span_days", None),
            "n_rows": int(getattr(win, "n", 0) or 0),
            "n_returns": len(returns),
        },
        "points": [],
    }
    if fatal:
        payload["quality"] = "invalid"
        return payload
    if not valid:
        payload["quality"] = "invalid" if (not returns or not dates_ok or events_error) else "partial"
        return payload
    wealth, peak = 1.0, 1.0
    peak_date = base_date
    max_dd = 0.0
    max_dd_peak = None
    max_dd_trough = None
    points = [{"date": base_date, "value": 100.0, "dd_pct": 0.0,
               "missing_trade_days": 0}]
    _prev_date = base_date
    for d, r in zip(dates, returns):
        wealth *= (1.0 + r)
        if wealth > peak:
            peak = wealth
            peak_date = d
        dd = wealth / peak - 1.0
        if dd < max_dd:
            max_dd = dd
            max_dd_peak = peak_date
            max_dd_trough = d
        points.append({"date": d, "value": round(wealth * 100.0, 4),
                       "dd_pct": round(dd * 100.0, 4),
                       "missing_trade_days": _missing_trade_days(_prev_date, d)})
        _prev_date = d
    total = (wealth - 1.0) * 100.0
    cagr = ((wealth ** (365.25 / span) - 1.0) * 100.0) if span and span > 0 and wealth > 0 else None
    degraded = bool(proxy_basis or getattr(win, "dropped_obs", 0)
                    or getattr(win, "reconstructed_rows", 0)
                    or getattr(win, "split_unproven", 0)
                    or s.get("distribution_inferred_rows")
                    or s.get("distribution_model_rejected")
                    or getattr(win, "distribution_model_rejected", False)
                    or reasons or basis_key not in ("daily_growth_pct", "unit_nav_total_return"))
    payload.update({
        "total_return_pct": round(total, 4),
        "cagr_pct": round(cagr, 4) if cagr is not None else None,
        "mdd_pct": round(max_dd * 100.0, 4),
        "max_dd_peak_date": max_dd_peak,
        "max_dd_trough_date": max_dd_trough,
        "current_dd_pct": round(points[-1]["dd_pct"], 4),
        "quality": "proxy" if proxy_basis else ("partial" if degraded else "primary"),
        "verified": bool(not proxy_basis and not degraded),
        "points": _thin_path(points),
    })
    return payload


def drawdown_series(conn, fcode: str, days: int = COMPARE_DAYS, max_points: int = 600,
                    cfg=None, contract: str | None = None) -> dict:
    """回撤曲线：与 compute_fund / compare 同一经济收益路径（事件+拆分+有效性契约）。

    日期为真实净值观测日；无效窗口（空窗/点数不足/覆盖缺口/未证实跳变/事件不可用）
    不出数字，返回 valid=False 与原因，调用方据此不画伪造的平滑回撤。
    """
    days = max(30, min(int(days or COMPARE_DAYS), 3650))
    end_row = conn.execute(
        "SELECT MAX(nav_date) AS d FROM fund_nav_daily"
        " WHERE fcode=? AND unit_nav IS NOT NULL", (fcode,)).fetchone()
    end = end_row["d"] if end_row else None
    base = {"points": [], "n_total": 0, "n_points": 0, "start": None, "end": None,
            "max_dd_pct": None, "max_dd_date": None, "current_dd_pct": None,
            "valid": False, "verified": False, "quality": "invalid", "reasons": [],
            "basis_key": None, "span_days": None, "days": days, "requested_days": days}
    if not end:
        base["reasons"] = ["no_observations"]
        return base
    precision = bool(contract and contract in metrics_engine.contract.PRECISION_RETURN_CONTRACTS)
    try:
        s = _economic_series(conn, cfg, fcode, end, days, precision=precision)
    except Exception as exc:              # noqa: BLE001
        base["reasons"] = ["economic_error:%s" % type(exc).__name__]
        return base
    if s is None:
        base["reasons"] = ["no_series"]
        return base
    payload = _econ_payload(s, start=None, end=None, common_days=None, days=days)
    base.update({
        "reasons": payload.get("reasons") or [],
        "basis_key": payload.get("basis_key"),
        "span_days": payload.get("span_days"),
        "n_total": int(payload.get("n_obs") or 0),
        "valid": payload.get("valid"),
        "verified": payload.get("verified"),
        "quality": payload.get("quality"),
        "events_available": payload.get("events_available"),
    })
    if not payload.get("valid"):
        return base
    dd_points = [{"date": p["date"], "dd_pct": p.get("dd_pct", 0.0)}
                 for p in payload.get("points") or []]
    if len(dd_points) > max_points:
        dd_points = _thin_path(dd_points, max_points)
    base.update({
        "points": dd_points,
        "n_points": len(dd_points),
        "start": payload.get("start"),
        "end": payload.get("end"),
        "max_dd_pct": payload.get("mdd_pct"),
        "max_dd_date": payload.get("max_dd_trough_date"),
        "current_dd_pct": payload.get("current_dd_pct"),
        "max_dd_peak_date": payload.get("max_dd_peak_date"),
    })
    return base


def _picks_for_run(conn, fcode: str, run_id: str | None) -> list[dict]:
    """当前正式发布 run 内该基金的全部榜位（多榜按固定榜序、名次排序）。

    只认传入的 committed publication run；run_id 为空时返回空 —— 未发布 run 的
    screen_pick 不是"正式榜"。
    """
    if not run_id:
        return []
    from ..screen import thresholds as _thr
    order = {b: i for i, b in enumerate(_thr.ALL_BOARDS)}
    rows = conn.execute(
        "SELECT board, rank, formal_score FROM screen_pick WHERE fcode=? AND run_id=?",
        (fcode, run_id)).fetchall()
    picks = [dict(r) for r in rows]
    picks.sort(key=lambda r: (order.get(r.get("board"), 99),
                              r.get("rank") if r.get("rank") is not None else 10 ** 9,
                              str(r.get("board") or "")))
    return picks


def compare(conn, codes: list[str], contract: str, days: int = COMPARE_DAYS, cfg=None) -> dict:
    """并排对比（ECON-PATH-01）：经济收益、净值路径、回撤全部走 compute_fund 同一口径。

    有效期契约与 engine 一致：失败窗口不出数字；共同窗以各基金真实有效窗口的起点
    较晚者为边界，失败基金不参与边界定义（除非全部失败），不再回退到未对齐序列。
    """
    from ..labels import label_board, label_confidence, label_style
    from . import periods as periods_mod

    items = []
    days = max(30, min(int(days or COMPARE_DAYS), 1825))
    codes = codes[:MAX_COMPARE]
    try:
        from ..fees.holding import effective_purchase_fees
        fee_map = effective_purchase_fees(conn)
    except Exception:                                         # noqa: BLE001
        fee_map = {}
    ends = []
    for code in codes:
        row = conn.execute("SELECT MAX(nav_date) AS d FROM fund_nav_daily"
                           " WHERE fcode=? AND unit_nav IS NOT NULL", (code,)).fetchone()
        if row and row["d"]:
            ends.append(row["d"])
    pub_row = conn.execute("SELECT run_id, generation, publication_id, nav_as_of FROM publication"
                           " WHERE status='committed' ORDER BY generation DESC LIMIT 1").fetchone()
    metric_as_of_row = conn.execute(
        "SELECT MAX(as_of) FROM fund_metric_daily WHERE period_days=365 AND formula_contract=?",
        (contract,)).fetchone()
    metric_as_of = metric_as_of_row[0] if metric_as_of_row else None
    # 对比截止日不能取 min(每只基金最新日)：一只停更/异常基金会把其他基金的
    # 公共窗口整体拖回旧日期。以当前指标横截面日为准；没有指标日才用最新净值日。
    end = metric_as_of or (max(ends) if ends else None)
    start = (date.fromisoformat(end) - timedelta(days=days)).isoformat() if end else None
    series0: dict = {}
    for code in codes:
        try:
            series0[code] = (_economic_series(
                conn, cfg, code, end, days,
                precision=contract in metrics_engine.contract.PRECISION_RETURN_CONTRACTS)
                if end else None)
        except Exception:                 # noqa: BLE001 —— 单只失败不拖垮对比
            series0[code] = None
    base_starts = {}
    for code, s in series0.items():
        if not s or not s.get("win"):
            continue
        win = s["win"]
        if not (getattr(win, "rows", None) and (s.get("returns") or [])):
            continue
        if _fatal_reasons(win) or int(getattr(win, "unconfirmed_steps", 0) or 0) \
                or s.get("events_error"):
            continue
        st = _path_start(s)
        if st:
            base_starts[code] = st
    if not base_starts:
        for code, s in series0.items():
            st = _path_start(s) if s and s.get("win") and (s["win"].rows) else None
            if st:
                base_starts[code] = st
    common_start = max(base_starts.values()) if base_starts else None
    common_days = ((date.fromisoformat(end) - date.fromisoformat(common_start)).days
                   if end and common_start else days)
    if common_start and common_days <= 0:
        common_days = days
        common_start = start
    series: dict = {}
    for code in codes:
        if not end or not common_start:
            series[code] = None
            continue
        try:
            rebuilt = _economic_series(
                conn, cfg, code, end, max(1, common_days),
                precision=contract in metrics_engine.contract.PRECISION_RETURN_CONTRACTS)
        except Exception:                 # noqa: BLE001
            rebuilt = None
        # 重建失败不悄悄回退到旧窗口：保留 None，由 _econ_payload 标为不可用
        series[code] = rebuilt
    cur_pub = pub_row
    pub_run = cur_pub["run_id"] if cur_pub else None
    _perf_run = False
    if pub_run:
        try:
            _cr = conn.execute("SELECT screen_contract FROM screen_run WHERE run_id=?",
                               (pub_run,)).fetchone()
            _perf_run = bool(_cr and str(_cr[0] or "").startswith("screen-bond-v13-performance"))
        except Exception:                                     # noqa: BLE001
            _perf_run = False
    for code in codes:
        fund = conn.execute("SELECT fcode, name, type_text, estab_date, company_name"
                            " FROM fund WHERE fcode=?", (code,)).fetchone()
        if not fund:
            items.append({"fcode": code, "missing": True})
            continue
        profile = conn.execute("SELECT asset_scale_billion, recurring_fee_pct,"
                               " max_sub_fee_pct, mgr_fee_pct, trust_fee_pct, sales_fee_pct,"
                               " benchmark_text,"
                               " (SELECT has_discount FROM fund_fee_meta WHERE fcode=?) AS has_discount"
                               " FROM fund_profile WHERE fcode=?", (code, code)).fetchone()
        style = conn.execute("SELECT style_code, confidence FROM fund_style WHERE fcode=?",
                             (code,)).fetchone()
        metric = conn.execute(
            "SELECT annual_dec, total_return_pct, sharpe, sortino, calmar_dec, mdd_dec,"
            " vol_dec, positive_ratio_pct, n_obs,"
            " raw_sharpe, raw_sortino, raw_calmar,"
            " sharpe_cap_hit, sortino_cap_hit, calmar_cap_hit,"
            " risk_estimable, risk_estimable_reason, max_gap_days, obs_freq_days,"
            " undefined_reasons_json FROM fund_metric"
            " WHERE fcode=? AND period_days=365 AND formula_contract=?",
            (code, contract)).fetchone()
        tail = conn.execute("SELECT mdd_dec FROM fund_tail_metric WHERE fcode=?"
                            " AND window_days=? AND formula_contract=?"
                            " ORDER BY computed_at DESC LIMIT 1",
                            (code, TAIL_WINDOW_DAYS, TAIL_CONTRACT)).fetchone()
        all_picks = _picks_for_run(conn, code, pub_run)
        from ..screen import thresholds as _thr
        formal_picks = [p for p in all_picks if p.get("board") in set(_thr.FORMAL_BOARDS)]
        picks = formal_picks
        primary = picks[0] if picks else None

        def _bl(b):
            return "债券基金表现榜" if (_perf_run and b == "bond_stable") else label_board(b)

        formal_boards = [{"board": ("bond_performance" if _perf_run and p["board"] == "bond_stable" else p["board"]),
                          "board_label": _bl(p["board"]),
                          "rank": p["rank"], "formal_score": p["formal_score"]} for p in picks]
        published_boards = [{"board": ("bond_performance" if _perf_run and p["board"] == "bond_stable" else p["board"]),
                             "board_label": _bl(p["board"]),
                             "rank": p["rank"], "formal_score": p["formal_score"]}
                            for p in all_picks]
        red_tiers = conn.execute(
            "SELECT days_lo, days_hi, rate_pct FROM fund_fee_tier"
            " WHERE fcode=? AND kind='redemption' ORDER BY tier_no", (code,)).fetchall()
        nav = []
        if common_start and end:
            rows = conn.execute(
                "SELECT nav_date, unit_nav FROM fund_nav_daily"
                " WHERE fcode=? AND nav_date>=? AND nav_date<=? AND unit_nav IS NOT NULL"
                " ORDER BY nav_date", (code, common_start, end)).fetchall()
            if rows:
                base = float(rows[0]["unit_nav"])
                raw = [{"date": r["nav_date"],
                        "value": round(float(r["unit_nav"]) / base * 100.0, 4)} for r in rows]
                nav = _thin_path(raw)
        annual = []
        try:
            for row in reversed(periods_mod.period_rows(conn, code, "year", 6)["rows"]):
                annual.append({"period": row["period"], "chain_return_pct": row["chain_return_pct"],
                               "partial": row["partial"]})
        except Exception:                 # noqa: BLE001 —— 聚合失败不应拖垮对比
            annual = []
        econ = None
        s = series.get(code)
        if s is not None:
            try:
                econ = _econ_payload(s, start=common_start, end=end,
                                     common_days=common_days, days=days)
                if econ and econ.get("valid") and (
                        econ.get("end") != end
                        or (common_start and econ.get("start") != common_start)):
                    econ = dict(econ)
                    econ["valid"] = False
                    econ["verified"] = False
                    econ["aligned"] = False
                    econ["quality"] = "partial"
                    econ["reasons"] = list(econ.get("reasons") or []) + ["common_window_mismatch"]
                    econ["warnings"] = list(econ.get("warnings") or []) + ["common_window_mismatch"]
                    econ["points"] = []
                    for _k in ("total_return_pct", "cagr_pct", "mdd_pct"):
                        econ[_k] = None
                elif econ:
                    econ = dict(econ)
                    econ["aligned"] = bool(econ.get("valid"))
            except Exception as exc:       # noqa: BLE001
                econ = {"valid": False, "verified": False, "quality": "invalid",
                        "total_return_pct": None, "cagr_pct": None, "mdd_pct": None,
                        "points": [], "reasons": ["economic_error:%s" % type(exc).__name__],
                        "start": None, "end": None, "span_days": None, "n_obs": 0,
                        "events_seen": 0, "events_applied": 0, "dropped": 0}
        items.append({
            "fcode": fund["fcode"], "name": fund["name"], "type_text": fund["type_text"],
            "company_name": fund["company_name"], "estab_date": fund["estab_date"],
            "style_code": style["style_code"] if style else None,
            "style_label": label_style(style["style_code"] if style else None),
            "confidence_label": label_confidence(style["confidence"] if style else None),
            "scale_billion": profile["asset_scale_billion"] if profile else None,
            "recurring_fee_pct": profile["recurring_fee_pct"] if profile else None,
            "purchase_fee_pct": (fee_map.get(code) or {}).get("purchase_fee_pct"),
            "cost": _cost_profile(profile, red_tiers,
                                  (fee_map.get(code) or {}).get("purchase_fee_pct")),
            "benchmark_text": profile["benchmark_text"] if profile else None,
            "formal": bool(picks),
            "formal_boards": formal_boards,
            "published_boards": published_boards,
            "board_label": (" / ".join(_bl(p["board"]) for p in picks)
                            if picks else None),
            "rank": primary["rank"] if primary else None,
            "formal_score": primary["formal_score"] if primary else None,
            "pick": ({"board": ("bond_performance" if _perf_run and primary["board"] == "bond_stable" else primary["board"]),
                      "board_label": _bl(primary["board"]),
                      "rank": primary["rank"], "formal_score": primary["formal_score"]}
                     if primary else None),
            "metrics": dict(metric) if metric else None,
            "mdd_3y": tail["mdd_dec"] if tail else None,
            "nav": nav, "annual": annual,
            "economic": econ,
        })
    return {"items": items, "start": common_start or start, "end": end,
            "requested_days": days, "days": common_days,
            "metric_as_of": metric_as_of,
            "publication_binding": ({"run_id": pub_run, "generation": cur_pub["generation"],
                                      "publication_id": cur_pub["publication_id"]} if cur_pub else None),
            "window": {"start": common_start, "end": end, "days": common_days,
                       "requested_days": days}}


# ── 2026.12.5：基金详情「收益依据与数据可信度」 ─────────────────────────
PERIOD_LABELS = {7: "近1周", 30: "近1月", 90: "近3月", 180: "近半年",
                 365: "近1年", 730: "近2年", 1095: "近3年", 1460: "近4年", 1825: "近5年"}
BASIS_LABEL = {
    "unit_nav_total_return": "单位净值环比 + 事件式复权",
    "daily_growth_pct": "供应商日增长率链式复利",
    "accum_proxy": "累计净值代理",
    "price_return_proxy": "价格收益代理",
}


def _reasons_list(raw) -> list[str]:
    try:
        v = json.loads(raw or "[]")
    except (TypeError, ValueError):
        return []
    return [str(x) for x in v] if isinstance(v, list) else []


def _card_status(row: dict, reasons: list[str]) -> tuple[str, str, str]:
    """单周期证据状态 -> (label, tone, note)。tone: good / warn / bad。"""
    ev = str(row.get("return_evidence") or "confirmed")
    if row.get("total_return_pct") is None:
        return ("不出数", "bad", "；".join(reasons[:2]) or "窗口无效或存在未确认步骤")
    if ev == "unconfirmed" or int(row.get("unconfirmed_steps") or 0) > 0:
        return ("未确认", "bad",
                "存在 %s 个未确认收益步骤，不输出正式数值" % (row.get("unconfirmed_steps") or "?"))
    if "distribution_model_rejected" in reasons:
        return ("降级", "warn", "累计净值不满足加法模型，回退供应商日增长率（两位小数舍入）")
    inf = [r for r in reasons if r.startswith("distribution_inferred_rows:")]
    if inf:
        n = inf[0].split(":", 1)[1]
        return ("部分口径", "warn", "含 %s 次未公告分红推断（Δacc−Δnav），金额来自净值差" % n)
    if row.get("basis_quality") == "primary":
        return ("可核验", "good", "主口径：单位净值环比 + 事件式复权")
    return ("代理口径", "warn", str(row.get("return_basis") or "非主口径"))


def return_basis_card(conn, fcode: str, cfg, contract: str) -> dict:
    """基金详情「收益依据与数据可信度」：逐周期口径/证据/缺口/公司行为。

    与主指标同一来源（fund_metric + fund_nav_daily + fund_corporate_action），
    不重算经济路径、不新增口径，只把已有证据整理给用户看。
    """
    out: dict = {"contract": contract, "as_of": None, "periods": [], "events": [],
                 "gaps": [], "gap_summary": None}
    rows = []
    try:
        cols = {r[1] for r in conn.execute("PRAGMA table_info(fund_metric)")}
        extra = [c for c in ("return_basis", "basis_quality", "return_evidence",
                             "unconfirmed_steps", "dropped_obs", "event_rows",
                             "events_applied", "return_span_days") if c in cols]
        sel = ("period_days, total_return_pct, annual_dec, mdd_dec, n_obs, start_date,"
               " end_date, undefined_reasons_json"
               + ("," + ",".join(extra) if extra else ""))
        rows = conn.execute(
            "SELECT " + sel + " FROM fund_metric WHERE fcode=? AND formula_contract=?"
            " ORDER BY period_days", (fcode, contract)).fetchall()
    except Exception:                                         # noqa: BLE001 - 旧库/测试桩
        rows = []
    for r in rows:
        d = dict(r)
        reasons = _reasons_list(d.get("undefined_reasons_json"))
        label, tone, note = _card_status(d, reasons)
        pd = int(d.get("period_days") or 0)
        out["periods"].append({
            "period_days": pd,
            "label": PERIOD_LABELS.get(pd, str(pd)),
            "total_return_pct": d.get("total_return_pct"),
            "annual_dec": d.get("annual_dec"),
            "mdd_dec": d.get("mdd_dec"),
            "n_obs": d.get("n_obs"),
            "start_date": d.get("start_date"),
            "end_date": d.get("end_date"),
            "return_basis": d.get("return_basis"),
            "basis_quality": d.get("basis_quality"),
            "return_evidence": d.get("return_evidence"),
            "unconfirmed_steps": d.get("unconfirmed_steps"),
            "dropped_obs": d.get("dropped_obs"),
            "event_rows": d.get("event_rows"),
            "events_applied": d.get("events_applied"),
            "basis_label": BASIS_LABEL.get(str(d.get("return_basis") or ""),
                                           str(d.get("return_basis") or "—")),
            "status_label": label, "status_tone": tone, "note": note,
            "reasons": reasons,
        })
    m365 = next((p for p in out["periods"] if p["period_days"] == 365), None)
    out["as_of"] = (m365 or {}).get("end_date")
    as_of = out["as_of"]
    if as_of:
        try:
            ev_rows = conn.execute(
                "SELECT ex_date, event_type, cash_per_unit, split_factor,"
                " verification_status, source, unit_basis, note"
                " FROM fund_corporate_action WHERE fcode=? AND ex_date<=? AND ex_date>=?"
                " ORDER BY ex_date DESC LIMIT 40",
                (fcode, as_of,
                 (date.fromisoformat(as_of) - timedelta(days=1825)).isoformat())).fetchall()
            out["events"] = [dict(r) for r in ev_rows]
        except Exception:                                     # noqa: BLE001
            out["events"] = []
        try:
            navs = [str(r[0]) for r in conn.execute(
                "SELECT nav_date FROM fund_nav_daily WHERE fcode=? AND unit_nav IS NOT NULL"
                " AND nav_date<=? AND nav_date>=? ORDER BY nav_date",
                (fcode, as_of,
                 (date.fromisoformat(as_of) - timedelta(days=365)).isoformat()))]
            gaps = []
            for a, b in zip(navs, navs[1:]):
                n = _missing_trade_days(a, b)
                if n > 0:
                    gaps.append({"after": a, "before": b, "missing_trade_days": n})
            out["gaps"] = gaps[:12]
            out["gap_summary"] = {"count": len(gaps),
                                  "missing_trade_days": sum(g["missing_trade_days"] for g in gaps)}
        except Exception:                                     # noqa: BLE001
            out["gaps"] = []
    return out
