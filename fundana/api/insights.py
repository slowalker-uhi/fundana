"""只读洞察接口：全局搜索、市场概览、同类分位、回撤曲线、基金对比。

设计约束与其余 API 一致：
- 只读，不写库；所有指标查询锁定 formula_contract（否则同一只基金出多行）。
- 缺失即 None，不填 0；分位在样本 < MIN_PEERS 时返回 None（不给虚假排名）。
"""
from __future__ import annotations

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


def _cost_profile(profile, redemption_tiers=None) -> dict | None:
    """持有期总成本（ADR-059）：30/90/180/365/1095/1825 六档，口径同 fees.holding。

    redemption_tiers 来自 fund_fee_tier(kind='redemption')；缺表时短持有期赎回费记未知，
    不用 0 冒充免费，也不把赎回费混进质量分口径的 total_pct。
    """
    if not profile:
        return None
    prof = cost_profile(profile["recurring_fee_pct"], profile["max_sub_fee_pct"],
                        profile["has_discount"], redemption_tiers=redemption_tiers)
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
    """全市场债基横截面：1 年期收益分布、风格中位数、可申购比例。"""
    clause, tparams = fundtypes.where(cfg=cfg, column="f.type_group")
    rows = conn.execute(
        "SELECT s.style_code, m.annual_dec, m.mdd_dec, m.sharpe, m.calmar_dec,"
        " m.positive_ratio_pct"
        " FROM fund_metric m JOIN fund f ON f.fcode=m.fcode"
        " LEFT JOIN fund_style s ON s.fcode=m.fcode"
        f" WHERE m.period_days=365 AND m.formula_contract=? AND {clause}",
        (contract, *tparams)).fetchall()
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
        "SELECT annual_dec, sharpe, calmar_dec, mdd_dec, non_negative_ratio_pct"
        " FROM fund_metric WHERE fcode=? AND period_days=365 AND formula_contract=?",
        (fcode, contract)).fetchone()
    if not mine or not style_code:
        return {"style_code": style_code, "n_peers": 0, "items": []}
    peers = conn.execute(
        "SELECT m.annual_dec, m.sharpe, m.calmar_dec, m.mdd_dec, m.non_negative_ratio_pct"
        " FROM fund_metric m JOIN fund_style s ON s.fcode=m.fcode"
        " WHERE s.style_code=? AND m.period_days=365 AND m.formula_contract=?",
        (style_code, contract)).fetchall()
    items = []
    for key, label, higher_better, unit in PEER_METRICS:
        value = mine[key]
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
    return {"style_code": style_code, "n_peers": len(peers), "items": items}


def drawdown_series(conn, fcode: str, days: int = COMPARE_DAYS, max_points: int = 600) -> dict:
    """回撤曲线：以区间内历史最高净值为基准的水下深度（百分点，负数）。"""
    end_row = conn.execute("SELECT MAX(nav_date) AS d FROM fund_nav_daily WHERE fcode=?",
                           (fcode,)).fetchone()
    end = end_row["d"] if end_row else None
    if not end:
        return {"points": [], "n_total": 0, "n_points": 0, "start": None, "end": None,
                "max_dd_pct": None, "max_dd_date": None, "current_dd_pct": None}
    start = (date.fromisoformat(end) - timedelta(days=days)).isoformat()
    rows = conn.execute(
        "SELECT nav_date, unit_nav FROM fund_nav_daily"
        " WHERE fcode=? AND nav_date>? AND nav_date<=? AND unit_nav IS NOT NULL"
        " ORDER BY nav_date", (fcode, start, end)).fetchall()
    peak = None
    points = []
    max_dd = None
    max_dd_date = None
    for r in rows:
        nav = float(r["unit_nav"])
        peak = nav if peak is None else max(peak, nav)
        dd = (nav / peak - 1.0) * 100.0 if peak else 0.0
        points.append({"date": r["nav_date"], "dd_pct": round(dd, 4)})
        if max_dd is None or dd < max_dd:
            max_dd, max_dd_date = dd, r["nav_date"]
    n_total = len(points)
    if n_total > max_points:
        step = math.ceil(n_total / max_points)
        sampled = points[::step]
        if sampled[-1] != points[-1]:
            sampled.append(points[-1])
        points = sampled
    return {"points": points, "n_total": n_total, "n_points": len(points),
            "start": rows[0]["nav_date"] if rows else None, "end": end,
            "max_dd_pct": round(max_dd, 4) if max_dd is not None else None,
            "max_dd_date": max_dd_date,
            "current_dd_pct": points[-1]["dd_pct"] if points else None}


def _economic_series(conn, cfg, fcode: str, as_of: str, days: int) -> dict | None:
    """与生产 metrics_engine 同一输入/窗口/事件/收益还原链，返回可画财富路径的序列。"""
    series = metrics_engine.load_series(conn, fcode, as_of)
    if not series:
        return None
    events = {}
    try:
        events = totalreturn.load_events(conn, fcode, series[0].nav_date, as_of)
    except Exception:                     # noqa: BLE001
        events = {}
    grace = int(cfg.get("risk", "coverage_grace_days", default=7)) if cfg else 7
    gap_cap = int(cfg.get("risk", "max_gap_days", default=0) or 0) if cfg else 0
    win = window_mod.build_window(series, days, as_of, grace, gap_cap or None)
    returns, basis, proxy = window_mod.resolve_returns(win, win.anchor_row, events)
    return {"win": win, "returns": returns, "basis": basis, "proxy_rows": proxy}


def compare(conn, codes: list[str], contract: str, days: int = COMPARE_DAYS, cfg=None) -> dict:
    """并排对比：档案 + 1 年期指标 + 归一化净值（同一窗口、起点=100）+ 年度收益。"""
    from ..labels import label_board, label_confidence, label_style
    from . import periods as periods_mod

    items = []
    days = max(30, min(int(days or COMPARE_DAYS), 1825))
    # COMPARE-01：所有对比共用同一后台经济收益引擎（metrics.totalreturn，事件驱动
    # 总收益 + 质量/证据依据），不再由前端按 growth_pct 自行复利；共同结束日取各基金
    # 最新可靠净值日的较早者，共同起点取各基金在目标窗口内实际首日的较晚者。
    ends = []
    for code in codes[:MAX_COMPARE]:
        row = conn.execute("SELECT MAX(nav_date) AS d FROM fund_nav_daily"
                           " WHERE fcode=? AND unit_nav IS NOT NULL", (code,)).fetchone()
        if row and row["d"]:
            ends.append(row["d"])
    pub_row = conn.execute("SELECT run_id, generation, publication_id, nav_as_of FROM publication"
                           " WHERE status='committed' ORDER BY generation DESC LIMIT 1").fetchone()
    metric_as_of_row = conn.execute("SELECT MAX(as_of) FROM fund_metric_daily"
                                    " WHERE period_days=365").fetchone()
    metric_as_of = metric_as_of_row[0] if metric_as_of_row else None
    # 与“当前指标”对齐（覆盖失败时仍更新的 fund_metric_daily），不晚于当前指标日；
    # 正式冻结榜的日期由 publication 字段单独标注，二者不混。
    end = min(ends + ([metric_as_of] if metric_as_of else [])) if ends else None
    start = (date.fromisoformat(end) - timedelta(days=days)).isoformat() if end else None
    series0 = {}
    for code in codes[:MAX_COMPARE]:
        try:
            series0[code] = _economic_series(conn, cfg, code, end, days)
        except Exception:                     # noqa: BLE001 —— 单只失败不拖垮对比
            series0[code] = None
    starts = [(s["win"].anchor_date or s["win"].base_date or s["win"].rows[0].nav_date) for s in series0.values()
              if s and s.get("win") and s["win"].rows]
    common_start = max(starts) if starts else None
    common_days = (date.fromisoformat(end) - date.fromisoformat(common_start)).days if end and common_start else days
    series = {}
    for code in codes[:MAX_COMPARE]:
        try:
            series[code] = _economic_series(conn, cfg, code, end, max(1, common_days))
        except Exception:                     # noqa: BLE001
            series[code] = series0.get(code)
    cur_pub = pub_row
    pub_run = cur_pub["run_id"] if cur_pub else None
    for code in codes[:MAX_COMPARE]:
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
        # D-124：对比页同样要能区分"原始值"与"评分截断值"，raw_*/cap_hit 一并取。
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
        if pub_run:
            pick = conn.execute("SELECT board, rank, formal_score FROM screen_pick"
                                " WHERE fcode=? AND run_id=? LIMIT 1", (code, pub_run)).fetchone()
        else:
            pick = conn.execute("SELECT board, rank, formal_score FROM screen_pick WHERE fcode=?"
                                " ORDER BY run_id DESC LIMIT 1", (code,)).fetchone()
        red_tiers = conn.execute(
            "SELECT days_lo, days_hi, rate_pct FROM fund_fee_tier"
            " WHERE fcode=? AND kind='redemption' ORDER BY tier_no", (code,)).fetchall()
        nav = []
        if start:
            rows = conn.execute(
                "SELECT nav_date, unit_nav FROM fund_nav_daily"
                " WHERE fcode=? AND nav_date>=? AND nav_date<=? AND unit_nav IS NOT NULL"
                " ORDER BY nav_date", (code, start, end)).fetchall()
            if rows:
                base = float(rows[0]["unit_nav"])
                raw = [{"date": r["nav_date"], "value": round(float(r["unit_nav"]) / base * 100.0, 4)}
                       for r in rows]
                step = max(1, math.ceil(len(raw) / 260))
                nav = raw[::step]
                if nav[-1] != raw[-1]:
                    nav.append(raw[-1])
        annual = []
        try:
            for row in reversed(periods_mod.period_rows(conn, code, "year", 6)["rows"]):
                annual.append({"period": row["period"], "chain_return_pct": row["chain_return_pct"],
                               "partial": row["partial"]})
        except Exception:                     # noqa: BLE001 —— 聚合失败不应拖垮对比
            annual = []
        econ = None
        s = series.get(code)
        if s is not None and s.get("returns"):
            win = s["win"]
            wealth, peak, max_dd = 1.0, 1.0, 0.0
            points = [{"date": win.base_date or win.rows[0].nav_date, "value": 100.0}]
            for d, r in zip(win.return_dates or [], s["returns"]):
                wealth *= (1.0 + r)
                peak = max(peak, wealth)
                max_dd = min(max_dd, wealth / peak - 1.0)
                points.append({"date": d, "value": round(wealth * 100.0, 4)})
            span = win.span_days
            total = (wealth - 1.0) * 100.0
            cagr = ((wealth ** (365.25 / span) - 1.0) * 100.0) if span > 0 and wealth > 0 else None
            bc = {s.get("basis") or "none": len(s["returns"])}
            proxy = bool(s.get("basis") in ("accum_proxy", "price_return_proxy"))
            warnings = []
            if proxy:
                warnings.append("proxy_basis")
            if win.dropped_obs:
                warnings.append("dropped_obs:%d" % win.dropped_obs)
            if win.reasons:
                warnings.extend(win.reasons[:4])
            step = max(1, math.ceil(len(points) / 260.0))
            sampled = points[::step]
            if sampled[-1] != points[-1]:
                sampled.append(points[-1])
            econ = {"start": points[0]["date"], "end": points[-1]["date"], "span_days": span,
                    "total_return_pct": round(total, 4), "cagr_pct": round(cagr, 4) if cagr is not None else None,
                    "mdd_pct": round(max_dd * 100.0, 4), "n_obs": len(s["returns"]),
                    "basis": bc, "quality": "proxy" if proxy else ("partial" if win.dropped_obs or win.reasons else "primary"),
                    "events_seen": len(win.return_dates or []), "events_applied": getattr(win, "events_applied", 0),
                    "dropped": win.dropped_obs, "warnings": warnings, "points": sampled,
                    "window_reasons": win.reasons}
        items.append({
            "fcode": fund["fcode"], "name": fund["name"], "type_text": fund["type_text"],
            "company_name": fund["company_name"], "estab_date": fund["estab_date"],
            "style_code": style["style_code"] if style else None,
            "style_label": label_style(style["style_code"] if style else None),
            "confidence_label": label_confidence(style["confidence"] if style else None),
            "scale_billion": profile["asset_scale_billion"] if profile else None,
            "recurring_fee_pct": profile["recurring_fee_pct"] if profile else None,
            "cost": _cost_profile(profile, red_tiers),
            "benchmark_text": profile["benchmark_text"] if profile else None,
            "board_label": label_board(pick["board"]) if pick else None,
            "rank": pick["rank"] if pick else None,
            "formal_score": pick["formal_score"] if pick else None,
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
