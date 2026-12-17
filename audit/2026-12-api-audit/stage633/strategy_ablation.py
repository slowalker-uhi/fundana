# -*- coding: utf-8 -*-
"""Stage 6.33 策略消融（只读，不改生产）。

与 Stage 6.32 的区别：
* 稳健实验只取真实到达 L6C 且仅 composite 固定线失败的候选；
* 增强实验只取真实到达 L6E 且仅 strict_overlay 失败的候选；
* 使用冻结阈值与生产 apply_dynamic / dynamic_gate 真实回放，不硬编码结论；
* 下游仍经过经理门、持仓证据与独立风险门；结果仅 RESEARCH_ONLY。
"""
from __future__ import annotations

import json
import sqlite3
from collections import Counter

DB = "file:/app/var/db/fundana.db?mode=ro&uri=true"


def main() -> None:
    c = sqlite3.connect(DB, timeout=15)
    c.row_factory = sqlite3.Row
    c.execute("pragma query_only=on")
    c.execute("pragma temp_store=memory")
    pub = c.execute("SELECT generation, run_id, publication_id FROM publication"
                    " WHERE status='committed' ORDER BY generation DESC LIMIT 1").fetchone()
    run_id = pub["run_id"]
    sr = c.execute("SELECT batch_id, business_date FROM screen_run WHERE run_id=?",
                   (run_id,)).fetchone()
    batch = c.execute("SELECT baseline_run_id FROM screen_batch WHERE batch_id=?",
                      (sr["batch_id"],)).fetchone()
    prev_run = batch["baseline_run_id"] if batch else None
    prev_codes = {r[0] for r in c.execute(
        "SELECT fcode FROM screen_pick WHERE run_id=? AND board IN ('bond_stable','bond_enhanced')",
        (prev_run,))} if prev_run else set()

    from fundana import holdings_evidence as H, risk_gate
    from fundana.screen import engine as E, thresholds as T

    dyn = E.load_frozen(c, sr["batch_id"])
    rows = [dict(r) for r in c.execute(
        "SELECT d.fcode, d.layer_reached, d.passed, d.reason_codes_json, d.style_code,"
        " d.thresholds_json, d.scores_json, d.risk_json, i.metric_json, i.pcts_json,"
        " i.family_id, i.company_name, f.name, i.manager_tenure_min_days,"
        " i.estab_date, i.buyable_state, i.purchase_status, i.asset_scale_billion,"
        " i.share_scale_billion, i.recurring_fee_pct, i.purchase_fee_pct,"
        " i.max_sub_fee_pct, i.has_discount, i.effective_days, i.lockup_type,"
        " i.metric_flags_json"
        " FROM screen_decision d JOIN screen_run_input i USING(run_id, fcode)"
        " JOIN fund f USING(fcode) WHERE d.run_id=?", (run_id,))]

    out = {"generation": pub["generation"], "run_id": run_id, "batch_id": sr["batch_id"],
           "baseline_run_id": prev_run, "baseline_incumbents": sorted(prev_codes),
           "frozen_thresholds_loaded": bool(dyn), "validation": {
               "scope": "current_snapshot_only", "ic_ci": None, "dsr": None,
               "status": "RESEARCH_ONLY",
               "note": "单截面回放；未做历史滚动样本外、IC 置信区间与 DSR"}}

    # 稳健 A：真实 L6C，仅 composite 固定线失败
    a = Counter()
    a_cases = []
    for r in rows:
        if r["style_code"] not in T.STABLE_STYLES or r["layer_reached"] != "L6C":
            continue
        th = json.loads(r["thresholds_json"] or "{}")
        ch = th.get("fixed_or_admission") or th
        fails = [k for k, v in ch.items() if isinstance(v, dict) and k != "dynamic"
                 and not v.get("pass")]
        if fails != ["composite"]:
            continue
        a["fixed_composite_only_fail"] += 1
        comp = float((json.loads(r["scores_json"] or "{}")).get("composite") or 0)
        a["family_count"] += 0  # placeholder replaced below
        if 60 <= comp < 62:
            a["composite_60_62"] += 1
        if comp < 55:
            a["composite_lt_55"] += 1
        if dyn:
            cand = {"fcode": r["fcode"], "style_code": r["style_code"],
                    "metrics": {int(k): v for k, v in json.loads(r["metric_json"] or "{}").items()},
                    "recurring_fee_pct": r["recurring_fee_pct"],
                    "purchase_fee_pct": r["purchase_fee_pct"],
                    "max_sub_fee_pct": r["max_sub_fee_pct"],
                    "has_discount": bool(r["has_discount"])}
            sc = json.loads(r["scores_json"] or "{}")
            dc = E.apply_dynamic(cand, sc, dyn, incumbent=r["fcode"] in prev_codes)
            ok, why, dims = E.dynamic_gate(dc, "composite_and_k_of_n",
                                           int(T.DYNAMIC_MIN_DIMENSIONS_PASSED))
            a["dynamic_evaluated"] += 1
            a["dynamic_except_composite_dimensions_ge_k"] += int(dims >=
                                                               int(T.DYNAMIC_MIN_DIMENSIONS_PASSED))
            if ok:
                a["would_pass_dynamic"] += 1
                a_cases.append({"fcode": r["fcode"], "composite": comp,
                                "failed": why})
            else:
                a["would_still_fail_dynamic"] += 1
        else:
            a["dynamic_unavailable"] += 1
    a["family_count"] = len({r["family_id"] or r["fcode"] for r in rows
                             if r["style_code"] in T.STABLE_STYLES
                             and r["layer_reached"] == "L6C"
                             and [k for k, v in (((lambda t: t.get("fixed_or_admission") or t)(
                                 json.loads(r["thresholds_json"] or "{}"))).items())
                                  if isinstance(v, dict) and k != "dynamic" and not v.get("pass")] == ["composite"]})
    out["experiment_a"] = dict(a)
    out["experiment_a"]["would_pass_dynamic_samples"] = a_cases[:20]

    # 增强 B：真实 L6E，仅 strict_overlay 失败
    b = Counter()
    b_values = Counter()
    b_pass_downstream = 0
    b_families, b_pass_families = set(), set()
    b_block = Counter()
    for r in rows:
        if r["style_code"] not in T.ENHANCED_STYLES or r["layer_reached"] != "L6E":
            continue
        th = json.loads(r["thresholds_json"] or "{}")
        ch = th.get("fixed_or_admission") or {}
        fails = [k for k, v in ch.items() if isinstance(v, dict) and not v.get("pass")]
        if fails != ["strict_overlay"]:
            continue
        ov = ch.get("strict_overlay") or {}
        val = ov.get("value")
        b["strict_overlay_only_fail"] += 1
        b_values[str(val)] += 1
        fam = r["family_id"] or r["fcode"]
        b_families.add(fam)
        if isinstance(val, (int, float)) and val >= 4:
            b["would_enter_admission_if_min_4"] += 1
            b_pass_families.add(fam)
            cand = {**r, "metrics": {int(k): v for k, v in
                                     json.loads(r["metric_json"] or "{}").items()}}
            mgr_block, mgr_reasons = E.manager_gate(
                cand, int(T.MANAGER_CAREER_MIN_DAYS), False,
                T.MANAGER_TENURE_MIN_DAYS, False)
            risk = risk_gate.assess(c, r["fcode"], r["style_code"],
                                    "2026-12-16", name=r["name"])
            elig = H.eligibility(c, r["fcode"], "2026-12-16", kind=risk_gate.bond_kind,
                                 limits=E._holdings_limits(r["style_code"], conn=c,
                                                           code=r["fcode"], name=r["name"]))
            blocked = []
            if mgr_block:
                blocked.append("manager")
            if risk["summary"]["blocked"]:
                blocked.append("risk")
            if not elig["qualified"]:
                blocked.append("holdings:" + str(elig.get("state")))
            if blocked:
                b_block[",".join(blocked)] += 1
            else:
                b_pass_downstream += 1
        if isinstance(val, (int, float)) and val >= 5:
            b["current_min_5_pass"] += 1
    out["experiment_b"] = {
        **dict(b), "strict_value_distribution": dict(sorted(b_values.items())),
        "families": len(b_families), "would_enter_families_if_min_4": len(b_pass_families),
        "would_pass_downstream_if_min_4": b_pass_downstream,
        "downstream_blockers_for_min4": dict(b_block),
        "downstream_not_reevaluated": False,
        "note": "L6E 仅 strict_overlay 失败；下游按当前 manager/holdings/risk 真实复核",
    }
    # 正式榜单家族/公司折叠未在本次消融重放，明确标注。
    out["limitations"] = ["未重放 family/company 展示折叠",
                          "未改变正式阈值，不构成策略晋级依据"]
    print(json.dumps(out, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
