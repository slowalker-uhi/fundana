"""Stage 6.38 research-only enhanced-bond dynamic admission.

This module does not write the database or change a publication.  It evaluates
the frozen inputs of one screen run with a single within-style composite and a
dynamic median line, then replays the existing manager/holdings/risk gates so
the result can be compared with the formal rule set.

Research contract (v1):
  composite = 50% family percentile of net 365d return
            + 30% family percentile of low drawdown
            + 20% family percentile of 4 non-overlapping 90d win-rate
  threshold = median composite of one cost-cheapest valid share per family
  pass      = composite >= threshold, with >= 30 effective families in style.

Net return = frozen 365d total return (economic NAV return chain) minus the
1-year holding cost at the 10k CNY / 1-year scenario: recurring fee + effective
purchase fee from the frozen snapshot + redemption fee at 365 days.  Missing
fees (including unknown redemption) are never treated as zero.

Stability windows use accumulated NAV return (falling back to unit NAV) over
four consecutive 90-day windows, because the four windows are not four actual
round trips and must not charge purchase fees four times.  The absolute risk,
manager, holdings and buyability gates remain separate; a dynamic pass is never
a formal pick.
"""
from __future__ import annotations

import json
import math
import statistics
from collections import Counter, defaultdict
from datetime import date, timedelta
from typing import Any

from . import engine as screen_engine
from . import thresholds as T
from .. import db, risk_gate

STRATEGY = "enhanced_dynamic_v1"
WEIGHTS = {"excess": 0.50, "drawdown": 0.30, "stability": 0.20}
MIN_FAMILIES = 30
THRESHOLD_QUANTILE = 0.50
WINDOWS = 4
WINDOW_DAYS = 365
COST_SCENARIO = "10000 CNY / 1 year (recurring + effective purchase + redemption_1y)"

STAGE_LABELS = {
    "manager_blocked": "经理门阻断",
    "risk_blocked": "独立风险门阻断",
    "holdings_violation": "已知持仓超限",
    "holdings_pending": "持仓待核",
    "downstream_qualified": "全门通过（待家族折叠）",
    "research_candidate": "动态研究候选（家族代表）",
    "family_folded": "同家族折叠",
    "risk_error": "风险复核异常",
}

_CACHE: dict[str, dict[str, Any]] = {}


def _j(raw, default):
    try:
        value = json.loads(raw or "")
        return value if value is not None else default
    except (TypeError, ValueError):
        return default


def _pct_rank(values: list[float], value: float) -> float | None:
    """Deterministic 0–100 percentile with half credit for ties."""
    if value is None or not values:
        return None
    vals = [float(x) for x in values if x is not None and math.isfinite(float(x))]
    if not vals:
        return None
    less = sum(1 for x in vals if x < value - 1e-12)
    equal = sum(1 for x in vals if abs(x - value) <= 1e-12)
    return round(100.0 * (less + 0.5 * equal) / len(vals), 4)


def _fee_breakdown(row: dict[str, Any]) -> dict[str, Any]:
    """1-year cost at the 10k scenario from the frozen fee snapshot.

    Missing recurring / purchase / redemption facts are kept as missing; zero is
    a valid fee and is never confused with an unknown one.
    """
    rec = row.get("recurring_fee_pct")
    if row.get("purchase_fee_pct") is not None:
        sub = row.get("purchase_fee_pct")
        sub_source = "purchase_fee_pct_1w_tier"
    elif row.get("max_sub_fee_pct") is not None:
        sub = row.get("max_sub_fee_pct")
        sub_source = "max_sub_fee_pct_list_fallback"
    else:
        sub = None
        sub_source = None
    red = row.get("redemption_1y_pct")
    missing = []
    if rec is None:
        missing.append("recurring_fee_pct")
    if sub is None:
        missing.append("purchase_fee_pct")
    if red is None:
        missing.append("redemption_1y_pct")
    total = None
    if not missing:
        try:
            total = round(float(rec) + float(sub) + float(red), 4)
        except (TypeError, ValueError):
            total = None
    return {
        "recurring_fee_pct": None if rec is None else round(float(rec), 4),
        "purchase_fee_pct": None if sub is None else round(float(sub), 4),
        "purchase_fee_source": sub_source,
        "redemption_1y_pct": None if red is None else round(float(red), 4),
        "cost_1y_pct": total,
        "missing": missing,
        "scenario": COST_SCENARIO,
    }


def _cost_1y(row: dict[str, Any]) -> float | None:
    return _fee_breakdown(row).get("cost_1y_pct")


def _window_returns(conn, code: str, as_of: str) -> list[float] | None:
    """Four consecutive calendar windows over the last 365 days (NAV return)."""
    try:
        end = date.fromisoformat(str(as_of)[:10])
    except (TypeError, ValueError):
        return None
    start = end - timedelta(days=WINDOW_DAYS)
    rows = conn.execute(
        "SELECT nav_date, unit_nav, acc_nav FROM fund_nav_daily"
        " WHERE fcode=? AND nav_date>=? AND nav_date<=? AND unit_nav IS NOT NULL"
        " ORDER BY nav_date", (code, start.isoformat(), end.isoformat())).fetchall()
    if len(rows) < WINDOWS * 2:
        return None
    navs = []
    for r in rows:
        try:
            unit = float(r[1])
            acc = float(r[2]) if r[2] is not None else None
        except (TypeError, ValueError):
            continue
        nav = acc if (acc is not None and acc > 0) else unit
        if nav is not None and nav > 0:
            navs.append((str(r[0])[:10], nav))
    if len(navs) < WINDOWS * 2:
        return None
    out = []
    for k in range(WINDOWS):
        left = start + timedelta(days=(WINDOW_DAYS * k) // WINDOWS)
        right = start + timedelta(days=(WINDOW_DAYS * (k + 1)) // WINDOWS)
        lo = next((v for d, v in navs if d >= left.isoformat()), None)
        hi = next((v for d, v in reversed(navs) if d <= right.isoformat()), None)
        if lo is None or hi is None or lo <= 0:
            return None
        out.append((hi / lo - 1.0) * 100.0)
    return out


def _family_key(row: dict[str, Any]) -> str:
    return str(row.get("family_id") or row["fcode"])


def _load_rows(conn, run_id: str) -> list[dict[str, Any]]:
    rows = conn.execute(
        "SELECT i.*, f.name FROM screen_run_input i JOIN fund f ON f.fcode=i.fcode"
        " WHERE i.run_id=? AND i.percentile_pool='investable'"
        " AND i.style_code IN (?,?,?) ORDER BY i.style_code, i.fcode",
        (run_id, *T.ENHANCED_STYLES)).fetchall()
    out = []
    for r in rows:
        d = dict(r)
        d["_metric"] = _j(d.get("metric_json"), {})
        d["_fees"] = _fee_breakdown(d)
        d["_cost"] = d["_fees"].get("cost_1y_pct")
        d["_windows"] = _window_returns(conn, d["fcode"], d.get("as_of"))
        out.append(d)
    return out


def _representatives(shares: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """One cost-cheapest valid share per family (ties by fcode)."""
    groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for s in shares:
        m = (s["_metric"].get("365") or {})
        if m.get("total_return_pct") is None or m.get("mdd_dec") is None:
            continue
        if s["_cost"] is None or s["_windows"] is None:
            continue
        groups[_family_key(s)].append(s)
    reps = []
    for fam, members in groups.items():
        reps.append(min(members, key=lambda s: (float(s["_cost"]), str(s["fcode"]))))
    return sorted(reps, key=lambda s: str(s["fcode"]))


def _score_style(shares: list[dict[str, Any]], style: str, conn=None) -> dict[str, Any]:
    reps = _representatives(shares)
    family_n = len(reps)
    out = {
        "style": style, "style_label": T.STYLE_LABELS.get(style, style),
        "shares": len(shares), "families": len({_family_key(s) for s in shares}),
        "effective_families": family_n, "min_families": MIN_FAMILIES,
        "threshold": None, "threshold_method": None,
        "threshold_tie_count": None, "threshold_tied_codes": [],
        "median_net_return_pct": None, "window_medians_pct": {},
        "representative_codes": [],
        "weights": dict(WEIGHTS), "status": "ok", "reason": None,
        "candidates": [],
    }
    if family_n < MIN_FAMILIES:
        out["status"] = "insufficient_peers"
        out["reason"] = "有效同风格家族 %d < %d" % (family_n, MIN_FAMILIES)
        return out
    rep_net = []
    rep_mdd = []
    rep_win = []
    window_medians: dict[str, float | None] = {}
    rep_metrics: dict[str, dict[str, Any]] = {}
    # Window medians must be computed from the same family representatives.
    for k in range(WINDOWS):
        vals = [s["_windows"][k] for s in reps if s["_windows"] and s["_windows"][k] is not None]
        window_medians[str(k)] = statistics.median(vals) if vals else None
    for s in reps:
        m = s["_metric"].get("365") or {}
        net = float(m["total_return_pct"]) - float(s["_cost"])
        mdd = float(m["mdd_dec"]) * 100.0
        wins = 0
        valid = True
        for k in range(WINDOWS):
            base = window_medians.get(str(k))
            if base is None or not s["_windows"]:
                valid = False
                break
            if float(s["_windows"][k]) > float(base):
                wins += 1
        win = (wins / float(WINDOWS)) if valid else None
        rep_net.append(net)
        rep_mdd.append(mdd)
        if win is not None:
            rep_win.append(win)
        rep_metrics[str(s["fcode"])] = {"net": net, "mdd": mdd, "win": win}
    if not rep_net or not rep_win:
        out["status"] = "insufficient_evidence"
        out["reason"] = "同风格代表缺少 365 日收益/回撤/窗口证据"
        return out
    med_net = statistics.median(rep_net)
    out["median_net_return_pct"] = round(med_net, 4)
    out["window_medians_pct"] = {
        k: (None if v is None else round(float(v), 4))
        for k, v in window_medians.items()}
    # Score the family representatives first to determine the dynamic line.
    rep_scores = []
    rep_comp: dict[str, float] = {}
    for s in reps:
        rm = rep_metrics[str(s["fcode"])]
        es = _pct_rank(rep_net, rm["net"])
        ds = _pct_rank([-x for x in rep_mdd], -rm["mdd"])
        ss = _pct_rank(rep_win, rm["win"]) if rm["win"] is not None else None
        comp = (None if es is None or ds is None or ss is None else
                round(WEIGHTS["excess"] * es + WEIGHTS["drawdown"] * ds +
                      WEIGHTS["stability"] * ss, 4))
        if comp is not None:
            rep_scores.append(comp)
            rep_comp[str(s["fcode"])] = comp
    if not rep_scores:
        out["status"] = "insufficient_evidence"
        out["reason"] = "同风格代表无法计算综合分"
        return out
    threshold = round(statistics.median(rep_scores), 4)
    tied = sorted(code for code, comp in rep_comp.items()
                  if abs(float(comp) - threshold) <= 1e-9)
    out["threshold"] = threshold
    out["threshold_method"] = "median_composite_of_effective_family_representatives"
    out["threshold_tie_count"] = len(tied)
    out["threshold_tied_codes"] = tied
    out["representative_codes"] = [str(s["fcode"]) for s in reps]
    # Score every share against the same family-representative distribution.
    candidates = []
    status_counts: Counter[str] = Counter()
    for s in shares:
        m = s["_metric"].get("365") or {}
        code = str(s["fcode"])
        fees = s.get("_fees") or {}
        base = {
            "fcode": code, "name": s.get("name"), "style_code": style,
            "style_label": T.STYLE_LABELS.get(style, style),
            "family_id": _family_key(s),
            "is_family_representative": code in set(out["representative_codes"]),
            "asset_scale_billion": s.get("asset_scale_billion"),
            "share_scale_billion": s.get("share_scale_billion"),
            "manager_tenure_min_days": s.get("manager_tenure_min_days"),
            "cost_1y_pct": s["_cost"],
            "fee_evidence": fees,
            "absolute_return_pct": (None if m.get("total_return_pct") is None
                                    else round(float(m["total_return_pct"]), 4)),
            "mdd_pct": (None if m.get("mdd_dec") is None else round(float(m["mdd_dec"]) * 100, 4)),
            "threshold": threshold,
            "threshold_tie_count": len(tied),
            "research_only": True,
        }
        if m.get("total_return_pct") is None or m.get("mdd_dec") is None:
            status_counts["missing_metric"] += 1
            base.update({"status": "missing_metric", "reason": "缺 365 日收益或回撤",
                         "composite": None, "excess_pct": None, "stability": None,
                         "dynamic_passed": False})
            candidates.append(base)
            continue
        if s["_cost"] is None:
            status_counts["missing_fee"] += 1
            base.update({"status": "missing_fee",
                         "reason": "缺 1 年费用证据：" + "、".join(fees.get("missing") or []),
                         "composite": None, "excess_pct": None, "stability": None,
                         "dynamic_passed": False})
            candidates.append(base)
            continue
        if s["_windows"] is None:
            status_counts["missing_window"] += 1
            base.update({"status": "missing_window", "reason": "缺过去一年四个季度净值窗口",
                         "composite": None, "excess_pct": None, "stability": None,
                         "dynamic_passed": False})
            candidates.append(base)
            continue
        net = float(m["total_return_pct"]) - float(s["_cost"])
        excess = net - med_net
        mdd = float(m["mdd_dec"]) * 100.0
        wins = 0
        valid = True
        for k in range(WINDOWS):
            wm = out["window_medians_pct"].get(str(k))
            if wm is None:
                valid = False
                break
            if float(s["_windows"][k]) > float(wm):
                wins += 1
        win = wins / float(WINDOWS) if valid else None
        es = _pct_rank(rep_net, net)
        ds = _pct_rank([-x for x in rep_mdd], -mdd)
        ss = _pct_rank(rep_win, win) if win is not None else None
        comp = (None if es is None or ds is None or ss is None else
                round(WEIGHTS["excess"] * es + WEIGHTS["drawdown"] * ds +
                      WEIGHTS["stability"] * ss, 4))
        passed = bool(comp is not None and comp >= threshold - 1e-9)
        status = "dynamic_pass" if passed else "below_dynamic_line"
        status_counts[status] += 1
        base.update({
            "status": status,
            "reason": None if passed else "综合分低于同风格动态中位线",
            "composite": comp, "net_return_pct": round(net, 4),
            "excess_pct": round(excess, 4), "stability": (None if win is None else round(win, 4)),
            "win_rate_pct": (None if win is None else round(win * 100, 2)),
            "window_returns_pct": [round(float(x), 4) for x in s["_windows"]],
            "excess_percentile": es, "drawdown_percentile": ds,
            "stability_percentile": ss,
            "above_line": (None if comp is None else round(comp - threshold, 4)),
            "dynamic_passed": passed,
        })
        candidates.append(base)
    out["candidates"] = candidates
    out["score_status_counts"] = dict(sorted(status_counts.items()))
    out["passed_shares"] = sum(1 for c in candidates if c.get("dynamic_passed"))
    out["passed_families"] = len({c["family_id"] for c in candidates if c.get("dynamic_passed")})
    return out


def _classify_downstream(risk_blocked: bool, holdings_state: str | None) -> tuple[str, str]:
    """Map risk/holdings facts to the single research stage label."""
    if risk_blocked:
        return "risk_blocked", STAGE_LABELS["risk_blocked"]
    if holdings_state == "holdings_violation":
        return "holdings_violation", STAGE_LABELS["holdings_violation"]
    if holdings_state == "holdings_unknown":
        return "holdings_pending", STAGE_LABELS["holdings_pending"]
    return "downstream_qualified", STAGE_LABELS["downstream_qualified"]


def _replay_downstream(conn, candidates: list[dict[str, Any]], as_of: str) -> None:
    """Replay existing manager/holdings/risk gates for dynamic-pass shares."""
    for c in candidates:
        if not c.get("dynamic_passed"):
            continue
        code = c["fcode"]
        style = c["style_code"]
        tenure = c.get("manager_tenure_min_days")
        career = None
        try:
            pr = conn.execute("SELECT manager_career_min_days FROM fund_profile WHERE fcode=?",
                              (code,)).fetchone()
            career = pr[0] if pr else None
        except Exception:                                    # noqa: BLE001
            career = None
        mgr_blocked, mgr_reasons = screen_engine.manager_gate(
            {"manager_tenure_min_days": tenure, "manager_career_min_days": career},
            T.MANAGER_CAREER_MIN_DAYS, T.MANAGER_CAREER_REQUIRE_KNOWN,
            T.MANAGER_TENURE_MIN_DAYS, T.MANAGER_TENURE_REQUIRE_KNOWN)
        c["manager_blocked"] = bool(mgr_blocked)
        c["manager_reasons"] = mgr_reasons
        if mgr_blocked:
            c.update({"stage": "manager_blocked", "stage_label": STAGE_LABELS["manager_blocked"]})
            continue
        try:
            risk = risk_gate.assess(conn, code, style, as_of, name=c.get("name"))
            elig, hold_block = screen_engine._holdings_gate(conn, code, style, as_of, risk)
        except Exception as exc:                             # noqa: BLE001
            c.update({"stage": "risk_error", "stage_label": STAGE_LABELS["risk_error"],
                      "reason": "%s: %s" % (type(exc).__name__, str(exc)[:120])})
            continue
        hs = str(elig.get("state") or "")
        c["holdings_state"] = hs
        c["holdings_label"] = elig.get("label")
        c["unknown_constraints"] = elig.get("unknown_constraints") or []
        c["violated_constraints"] = elig.get("violated_constraints") or []
        c["limited_constraints"] = elig.get("limited_constraints") or []
        c["holdings_constraints"] = elig.get("constraints") or []
        c["risk_blocked"] = bool((risk.get("summary") or {}).get("blocked"))
        c["risk_blocked_flags"] = list((risk.get("summary") or {}).get("blocked_flags") or [])
        c["risk_status"] = (risk.get("summary") or {}).get("status")
        c["report_period"] = elig.get("report_period")
        c["scope"] = elig.get("holdings_scope")
        c["coverage_pct"] = elig.get("holdings_coverage_pct")
        stage, label = _classify_downstream(c["risk_blocked"], hs)
        c.update({"stage": stage, "stage_label": label})


def _fold_qualified(candidates: list[dict[str, Any]]) -> None:
    groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for c in candidates:
        if c.get("stage") == "downstream_qualified":
            groups[c["family_id"]].append(c)
    for fam, group in groups.items():
        rep = min(group, key=lambda c: (
            float(c["cost_1y_pct"]) if c.get("cost_1y_pct") is not None else 1e9,
            str(c["fcode"])))
        rep["family_representative"] = True
        rep["stage"] = "research_candidate"
        rep["stage_label"] = STAGE_LABELS["research_candidate"]
        for c in group:
            if c is not rep:
                c["family_representative"] = False
                c["stage"] = "family_folded"
                c["stage_label"] = STAGE_LABELS["family_folded"]


def compute(conn, run_id: str | None = None) -> dict[str, Any]:
    """Compute the research view for one run; never writes a table."""
    if not run_id:
        row = conn.execute(
            "SELECT p.run_id FROM publication p WHERE p.status='committed'"
            " ORDER BY p.generation DESC LIMIT 1").fetchone()
        if row is None:
            return {"research_only": True, "status": "no_publication", "run_id": None}
        run_id = row[0]
    if run_id in _CACHE:
        return _CACHE[run_id]
    run = conn.execute(
        "SELECT r.run_id, r.nav_as_of, r.metric_as_of, r.formula_contract,"
        " r.screen_contract, p.generation"
        " FROM screen_run r LEFT JOIN publication p ON p.run_id=r.run_id"
        " WHERE r.run_id=?", (run_id,)).fetchone()
    if run is None:
        return {"research_only": True, "status": "unknown_run", "run_id": run_id}
    as_of = str(run["metric_as_of"] or run["nav_as_of"] or "")[:10]
    rows = _load_rows(conn, run_id)
    by_style: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for r in rows:
        by_style[str(r.get("style_code") or "")].append(r)
    styles = {}
    all_candidates: list[dict[str, Any]] = []
    for style in T.ENHANCED_STYLES:
        shares = by_style.get(style, [])
        if not shares:
            styles[style] = {"style": style, "style_label": T.STYLE_LABELS.get(style, style),
                             "status": "no_shares", "shares": 0, "families": 0,
                             "effective_families": 0, "threshold": None,
                             "weights": dict(WEIGHTS), "candidates": [],
                             "score_status_counts": {}}
            continue
        res = _score_style(shares, style, conn)
        passed = [c for c in res.pop("candidates", []) if c.get("dynamic_passed")]
        styles[style] = res
        all_candidates.extend(passed)
    _replay_downstream(conn, all_candidates, as_of)
    _fold_qualified(all_candidates)
    stage_counts = Counter()
    for c in all_candidates:
        stage_counts[str(c.get("stage") or "unknown")] += 1
    all_candidates.sort(key=lambda c: (
        -(float(c.get("composite")) if c.get("composite") is not None else -1e9),
        -(float(c.get("net_return_pct")) if c.get("net_return_pct") is not None else -1e9),
        str(c.get("fcode") or "")))
    excluded_base = 0
    try:
        excluded_base = conn.execute(
            "SELECT COUNT(*) FROM screen_run_input WHERE run_id=?"
            " AND style_code IN (?,?,?) AND COALESCE(percentile_pool,'')<>'investable'",
            (run_id, *T.ENHANCED_STYLES)).fetchone()[0]
    except Exception:                                        # noqa: BLE001
        excluded_base = 0
    # Keep the public payload bounded: dynamic-pass shares are the useful
    # research cohort; the style counts explain the full investable universe.
    payload = {
        "research_only": True, "status": "ok", "strategy": STRATEGY,
        "rule_version": STRATEGY, "computed_at": db.now_iso(),
        "run_id": run_id, "generation": run["generation"], "as_of": as_of,
        "formula_contract": run["formula_contract"],
        "screen_contract": run["screen_contract"],
        "params": {"weights": dict(WEIGHTS), "threshold_quantile": THRESHOLD_QUANTILE,
                   "min_families": MIN_FAMILIES, "windows": WINDOWS,
                   "window_days": WINDOW_DAYS, "cost_scenario": COST_SCENARIO,
                   "net_return": ("frozen 365d total_return_pct minus frozen 1y "
                                  "recurring + effective purchase + redemption_1y"),
                   "stability": ("4 consecutive 90d accumulated-NAV windows vs "
                                 "same-style effective-family median")},
        "styles": styles,
        "counts": {
            "investable_shares": len(rows),
            "base_gate_excluded_enhanced_shares": excluded_base,
            "effective_families": sum(s.get("effective_families", 0) for s in styles.values()),
            "dynamic_passed_shares": len(all_candidates),
            "dynamic_passed_families": len({c["family_id"] for c in all_candidates}),
            "manager_blocked": stage_counts["manager_blocked"],
            "risk_blocked": stage_counts["risk_blocked"],
            "holdings_violation": stage_counts["holdings_violation"],
            "holdings_pending": stage_counts["holdings_pending"],
            "downstream_qualified": stage_counts["downstream_qualified"],
            "research_candidates": stage_counts["research_candidate"],
            "family_folded": stage_counts["family_folded"],
            "risk_error": stage_counts["risk_error"],
        },
        "candidates": all_candidates,
    }
    _CACHE[run_id] = payload
    return payload


def clear_cache() -> None:
    _CACHE.clear()
