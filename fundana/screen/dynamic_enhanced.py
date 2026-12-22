"""Stage 6.39 research-only enhanced-bond dynamic admission (v2).

Fixes the Stage 6.38 v1 research defects without touching formal boards:
* one economic return chain (metrics.window/totalreturn) drives 365d return,
  same-window drawdown and the four non-overlapping 90d windows;
* net return uses the real 1万元/365日 cash-flow fee model
  (fees.model.net_return_decimal); recurring management/custody/sales fees are
  already accrued in NAV and are NOT subtracted a second time;
* event visibility is bounded by the run's as_of date (available_at);
* frozen inputs are used for the performance score, original 3-year history,
  scale source, manager tenure and (when present) frozen risk/holdings facts;
  current-input recomputation is explicitly labelled when frozen facts are
  unavailable;
* hard gates are independent of the performance score: original history_3y,
  scale_pit, enhanced absolute MDD caps (8%/8%/5%), manager, risk and
  holdings eligibility (including holdings_no_data / holdings_violation).

The strategy remains RESEARCH_ONLY; a dynamic pass is never a formal pick.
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
from ..fees.model import net_return_decimal
from ..metrics import contract as contract_mod
from ..metrics import engine as metrics_engine
from ..metrics import totalreturn
from ..metrics import window as window_mod

STRATEGY = "enhanced_dynamic_v2"
WEIGHTS = {"excess": 0.50, "drawdown": 0.30, "stability": 0.20}
MIN_FAMILIES = 30
THRESHOLD_QUANTILE = 0.50
WINDOWS = 4
WINDOW_DAYS = 365
COST_SCENARIO = "10000 CNY / 1 year (effective purchase fee + redemption_1y; recurring fees already in NAV)"
ABSOLUTE_MDD_LIMIT_PCT = {
    "bond_primary_enhanced": 8.0,
    "bond_secondary_enhanced": 8.0,
    "bond_convertible": 5.0,
}

STAGE_LABELS = {
    "below_dynamic_line": "未过同风格动态线",
    "missing_metric": "缺收益/风险证据",
    "missing_fee": "缺费用证据",
    "missing_window": "缺有效经济收益窗口",
    "history_3y_blocked": "原3年历史门阻断",
    "scale_pit_blocked": "规模时点证据阻断",
    "absolute_mdd_blocked": "绝对回撤上限阻断",
    "manager_blocked": "经理门阻断",
    "risk_blocked": "独立风险门阻断",
    "holdings_violation": "已知持仓超限",
    "holdings_pending": "持仓待核",
    "holdings_no_data": "无持仓数据",
    "downstream_qualified": "硬门通过（待家族折叠）",
    "research_candidate": "动态研究候选（家族代表）",
    "family_folded": "同家族折叠",
    "risk_error": "风险复核异常",
}

_CACHE: dict[tuple, dict[str, Any]] = {}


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
    """Frozen fee snapshot -> 1-year holding cost and net-return inputs.

    recurring_fee_pct is shown for total-cost comparison but is already accrued
    in NAV and is not subtracted from net return.  Missing fees are never zero.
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
    transaction = None
    if not missing:
        try:
            total = round(float(rec) + float(sub) + float(red), 4)
            transaction = round(float(sub) + float(red), 4)
        except (TypeError, ValueError):
            total = transaction = None
    return {
        "recurring_fee_pct": None if rec is None else round(float(rec), 4),
        "recurring_fee_note": "已在每日净值中计提，不重复从净收益扣除",
        "purchase_fee_pct": None if sub is None else round(float(sub), 4),
        "purchase_fee_source": sub_source,
        "redemption_1y_pct": None if red is None else round(float(red), 4),
        "transaction_cost_pct": transaction,
        "cost_1y_pct": total,
        "missing": missing,
        "scenario": COST_SCENARIO,
        "formula": "net=(1+R_nav)*(1-redemption)/(1+purchase)-1",
    }


def _cost_1y(row: dict[str, Any]) -> float | None:
    return _fee_breakdown(row).get("cost_1y_pct")


def _split_window_returns(dates: list[str], returns: list[float],
                          start: date, end: date) -> list[float] | None:
    """Split an economic daily-return series into 4 non-overlapping windows."""
    if len(dates) != len(returns) or len(returns) < WINDOWS * 2:
        return None
    out: list[float] = []
    for k in range(WINDOWS):
        left = start + timedelta(days=(WINDOW_DAYS * k) // WINDOWS)
        right = start + timedelta(days=(WINDOW_DAYS * (k + 1)) // WINDOWS)
        lo = left.isoformat()
        hi = right.isoformat()
        vals = [float(r) for d, r in zip(dates, returns) if lo < str(d)[:10] <= hi]
        if len(vals) < 2:
            return None
        wealth = 1.0
        for r in vals:
            wealth *= 1.0 + float(r)
        out.append((wealth - 1.0) * 100.0)
    return out


def _economic_chain(conn, code: str, as_of: str, formula_contract: str | None
                    ) -> dict[str, Any]:
    """One event-aware economic chain for 365d return, MDD and four windows."""
    try:
        end = date.fromisoformat(str(as_of)[:10])
    except (TypeError, ValueError):
        return {"valid": False, "reason": "invalid_as_of"}
    start = end - timedelta(days=WINDOW_DAYS)
    try:
        series = metrics_engine.load_series(conn, code, end.isoformat())
    except Exception as exc:                                 # noqa: BLE001
        return {"valid": False, "reason": "series_error:%s" % type(exc).__name__}
    if not series:
        return {"valid": False, "reason": "no_series"}
    event_error = None
    events: dict[str, tuple[float, float]] = {}
    try:
        events = totalreturn.load_events(conn, code, series[0].nav_date,
                                         end.isoformat(), as_of=end.isoformat())
    except Exception as exc:                                 # noqa: BLE001
        event_error = "%s: %s" % (type(exc).__name__, str(exc)[:100])
    try:
        win = window_mod.build_window(
            series, WINDOW_DAYS, end.isoformat(), coverage_grace_days=7,
            max_gap_days=14)
        precision = (not formula_contract
                     or formula_contract in contract_mod.PRECISION_RETURN_CONTRACTS)
        returns, basis, _proxy = window_mod.resolve_returns(
            win, win.anchor_row, events, precision=precision)
    except Exception as exc:                                 # noqa: BLE001
        return {"valid": False, "reason": "window_error:%s" % type(exc).__name__}
    fatal = [r for r in (win.reasons or []) if r.startswith(
        ("empty_window", "insufficient_points", "coverage_gap", "gap_exceeded"))]
    unconfirmed = int(getattr(win, "unconfirmed_steps", 0) or 0)
    rejected = bool(getattr(win, "distribution_model_rejected", False))
    if not returns or fatal or event_error or unconfirmed or rejected:
        reasons = list(fatal)
        if not returns:
            reasons.append("no_returns")
        if event_error:
            reasons.append("events_unavailable")
        if unconfirmed:
            reasons.append("unconfirmed_steps:%d" % unconfirmed)
        if rejected:
            reasons.append("distribution_model_rejected")
        return {"valid": False, "reason": ",".join(reasons[:4]),
                "reasons": reasons, "basis": basis}
    dates = [str(d)[:10] for d in (win.return_dates or [])]
    if len(dates) != len(returns):
        return {"valid": False, "reason": "return_dates_mismatch"}
    wealth = 1.0
    peak = 1.0
    mdd = 0.0
    for r in returns:
        wealth *= 1.0 + float(r)
        peak = max(peak, wealth)
        if peak > 0:
            mdd = min(mdd, wealth / peak - 1.0)
    total_return = (wealth - 1.0) * 100.0
    windows = _split_window_returns(dates, returns, start, end)
    return {
        "valid": windows is not None,
        "reason": None if windows is not None else "subwindow_insufficient",
        "return_pct": round(total_return, 6),
        "mdd_pct": round(abs(mdd) * 100.0, 6),
        "windows": [round(float(x), 6) for x in windows] if windows else None,
        "basis": basis,
        "n_obs": len(returns),
        "event_error": event_error,
        "events_applied": int(getattr(win, "events_applied", 0) or 0),
        "unconfirmed_steps": unconfirmed,
        "distribution_inferred_rows": int(getattr(win, "distribution_inferred_rows", 0) or 0),
        "win_reasons": list(win.reasons or []),
        "start": start.isoformat(),
        "end": end.isoformat(),
        "source": "metrics.window+totalreturn (as_of bounded, available_at events)",
    }


def _family_key(row: dict[str, Any]) -> str:
    return str(row.get("family_id") or row["fcode"])


def _load_rows(conn, run_id: str, as_of: str, formula_contract: str | None
               ) -> list[dict[str, Any]]:
    rows = conn.execute(
        "SELECT i.*, f.name, d.thresholds_json, d.reason_codes_json, d.risk_json,"
        " d.layer_reached AS frozen_layer, d.passed AS frozen_passed"
        " FROM screen_run_input i JOIN fund f ON f.fcode=i.fcode"
        " LEFT JOIN screen_decision d ON d.run_id=i.run_id AND d.fcode=i.fcode"
        " WHERE i.run_id=? AND i.percentile_pool='investable'"
        " AND i.style_code IN (?,?,?) ORDER BY i.style_code, i.fcode",
        (run_id, *T.ENHANCED_STYLES)).fetchall()
    out = []
    for r in rows:
        d = dict(r)
        d["_metric"] = _j(d.get("metric_json"), {})
        d["_fees"] = _fee_breakdown(d)
        d["_fee_ok"] = not d["_fees"].get("missing")
        d["_total_cost"] = d["_fees"].get("cost_1y_pct")
        d["_transaction_cost"] = d["_fees"].get("transaction_cost_pct")
        chain = _economic_chain(conn, d["fcode"], as_of, formula_contract)
        d["_chain"] = chain
        d["_chain_valid"] = bool(chain.get("valid"))
        frozen = (d["_metric"].get("365") or {})
        d["_frozen_return"] = frozen.get("total_return_pct")
        d["_frozen_mdd"] = (None if frozen.get("mdd_dec") is None
                            else float(frozen["mdd_dec"]) * 100.0)
        d["_return"] = chain.get("return_pct") if d["_chain_valid"] else None
        d["_mdd"] = chain.get("mdd_pct") if d["_chain_valid"] else None
        d["_windows"] = chain.get("windows") if d["_chain_valid"] else None
        if d["_chain_valid"] and d["_fee_ok"] and d["_return"] is not None:
            try:
                d["_net_return"] = round(100.0 * net_return_decimal(
                    float(d["_return"]),
                    float(d["_fees"]["purchase_fee_pct"]),
                    float(d["_fees"]["redemption_1y_pct"])), 6)
            except (TypeError, ValueError):
                d["_net_return"] = None
        else:
            d["_net_return"] = None
        th = _j(d.get("thresholds_json"), {})
        fx = (th.get("fixed_or_admission") or {}) if isinstance(th, dict) else {}
        hist = fx.get("history_3y")
        cov = _j(d.get("coverage_json"), {})
        d["_history_3y_ok"] = bool(
            hist.get("pass") if isinstance(hist, dict)
            else cov.get("is_full_3y"))
        sp = fx.get("scale_pit")
        d["_scale_pit_ok"] = bool(
            sp.get("pass") if isinstance(sp, dict)
            else (d.get("scale_source") == "scale_history_asof"))
        d["_absolute_mdd_limit"] = ABSOLUTE_MDD_LIMIT_PCT.get(d["style_code"], 8.0)
        d["_absolute_mdd_ok"] = bool(
            d["_mdd"] is not None and d["_mdd"] <= d["_absolute_mdd_limit"] + 1e-9)
        d["_frozen_relative_mdd_pass"] = (
            fx.get("mdd", {}).get("pass") if isinstance(fx.get("mdd"), dict) else None)
        out.append(d)
    return out


def _representatives(shares: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """One valid, cost-cheapest share per family (ties by fcode)."""
    groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for s in shares:
        if not s.get("_chain_valid") or not s.get("_fee_ok"):
            continue
        if s.get("_return") is None or s.get("_mdd") is None or s.get("_windows") is None:
            continue
        if s.get("_net_return") is None or s.get("_total_cost") is None:
            continue
        if s.get("buyable_state") not in (None, "confirmed_yes"):
            continue
        if "暂停" in str(s.get("purchase_status") or ""):
            continue
        groups[_family_key(s)].append(s)
    reps = []
    for fam, members in groups.items():
        reps.append(min(members, key=lambda s: (float(s["_total_cost"]), str(s["fcode"]))))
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
    for k in range(WINDOWS):
        vals = [s["_windows"][k] for s in reps if s["_windows"] and s["_windows"][k] is not None]
        window_medians[str(k)] = statistics.median(vals) if vals else None
    for s in reps:
        net = float(s["_net_return"])
        mdd = float(s["_mdd"])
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
    candidates = []
    status_counts: Counter[str] = Counter()
    for s in shares:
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
            "purchase_status": s.get("purchase_status"),
            "buyable_state": s.get("buyable_state"),
            "cost_1y_pct": s.get("_total_cost"),
            "transaction_cost_pct": s.get("_transaction_cost"),
            "fee_evidence": fees,
            "absolute_return_pct": (None if s.get("_return") is None
                                    else round(float(s["_return"]), 4)),
            "frozen_return_pct": (None if s.get("_frozen_return") is None
                                  else round(float(s["_frozen_return"]), 4)),
            "mdd_pct": (None if s.get("_mdd") is None else round(float(s["_mdd"]), 4)),
            "frozen_mdd_pct": (None if s.get("_frozen_mdd") is None
                               else round(float(s["_frozen_mdd"]), 4)),
            "threshold": threshold,
            "threshold_tie_count": len(tied),
            "research_only": True,
            "history_3y_ok": bool(s.get("_history_3y_ok")),
            "scale_pit_ok": bool(s.get("_scale_pit_ok")),
            "absolute_mdd_limit_pct": s.get("_absolute_mdd_limit"),
            "absolute_mdd_ok": bool(s.get("_absolute_mdd_ok")),
            "frozen_relative_mdd_pass": s.get("_frozen_relative_mdd_pass"),
            "window_evidence": {
                "valid": bool(s.get("_chain_valid")),
                "reason": (s.get("_chain") or {}).get("reason"),
                "basis": (s.get("_chain") or {}).get("basis"),
                "n_obs": (s.get("_chain") or {}).get("n_obs"),
                "events_applied": (s.get("_chain") or {}).get("events_applied"),
                "start": (s.get("_chain") or {}).get("start"),
                "end": (s.get("_chain") or {}).get("end"),
                "source": (s.get("_chain") or {}).get("source"),
            },
        }
        if (not s.get("_chain_valid") or s.get("_windows") is None
                or s.get("_return") is None or s.get("_mdd") is None):
            status_counts["missing_window"] += 1
            base.update({"status": "missing_window",
                         "reason": "有效经济收益窗口不可用：" + str((s.get("_chain") or {}).get("reason") or "unknown"),
                         "composite": None, "excess_pct": None, "stability": None,
                         "dynamic_passed": False})
            candidates.append(base)
            continue
        if not s.get("_fee_ok") or s.get("_net_return") is None:
            status_counts["missing_fee"] += 1
            base.update({"status": "missing_fee",
                         "reason": "缺 1 年费用证据：" + "、".join(fees.get("missing") or []),
                         "composite": None, "excess_pct": None, "stability": None,
                         "dynamic_passed": False})
            candidates.append(base)
            continue
        net = float(s["_net_return"])
        excess = net - med_net
        mdd = float(s["_mdd"])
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


def _frozen_manager(row: dict[str, Any]) -> tuple[bool, list[str], dict[str, Any]]:
    """Manager gate from frozen tenure + frozen reason evidence (no current profile)."""
    reasons = _j(row.get("reason_codes_json"), [])
    career = None
    for reason in reasons:
        if isinstance(reason, str) and reason.startswith("manager_career_below_"):
            try:
                career = int(reason.rsplit(":", 1)[1].rstrip("d"))
            except (ValueError, IndexError):
                career = None
    blocked, why = screen_engine.manager_gate(
        {"manager_tenure_min_days": row.get("manager_tenure_min_days"),
         "manager_career_min_days": career},
        T.MANAGER_CAREER_MIN_DAYS, T.MANAGER_CAREER_REQUIRE_KNOWN,
        T.MANAGER_TENURE_MIN_DAYS, T.MANAGER_TENURE_REQUIRE_KNOWN)
    return bool(blocked), why, {
        "career_min_days": career,
        "career_source": "frozen_reason" if career is not None else "unavailable_frozen",
        "tenure_min_days": row.get("manager_tenure_min_days"),
    }


def _risk_facts(conn, c: dict[str, Any], as_of: str) -> dict[str, Any]:
    """Use frozen risk/holdings facts when present; otherwise mark recomputation."""
    row = c.get("_row") or {}
    risk = _j(row.get("risk_json"), {})
    if isinstance(risk, dict) and risk.get("holdings_eligibility"):
        return {"risk": risk, "source": "frozen_decision"}
    try:
        risk = risk_gate.assess(conn, c["fcode"], c["style_code"], as_of,
                                name=c.get("name"))
        elig, _hold = screen_engine._holdings_gate(
            conn, c["fcode"], c["style_code"], as_of, risk)
        risk = dict(risk)
        risk["holdings_eligibility"] = elig
        return {"risk": risk, "source": "current_input_recomputed"}
    except Exception as exc:                                 # noqa: BLE001
        return {"risk": None, "source": "error",
                "error": "%s: %s" % (type(exc).__name__, str(exc)[:120])}


def _classify_downstream(risk_blocked: bool, holdings_state: str | None,
                         qualified: bool | None = None) -> tuple[str, str]:
    """Map risk/holdings facts to a single research stage label.

    Holdings violation is always explicit; holdings_no_data is not qualified.
    """
    if holdings_state == "holdings_violation":
        return "holdings_violation", STAGE_LABELS["holdings_violation"]
    if risk_blocked:
        return "risk_blocked", STAGE_LABELS["risk_blocked"]
    if holdings_state == "holdings_no_data":
        return "holdings_no_data", STAGE_LABELS["holdings_no_data"]
    if holdings_state == "holdings_unknown":
        return "holdings_pending", STAGE_LABELS["holdings_pending"]
    if qualified is False:
        return "holdings_pending", STAGE_LABELS["holdings_pending"]
    return "downstream_qualified", STAGE_LABELS["downstream_qualified"]


def _replay_downstream(conn, candidates: list[dict[str, Any]], as_of: str) -> None:
    """Apply independent hard gates after the dynamic performance line."""
    for c in candidates:
        if not c.get("dynamic_passed"):
            c.setdefault("hard_gate_blocked", False)
            c.setdefault("stage", c.get("status") or "below_dynamic_line")
            c.setdefault("stage_label", STAGE_LABELS.get(c["stage"], c["stage"]))
            continue
        c["hard_gate_blocked"] = False
        c["hard_gate_reasons"] = []
        if not c.get("history_3y_ok", True):
            c["hard_gate_blocked"] = True
            c["hard_gate_reasons"].append("history_3y")
            c.update({"stage": "history_3y_blocked",
                      "stage_label": STAGE_LABELS["history_3y_blocked"]})
            continue
        if not c.get("scale_pit_ok", True):
            c["hard_gate_blocked"] = True
            c["hard_gate_reasons"].append("scale_pit")
            c.update({"stage": "scale_pit_blocked",
                      "stage_label": STAGE_LABELS["scale_pit_blocked"]})
            continue
        if not c.get("absolute_mdd_ok", True):
            c["hard_gate_blocked"] = True
            c["hard_gate_reasons"].append("absolute_mdd")
            c.update({"stage": "absolute_mdd_blocked",
                      "stage_label": STAGE_LABELS["absolute_mdd_blocked"]})
            continue
        row = c.get("_row") or {}
        mgr_blocked, mgr_reasons, mgr_meta = _frozen_manager(row)
        c["manager_blocked"] = bool(mgr_blocked)
        c["manager_reasons"] = mgr_reasons
        c["manager_evidence"] = mgr_meta
        if mgr_blocked:
            c["hard_gate_blocked"] = True
            c["hard_gate_reasons"].append("manager")
            c.update({"stage": "manager_blocked",
                      "stage_label": STAGE_LABELS["manager_blocked"]})
            continue
        facts = _risk_facts(conn, c, as_of)
        c["risk_evidence_source"] = facts.get("source")
        risk = facts.get("risk")
        if risk is None:
            c["hard_gate_blocked"] = True
            c["hard_gate_reasons"].append("risk_error")
            c.update({"stage": "risk_error", "stage_label": STAGE_LABELS["risk_error"],
                      "reason": facts.get("error") or "risk unavailable"})
            continue
        hel = risk.get("holdings_eligibility") or {}
        summary = risk.get("summary") or {}
        hs = str(hel.get("state") or "")
        viol = list(hel.get("violated_constraints") or summary.get("holdings_violated_constraints") or [])
        unk = list(hel.get("unknown_constraints") or summary.get("holdings_unknown_constraints") or [])
        limited = list(hel.get("limited_constraints") or summary.get("holdings_limited_constraints") or [])
        qualified = hel.get("qualified")
        risk_blocked = bool(summary.get("blocked"))
        c["holdings_state"] = hs
        c["holdings_label"] = hel.get("label")
        c["holdings_qualified"] = qualified
        c["unknown_constraints"] = unk
        c["violated_constraints"] = viol
        c["limited_constraints"] = limited
        c["holdings_constraints"] = hel.get("constraints") or []
        c["risk_blocked"] = risk_blocked
        c["risk_blocked_flags"] = list(summary.get("blocked_flags") or [])
        c["risk_status"] = summary.get("status")
        c["risk_holdings_overlap_violation"] = bool(risk_blocked and (viol or hs == "holdings_violation"))
        c["report_period"] = hel.get("report_period")
        c["scope"] = hel.get("holdings_scope")
        c["coverage_pct"] = hel.get("holdings_coverage_pct")
        if viol or hs == "holdings_violation":
            c["hard_gate_blocked"] = True
            c["hard_gate_reasons"].append("holdings_violation")
            c.update({"stage": "holdings_violation",
                      "stage_label": STAGE_LABELS["holdings_violation"]})
        else:
            stage, label = _classify_downstream(risk_blocked, hs, qualified)
            c.update({"stage": stage, "stage_label": label})
            if stage != "downstream_qualified":
                c["hard_gate_blocked"] = True
                c["hard_gate_reasons"].append(stage)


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
    run = conn.execute(
        "SELECT r.run_id, r.nav_as_of, r.metric_as_of, r.formula_contract,"
        " r.screen_contract, r.created_at, p.generation"
        " FROM screen_run r LEFT JOIN publication p ON p.run_id=r.run_id"
        " WHERE r.run_id=?", (run_id,)).fetchone()
    if run is None:
        return {"research_only": True, "status": "unknown_run", "run_id": run_id}
    as_of = str(run["metric_as_of"] or run["nav_as_of"] or "")[:10]
    key = (run_id, STRATEGY, as_of, run["formula_contract"], run["screen_contract"],
           json.dumps(WEIGHTS, sort_keys=True))
    if key in _CACHE:
        return _CACHE[key]
    rows = _load_rows(conn, run_id, as_of, run["formula_contract"])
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
        passed = []
        for c in res.pop("candidates", []):
            if c.get("dynamic_passed"):
                c["_row"] = next((s for s in shares if str(s["fcode"]) == c["fcode"]), {})
                passed.append(c)
        styles[style] = res
        all_candidates.extend(passed)
    _replay_downstream(conn, all_candidates, as_of)
    pre_fold_qualified = sum(1 for c in all_candidates if c.get("stage") == "downstream_qualified")
    _fold_qualified(all_candidates)
    for c in all_candidates:
        c.pop("_row", None)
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
    overlap = sum(1 for c in all_candidates
                  if c.get("risk_holdings_overlap_violation"))
    payload = {
        "research_only": True, "status": "ok", "strategy": STRATEGY,
        "rule_version": STRATEGY, "computed_at": db.now_iso(),
        "run_id": run_id, "generation": run["generation"], "as_of": as_of,
        "formula_contract": run["formula_contract"],
        "screen_contract": run["screen_contract"],
        "context": {
            "run_id": run_id, "generation": run["generation"],
            "as_of": as_of, "run_created_at": run["created_at"],
            "formula_contract": run["formula_contract"],
            "screen_contract": run["screen_contract"],
            "strategy": STRATEGY,
            "input_source": "screen_run_input + metrics.window/totalreturn (as_of bounded) + frozen decision facts",
            "pit_status": "research_as_of_bounded; strict per-field replay separate",
        },
        "params": {
            "weights": dict(WEIGHTS), "threshold_quantile": THRESHOLD_QUANTILE,
            "min_families": MIN_FAMILIES, "windows": WINDOWS,
            "window_days": WINDOW_DAYS, "cost_scenario": COST_SCENARIO,
            "net_return": "100*net_return_decimal(365d economic NAV return, purchase_fee_pct, redemption_1y_pct); recurring fees already in NAV",
            "stability": "4 consecutive 90d subwindows of the same economic daily-return chain vs same-style family median",
            "hard_gates": ["history_3y", "scale_pit", "absolute_mdd", "manager",
                           "risk", "holdings"],
            "absolute_mdd_limits_pct": dict(ABSOLUTE_MDD_LIMIT_PCT),
        },
        "styles": styles,
        "counts": {
            "investable_shares": len(rows),
            "base_gate_excluded_enhanced_shares": excluded_base,
            "effective_families": sum(s.get("effective_families", 0) for s in styles.values()),
            "dynamic_passed_shares": len(all_candidates),
            "dynamic_passed_families": len({c["family_id"] for c in all_candidates}),
            "history_3y_blocked": stage_counts["history_3y_blocked"],
            "scale_pit_blocked": stage_counts["scale_pit_blocked"],
            "absolute_mdd_blocked": stage_counts["absolute_mdd_blocked"],
            "manager_blocked": stage_counts["manager_blocked"],
            "risk_blocked": stage_counts["risk_blocked"],
            "holdings_violation": stage_counts["holdings_violation"],
            "holdings_pending": stage_counts["holdings_pending"],
            "holdings_no_data": stage_counts["holdings_no_data"],
            "holdings_violation_overlap_risk_blocked": overlap,
            "downstream_qualified_pre_fold": pre_fold_qualified,
            "research_candidates": stage_counts["research_candidate"],
            "family_folded": stage_counts["family_folded"],
            "risk_error": stage_counts["risk_error"],
            "below_dynamic_line": sum(s.get("score_status_counts", {}).get("below_dynamic_line", 0)
                                      for s in styles.values()),
            "missing_fee": sum(s.get("score_status_counts", {}).get("missing_fee", 0)
                               for s in styles.values()),
            "missing_window": sum(s.get("score_status_counts", {}).get("missing_window", 0)
                                  for s in styles.values()),
        },
        "candidates": all_candidates,
    }
    _CACHE[key] = payload
    return payload


def clear_cache() -> None:
    _CACHE.clear()
