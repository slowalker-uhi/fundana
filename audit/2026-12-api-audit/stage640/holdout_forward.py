# -*- coding: utf-8 -*-
"""Stage 6.40 补证：按时间留出的新规则前瞻对照（只读，不写生产库）。

两部分：
A. 季度快照（fund_metric_snapshot 1095 日，2023-12-31..2026-09-30）：
   用 performance_v1 的同一 evaluate_candidates 代码，对快照横截面筛选；
   比较入选 / 全代表等权 / 同类等权的 90/180/365 日后续收益、回撤、换手、
   清盘合并与缺净值；2026-03-31 起为回撤上限冻结后的样本外留出。
   限制：分类/份额/费率/开放状态用当前表（非 PIT），快照无 comparability/
   basis_quality/unconfirmed_steps；2023-2025 快照早于 2025-12-31 上限校准日。
B. 冻结发布快照（2026-11-05..2026-12-21，21 个 legacy publication）：
   直接回放 screen_run_input 的冻结输入；比较新名单 vs 旧正式榜（稳健+增强）
   /旧 L9 / 旧八榜并集 / 同类等权的前瞻收益与回撤；记录换手、冻结申购状态
   与清盘合并。前瞻窗口最长约 31 个交易日（2026-11-05 → 2026-12-21）。
"""
from __future__ import annotations

import argparse
import json
import sqlite3
import statistics
from collections import Counter, defaultdict
from datetime import date, timedelta
from pathlib import Path

from fundana import forward as forward_mod
from fundana.screen import performance as P

DB = "file:/app/var/db/fundana.db?mode=ro&uri=true"
LATEST_NAV = "2026-12-21"


def _r(x, nd=4):
    if x is None:
        return None
    return round(float(x), nd)


def _median(vals):
    return statistics.median(vals) if vals else None


def _mean(vals):
    return (sum(vals) / len(vals)) if vals else None


RULE_REASONS = {
    "performance_category_too_small", "performance_annual_non_positive",
    "performance_annual_below_median", "performance_mdd_above_cap",
}


def _reps_from_decisions(decisions):
    """可比较代表 = 只有规则失败原因（或入选无原因）的候选；带数据/资格预排除原因的不是代表。"""
    return {c for c, d in decisions.items()
            if set(d.get("reasons") or []) <= RULE_REASONS}


def _eval(conn, cands, as_of):
    old = P._style_asof
    P._style_asof = lambda conn, as_of: {}
    try:
        return P.evaluate_candidates(conn, cands, as_of)
    finally:
        P._style_asof = old


def _load_meta(conn):
    names = {r["fcode"]: r["name"] for r in conn.execute("SELECT fcode, name FROM fund")}
    ident = {r["fcode"]: r["identity_status"]
             for r in conn.execute("SELECT fcode, identity_status FROM fund")}
    styles = {r["fcode"]: r["style_code"]
              for r in conn.execute("SELECT fcode, style_code FROM fund_style")}
    shares = {r["fcode"]: {"family_id": r["family_id"], "class_letter": r["class_letter"]}
              for r in conn.execute(
                  "SELECT fcode, family_id, class_letter FROM fund_share_class")}
    fees = {r["fcode"]: r["recurring_fee_pct"]
            for r in conn.execute("SELECT fcode, recurring_fee_pct FROM fund_profile")}
    locks = {r["fcode"]: r["lockup_type"]
             for r in conn.execute("SELECT fcode, lockup_type FROM fund_holding_policy")}
    life = {}
    for r in conn.execute(
            "SELECT fcode, status, effective_date, last_nav_date FROM fund_lifecycle"
            " WHERE status IN ('liquidated','merged')"):
        life[r["fcode"]] = {"status": r["status"],
                            "effective_date": str(r["effective_date"] or "")[:10],
                            "last_nav_date": str(r["last_nav_date"] or "")[:10]}
    return {"names": names, "ident": ident, "styles": styles, "shares": shares,
            "fees": fees, "locks": locks, "life": life}


def _snapshot_cands(conn, as_of, meta):
    rows = conn.execute(
        "SELECT fcode, annual_dec, mdd_dec, years, n_obs, end_date, start_date, computed_at"
        " FROM fund_metric_snapshot WHERE as_of=? AND period_days=1095", (as_of,)).fetchall()
    ends = Counter(str(r["end_date"])[:10] for r in rows
                   if r["annual_dec"] is not None and r["mdd_dec"] is not None and r["end_date"])
    decision_date = ends.most_common(1)[0][0] if ends else as_of
    cands = []
    for r in rows:
        code = r["fcode"]
        sh = meta["shares"].get(code) or {}
        m = {"annual_dec": r["annual_dec"], "mdd_dec": r["mdd_dec"],
             "years": r["years"], "n_obs": r["n_obs"], "end_date": r["end_date"],
             "start_date": r["start_date"], "computed_at": r["computed_at"]}
        cands.append({
            "fcode": code, "name": meta["names"].get(code),
            "identity_status": meta["ident"].get(code) or "ok",
            "family_id": sh.get("family_id") or code,
            "recurring_fee_pct": meta["fees"].get(code),
            "lockup_type": meta["locks"].get(code), "purchase_status": None,
            "style_code": meta["styles"].get(code) or "unknown",
            "metric_flags": [], "metrics": {1095: m},
        })
    return decision_date, cands


def _frozen_cands(conn, run_id, meta):
    rows = conn.execute(
        "SELECT * FROM screen_run_input WHERE run_id=? ORDER BY fcode", (run_id,)).fetchall()
    out = []
    for r in rows:
        try:
            metrics = {int(k): v for k, v in json.loads(r["metric_json"] or "{}").items()}
        except Exception:                                      # noqa: BLE001
            metrics = {}
        try:
            flags = json.loads(r["metric_flags_json"] or "[]")
        except Exception:                                      # noqa: BLE001
            flags = []
        out.append({
            "fcode": r["fcode"], "name": meta["names"].get(r["fcode"]),
            "identity_status": r["identity_status"],
            "estab_date": r["estab_date"], "family_id": r["family_id"],
            "asset_scale_billion": r["asset_scale_billion"],
            "share_scale_billion": r["share_scale_billion"],
            "recurring_fee_pct": r["recurring_fee_pct"],
            "purchase_fee_pct": r["purchase_fee_pct"],
            "max_sub_fee_pct": r["max_sub_fee_pct"],
            "has_discount": bool(r["has_discount"]),
            "manager_tenure_min_days": r["manager_tenure_min_days"],
            "effective_days": r["effective_days"], "lockup_type": r["lockup_type"],
            "buyable_state": r["buyable_state"], "purchase_status": r["purchase_status"],
            "nav_points": r["nav_points"], "freshness_days": r["freshness_days"],
            "gap_max_days": r["gap_max_days"], "style_code": r["style_code"],
            "metric_flags": flags, "metrics": metrics,
            "_old_layer": r["layer_reached"],
        })
    return out


def _nav_rows(conn, codes, start, end):
    """按 fcode 分块查 (start, end] 的净值行。"""
    out = defaultdict(list)
    codes = sorted(set(codes))
    for i in range(0, len(codes), 400):
        chunk = codes[i:i + 400]
        q = ("SELECT fcode, nav_date, unit_nav, acc_nav, growth_pct FROM fund_nav_daily"
             " WHERE fcode IN (%s) AND nav_date>? AND nav_date<=? ORDER BY fcode, nav_date"
             % ",".join("?" * len(chunk)))
        for r in conn.execute(q, (*chunk, start, end)):
            out[r["fcode"]].append({"nav_date": r["nav_date"], "unit_nav": r["unit_nav"],
                                    "acc_nav": r["acc_nav"], "growth_pct": r["growth_pct"]})
    return out


def _chain_map(nav_map, codes, target):
    out = {}
    for code in codes:
        rows = [r for r in nav_map.get(code, []) if r["nav_date"] <= target]
        if not rows:
            out[code] = {"total_pct": None, "mdd_pct": None, "reason": "no_nav_after_decision"}
            continue
        meta = {}
        total, mdd, _gap = forward_mod._chain(rows, meta=meta)
        if total is None:
            out[code] = {"total_pct": None, "mdd_pct": None,
                         "reason": ("unconfirmed_steps" if meta.get("unconfirmed_steps")
                                    else "no_return_series")}
        else:
            out[code] = {"total_pct": float(total),
                         "mdd_pct": None if mdd is None else float(mdd) * 100.0}
    return out


def _group_stats(codes, fwd):
    codes = list(codes)
    vals = [fwd[c]["total_pct"] for c in codes
            if c in fwd and fwd[c].get("total_pct") is not None]
    mdds = [fwd[c]["mdd_pct"] for c in codes
            if c in fwd and fwd[c].get("mdd_pct") is not None]
    return {
        "n": len(codes), "n_forward": len(vals), "missing": len(codes) - len(vals),
        "mean_return_pct": _r(_mean(vals)),
        "median_return_pct": _r(_median(vals)),
        "positive_rate": _r((sum(1 for v in vals if v > 0) / len(vals)) if vals else None),
        "mean_mdd_pct": _r(_mean(mdds)), "median_mdd_pct": _r(_median(mdds)),
        "worst_return_pct": _r(min(vals) if vals else None),
        "worst_mdd_pct": _r(max(mdds) if mdds else None),
    }


def _category_bench(selected, reps, decisions, fwd):
    by_style = defaultdict(list)
    for code in reps:
        st = (decisions.get(code) or {}).get("style_code")
        if st:
            by_style[st].append(code)
    cat_mean = {}
    for st, codes in by_style.items():
        vals = [fwd[c]["total_pct"] for c in codes
                if c in fwd and fwd[c].get("total_pct") is not None]
        mdds = [fwd[c]["mdd_pct"] for c in codes
                if c in fwd and fwd[c].get("mdd_pct") is not None]
        cat_mean[st] = {"return_pct": _mean(vals), "mdd_pct": _mean(mdds), "n": len(vals)}
    pairs = []
    for code in selected:
        st = (decisions.get(code) or {}).get("style_code")
        a = fwd.get(code) or {}
        b = cat_mean.get(st) or {}
        if a.get("total_pct") is None or b.get("return_pct") is None:
            continue
        pairs.append({
            "return_pct": a["total_pct"], "cat_return_pct": b["return_pct"],
            "excess_pct": a["total_pct"] - b["return_pct"],
            "mdd_pct": a.get("mdd_pct"), "cat_mdd_pct": b.get("mdd_pct"),
        })
    rets = [p["return_pct"] for p in pairs]
    cats = [p["cat_return_pct"] for p in pairs]
    exc = [p["excess_pct"] for p in pairs]
    mdds = [p["mdd_pct"] for p in pairs if p["mdd_pct"] is not None]
    cmdd = [p["cat_mdd_pct"] for p in pairs if p["cat_mdd_pct"] is not None]
    return {
        "n_pairs": len(pairs),
        "selected_mean_return_pct": _r(_mean(rets)),
        "category_mean_return_pct": _r(_mean(cats)),
        "mean_excess_pct": _r(_mean(exc)),
        "median_excess_pct": _r(_median(exc)),
        "beat_category_rate": _r((sum(1 for x in exc if x > 0) / len(exc)) if exc else None),
        "selected_mean_mdd_pct": _r(_mean(mdds)),
        "category_mean_mdd_pct": _r(_mean(cmdd)),
    }


def _turnover(prev, cur):
    if prev is None:
        return None
    inter = len(prev & cur)
    union = len(prev | cur)
    return {"prev_n": len(prev), "cur_n": len(cur), "retained": inter,
            "added": len(cur - prev), "removed": len(prev - cur),
            "jaccard": _r(inter / union if union else None),
            "replacement_rate": _r((len(cur - prev) / len(cur)) if cur else None)}


def quarterly(conn, meta):
    dates = [r["as_of"] for r in conn.execute(
        "SELECT DISTINCT as_of FROM fund_metric_snapshot WHERE period_days=1095"
        " ORDER BY as_of")]
    out = []
    prev_sel = None
    for snap_as_of in dates:
        decision_date, cands = _snapshot_cands(conn, snap_as_of, meta)
        calc = _eval(conn, cands, decision_date)
        decisions = calc["decisions"]
        selected = set(calc["selected_codes"])
        reps = _reps_from_decisions(decisions)
        targets = {}
        for h in (90, 180, 365):
            target = (date.fromisoformat(decision_date) + timedelta(days=h)).isoformat()
            if target <= LATEST_NAV:
                targets[str(h)] = target
        targets["to_latest"] = LATEST_NAV
        max_target = max(targets.values())
        nav_map = _nav_rows(conn, reps, decision_date, max_target)
        forward = {}
        for key, target in targets.items():
            fwd = _chain_map(nav_map, reps, target)
            groups = {
                "selected": _group_stats(selected, fwd),
                "reps": _group_stats(reps, fwd),
                "non_selected": _group_stats(reps - selected, fwd),
            }
            cat = _category_bench(selected, reps, decisions, fwd)
            # 生命周期事件与缺净值
            life_hits = [c for c in selected
                         if c in meta["life"] and decision_date < meta["life"][c]["effective_date"] <= target]
            life_reps = [c for c in reps
                         if c in meta["life"] and decision_date < meta["life"][c]["effective_date"] <= target]
            groups["category_matched"] = {
                "n": cat["n_pairs"], "mean_return_pct": cat["category_mean_return_pct"],
                "selected_mean_return_pct": cat["selected_mean_return_pct"],
                "mean_excess_pct": cat["mean_excess_pct"],
                "median_excess_pct": cat["median_excess_pct"],
                "beat_category_rate": cat["beat_category_rate"],
                "selected_mean_mdd_pct": cat["selected_mean_mdd_pct"],
                "category_mean_mdd_pct": cat["category_mean_mdd_pct"],
            }
            forward[key] = {
                "target": target,
                "groups": groups,
                "lifecycle_events_selected": len(life_hits),
                "lifecycle_events_reps": len(life_reps),
                "selected_missing_forward": groups["selected"]["missing"],
                "reps_missing_forward": groups["reps"]["missing"],
            }
        # 按风格的入选数
        sel_styles = Counter((decisions.get(c) or {}).get("style_code") for c in selected)
        phase = ("pre_calibration" if snap_as_of < "2025-12-31"
                 else "calibration_boundary" if snap_as_of == "2025-12-31"
                 else "post_calibration_holdout")
        out.append({
            "snapshot_as_of": snap_as_of, "decision_date": decision_date, "phase": phase,
            "universe_snapshot": len(cands),
            "eligible_reps": len(reps), "selected": len(selected),
            "selected_by_style": dict(sorted(sel_styles.items())),
            "category_stats": {k: {"n": v["n"], "median_annual_3y_pct": v["median_annual_3y_pct"],
                                   "mdd_cap_pct": v["mdd_cap_pct"]}
                               for k, v in calc["category_stats"].items()},
            "forward": forward,
            "turnover_vs_prev": _turnover(prev_sel, selected),
            "purchase_status_available": False,
            "purchase_note": ("fund_buyable_daily 最早 2026-10-31；本快照无历史申赎快照，"
                              "新规则也不以申购状态为准入，故不填 0、不推断。"),
        })
        prev_sel = selected
    return out


def _summarize_quarterly(rows):
    out = {}
    for phase in ("all", "pre_calibration", "calibration_boundary", "post_calibration_holdout"):
        sub = rows if phase == "all" else [r for r in rows if r["phase"] == phase]
        block = {"snapshots": len(sub)}
        for h in ("90", "180", "365"):
            hs = [r["forward"][h] for r in sub if h in r["forward"]]
            if not hs:
                continue
            def avg(key, grp="selected"):
                vals = [x["groups"][grp].get(key) for x in hs
                        if x["groups"][grp].get(key) is not None]
                return _r(_mean(vals))
            block[h] = {
                "n_snapshots": len(hs),
                "selected_mean_return_pct": avg("mean_return_pct"),
                "selected_median_return_pct": avg("median_return_pct"),
                "reps_mean_return_pct": avg("mean_return_pct", "reps"),
                "non_selected_mean_return_pct": avg("mean_return_pct", "non_selected"),
                "category_mean_return_pct": avg("mean_return_pct", "category_matched"),
                "mean_excess_vs_reps_pp": _r(
                    _mean([x["groups"]["selected"]["mean_return_pct"] - x["groups"]["reps"]["mean_return_pct"]
                           for x in hs if x["groups"]["selected"]["mean_return_pct"] is not None
                           and x["groups"]["reps"]["mean_return_pct"] is not None])),
                "mean_excess_vs_category_pp": _r(
                    _mean([x["groups"]["selected"]["mean_return_pct"]
                           - x["groups"]["category_matched"]["mean_return_pct"]
                           for x in hs if x["groups"]["selected"]["mean_return_pct"] is not None
                           and x["groups"]["category_matched"]["mean_return_pct"] is not None])),
                "selected_mean_mdd_pct": avg("mean_mdd_pct"),
                "reps_mean_mdd_pct": avg("mean_mdd_pct", "reps"),
                "selected_positive_rate": avg("positive_rate"),
                "mean_beat_category_rate": avg("beat_category_rate", "category_matched"),
                "mean_lifecycle_events_selected": _r(_mean(
                    [x["lifecycle_events_selected"] for x in hs])),
            }
        out[phase] = block
    return out


def frozen_publications(conn, meta):
    pubs = conn.execute(
        "SELECT p.generation, p.publication_id, p.run_id, p.nav_as_of, p.metric_as_of,"
        " p.screen_contract, r.business_date, r.created_at, r.published_count, r.formal_count"
        " FROM publication p JOIN screen_run r ON r.run_id=p.run_id"
        " WHERE p.status='committed' AND p.generation>=70"
        " AND p.screen_contract NOT LIKE 'screen-bond-v13-performance%'"
        " AND EXISTS (SELECT 1 FROM screen_run_input i WHERE i.run_id=p.run_id)"
        " ORDER BY p.nav_as_of, p.generation").fetchall()
    by_date = {}
    for r in pubs:
        by_date[str(r["nav_as_of"])[:10]] = r  # 同日取最大 generation
    dates = sorted(by_date)
    # 全局交易日历（用最新日期前有净值的日期）
    cal = [r[0] for r in conn.execute(
        "SELECT DISTINCT nav_date FROM fund_nav_daily WHERE nav_date>? AND nav_date<=?"
        " ORDER BY nav_date", (dates[0], LATEST_NAV))]
    out = []
    prev_new = prev_old = None
    for as_of in dates:
        r = by_date[as_of]
        run_id = r["run_id"]
        cands = _frozen_cands(conn, run_id, meta)
        picks = defaultdict(list)
        for x in conn.execute("SELECT board, fcode FROM screen_pick WHERE run_id=?", (run_id,)):
            picks[x["board"]].append(x["fcode"])
        old_formal = set(picks.get("bond_stable", [])) | set(picks.get("bond_enhanced", []))
        old_l9 = {x[0] for x in conn.execute(
            "SELECT fcode FROM screen_decision WHERE run_id=? AND layer_reached='L9'"
            " AND passed=1", (run_id,))}
        old_union = {c for v in picks.values() for c in v}
        # 早期冻结输入 metric_json 未保存 1095 的 end_date（Gen95/96/97）；performance_v1
        # 要求窗口末日等于筛选日，不能凭猜测补 end_date，故这些日期标记不可回放并排除汇总。
        metrics1095 = [(c["metrics"].get(1095) or {}) for c in cands]
        n_defined = sum(1 for m in metrics1095
                        if m.get("annual_dec") is not None and m.get("mdd_dec") is not None)
        n_end_match = sum(1 for m in metrics1095
                          if m.get("annual_dec") is not None and m.get("mdd_dec") is not None
                          and str(m.get("end_date") or "")[:10] == as_of)
        replayable = n_end_match > 0 and n_end_match >= max(100, int(0.5 * n_defined))
        if not replayable:
            out.append({
                "generation": r["generation"], "publication_id": r["publication_id"],
                "run_id": run_id, "business_date": r["business_date"], "as_of": as_of,
                "created_at": r["created_at"], "old_screen_contract": r["screen_contract"],
                "old_formal_n": len(old_formal), "old_l9_n": len(old_l9),
                "old_union_n": len(old_union), "published_count": r["published_count"],
                "replayable": False,
                "reason": "frozen_input_metric_missing_end_date",
                "n_defined_3y": n_defined, "n_end_match": n_end_match,
                "new_reps": None, "new_selected": None,
            })
            continue
        calc = _eval(conn, cands, as_of)
        decisions = calc["decisions"]
        selected = set(calc["selected_codes"])
        reps = _reps_from_decisions(decisions)
        involved = selected | reps | old_formal | old_l9 | old_union
        targets = {}
        after = [d for d in cal if d > as_of]
        for h in (5, 10, 20):
            if len(after) >= h:
                targets[str(h)] = after[h - 1]
        targets["to_latest"] = LATEST_NAV
        max_target = max(targets.values())
        nav_map = _nav_rows(conn, involved, as_of, max_target)
        forward = {}
        for key, target in targets.items():
            fwd = _chain_map(nav_map, involved, target)
            groups = {
                "new_selected": _group_stats(selected, fwd),
                "old_formal": _group_stats(old_formal, fwd),
                "old_l9": _group_stats(old_l9, fwd),
                "old_union": _group_stats(old_union, fwd),
                "reps": _group_stats(reps, fwd),
                "non_selected": _group_stats(reps - selected, fwd),
            }
            cat = _category_bench(selected, reps, decisions, fwd)
            groups["category_matched"] = {
                "n": cat["n_pairs"], "mean_return_pct": cat["category_mean_return_pct"],
                "selected_mean_return_pct": cat["selected_mean_return_pct"],
                "mean_excess_pct": cat["mean_excess_pct"],
                "median_excess_pct": cat["median_excess_pct"],
                "beat_category_rate": cat["beat_category_rate"],
                "selected_mean_mdd_pct": cat["selected_mean_mdd_pct"],
                "category_mean_mdd_pct": cat["category_mean_mdd_pct"],
            }
            life_new = [c for c in selected
                        if c in meta["life"] and as_of < meta["life"][c]["effective_date"] <= target]
            life_old = [c for c in old_formal
                        if c in meta["life"] and as_of < meta["life"][c]["effective_date"] <= target]
            forward[key] = {
                "target": target, "groups": groups,
                "lifecycle_events_new": len(life_new),
                "lifecycle_events_old_formal": len(life_old),
                "new_missing_forward": groups["new_selected"]["missing"],
                "old_missing_forward": groups["old_formal"]["missing"],
            }
        # 冻结申购状态
        cby = {c["fcode"]: c for c in cands}
        def _cnt(codes, field):
            return dict(Counter(str((cby.get(c) or {}).get(field)) for c in codes))
        new_purchase = {"purchase_status": _cnt(selected, "purchase_status"),
                        "buyable_state": _cnt(selected, "buyable_state")}
        old_purchase = {"purchase_status": _cnt(old_formal, "purchase_status"),
                        "buyable_state": _cnt(old_formal, "buyable_state")}
        out.append({
            "generation": r["generation"], "publication_id": r["publication_id"],
            "run_id": run_id, "business_date": r["business_date"], "as_of": as_of,
            "created_at": r["created_at"], "old_screen_contract": r["screen_contract"],
            "replayable": True,
            "n_defined_3y": n_defined, "n_end_match": n_end_match,
            "old_formal_n": len(old_formal), "old_l9_n": len(old_l9),
            "old_union_n": len(old_union), "published_count": r["published_count"],
            "new_reps": len(reps), "new_selected": len(selected),
            "overlap": {
                "new_in_old_formal": len(selected & old_formal),
                "new_in_old_l9": len(selected & old_l9),
                "new_in_old_union": len(selected & old_union),
                "old_formal_in_new": len(old_formal & selected),
                "old_l9_in_new": len(old_l9 & selected),
            },
            "selected_by_style": dict(sorted(Counter(
                (decisions.get(c) or {}).get("style_code") for c in selected).items())),
            "forward": forward,
            "new_purchase": new_purchase, "old_formal_purchase": old_purchase,
            "turnover_new_vs_prev": _turnover(prev_new, selected),
            "turnover_old_formal_vs_prev": _turnover(prev_old, old_formal),
        })
        prev_new, prev_old = selected, old_formal
    return out


def _summarize_frozen(rows):
    non_replayable = sum(1 for r in rows if r.get("replayable") is False)
    rows = [r for r in rows if r.get("replayable") is not False]
    out = {"snapshots": len(rows), "non_replayable": non_replayable}
    for h in ("5", "10", "20", "to_latest"):
        hs = [r for r in rows if h in r["forward"]]
        if not hs:
            continue
        def avg(group, key):
            vals = [r["forward"][h]["groups"][group].get(key) for r in hs
                    if r["forward"][h]["groups"][group].get(key) is not None]
            return _r(_mean(vals))
        out[h] = {
            "n_snapshots": len(hs),
            "new_selected_mean_return_pct": avg("new_selected", "mean_return_pct"),
            "old_formal_mean_return_pct": avg("old_formal", "mean_return_pct"),
            "old_l9_mean_return_pct": avg("old_l9", "mean_return_pct"),
            "reps_mean_return_pct": avg("reps", "mean_return_pct"),
            "category_mean_return_pct": avg("category_matched", "mean_return_pct"),
            "new_excess_vs_old_formal_pp": _r(_mean([
                r["forward"][h]["groups"]["new_selected"]["mean_return_pct"]
                - r["forward"][h]["groups"]["old_formal"]["mean_return_pct"]
                for r in hs if r["forward"][h]["groups"]["new_selected"]["mean_return_pct"] is not None
                and r["forward"][h]["groups"]["old_formal"]["mean_return_pct"] is not None])),
            "new_excess_vs_category_pp": _r(_mean([
                r["forward"][h]["groups"]["new_selected"]["mean_return_pct"]
                - r["forward"][h]["groups"]["category_matched"]["mean_return_pct"]
                for r in hs if r["forward"][h]["groups"]["new_selected"]["mean_return_pct"] is not None
                and r["forward"][h]["groups"]["category_matched"]["mean_return_pct"] is not None])),
            "new_mean_mdd_pct": avg("new_selected", "mean_mdd_pct"),
            "old_formal_mean_mdd_pct": avg("old_formal", "mean_mdd_pct"),
            "new_positive_rate": avg("new_selected", "positive_rate"),
            "old_formal_positive_rate": avg("old_formal", "positive_rate"),
            "new_beat_category_rate": avg("category_matched", "beat_category_rate"),
            "lifecycle_events_new": _r(_mean(
                [r["forward"][h]["lifecycle_events_new"] for r in hs])),
            "lifecycle_events_old_formal": _r(_mean(
                [r["forward"][h]["lifecycle_events_old_formal"] for r in hs])),
        }
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default=DB)
    ap.add_argument("--out", default="/tmp/holdout_forward_result.json")
    args = ap.parse_args()
    conn = sqlite3.connect(args.db, timeout=20)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA query_only=ON")
    meta = _load_meta(conn)
    q = quarterly(conn, meta)
    f = frozen_publications(conn, meta)
    out = {
        "stage": "6.40",
        "scope": "time-held-out forward comparison for performance_v1 (read-only)",
        "quarterly_snapshots": {
            "method": ("fund_metric_snapshot 1095日横截面 + performance.evaluate_candidates；"
                       "前瞻为决策日之后净值（forward._chain 精确链），90/180/365 为日历日；"
                       "分类/份额/费率/开放状态用当前表（非 PIT），快照无 comparability/basis 旗标；"
                       "2025-12-31 为回撤上限校准日，2026-03-31 起为样本外留出。"),
            "snapshots": q,
            "summary": _summarize_quarterly(q),
        },
        "frozen_publication_snapshots": {
            "method": ("2026-11-05..2026-12-21 共 21 个 legacy 冻结发布，逐日回放 "
                       "screen_run_input；前瞻为决策日之后净值（5/10/20 交易日与至 2026-12-21）；"
                       "旧正式榜=稳健+增强；旧 L9=layer_reached='L9' 且 passed=1；"
                       "旧八榜并集含观察/受限/新锐。"),
            "snapshots": f,
            "summary": _summarize_frozen(f),
        },
        "limitations": [
            "季度快照使用当前分类/份额/费率/开放状态，不是严格 PIT；2023-2025 快照早于 2025-12-31 回撤上限校准日，只能作描述性历史对照，不能当策略有效性的样本外证据。",
            "季度快照无 basis_quality/unconfirmed_steps/comparability 旗标，回放只复算数值/窗口/截止日规则；不能补证这些列。",
            "冻结发布快照的前瞻窗口最长约 31 个交易日（2026-11-05→2026-12-21），远未达到 30/90/180/365 天成熟前瞻；同一天多份发布只取最后一份 legacy 发布，避免同日修订重复计数。",
            "各快照前瞻窗口高度重叠，汇总均值不是独立样本；仅作方向性证据，不用于统计显著性验收。",
            "旧策略在 2026-11 之前没有冻结输入/不可 PIT 重建，故旧/新对照只在 21 个冻结发布快照上做；季度历史只比较新规则与同类等权/全代表等权。",
        ],
        "validation": {"production_mutated": False, "mature_forward_cohorts": 0,
                       "strategy_effective_claim": False},
    }
    Path(args.out).write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({
        "quarterly": out["quarterly_snapshots"]["summary"],
        "frozen": out["frozen_publication_snapshots"]["summary"],
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
