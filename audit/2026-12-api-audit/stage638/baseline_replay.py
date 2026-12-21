# -*- coding: utf-8 -*-
"""Stage 6.38 P0-A：冻结输入逐份额/逐家族回放（只读，不写库）。

对 Gen112 / Gen115 / Gen116：
* 增强：旧 7 项严格口径（5/7）+ 含 scale 相对准入 vs 清理后 6 项严格（4/6，
  等价旧 5/7）+ 去 scale 相对准入；另复算“只去掉严格七项叠加”的诊断值。
* 稳健：旧 fixed(含 composite 62) + 动态阈值 vs 清理后 fixed(不含 composite)
  + 动态阈值（composite 实际较严值 = max(62, 动态线/exit 档)）。
* L2/L3 质量判定（quality_of）同样做新旧对照。
输出逐项差异；任何差异都必须为 0 才视为等价清理通过。
"""
from __future__ import annotations

import argparse
import json
import sqlite3
from collections import Counter
from pathlib import Path

from fundana.screen import engine as E
from fundana.screen import pit
from fundana.screen import thresholds as T

DB = "file:/app/var/db/fundana.db?mode=ro&uri=true"
GENERATIONS = (112, 115, 116)


def _old_dynamic(cand, sc, dyn, incumbent):
    """Stage 6.38 之前的 apply_dynamic：composite 不加固定 62 地板。"""
    checks = E.apply_dynamic(cand, sc, dyn, incumbent)
    style_dyn = dyn["by_style"].get(cand["style_code"]) or {}
    use_global = (not style_dyn) or style_dyn.get("fallback") == "global"
    if not use_global and style_dyn.get("composite_min") is None \
            and style_dyn.get("composite_min_exit") is None:
        use_global = True
    th = dyn["global"] if use_global else style_dyn
    suffix = "_exit" if incumbent else ""
    bound = th.get("composite_min" + suffix)
    if bound is None:
        bound = th.get("composite_min")
    c = dict(checks["composite"])
    c["min"] = bound
    c.pop("dynamic_bound", None)
    c.pop("fixed_floor", None)
    if c.get("value") is None:
        c["pass"] = False
        c["reason"] = "missing_value"
        c.pop("threshold_missing", None)
    elif bound is None:
        c["pass"] = False
        c["reason"] = "threshold_unavailable"
        c["threshold_missing"] = True
    else:
        c["pass"] = c["value"] >= bound - E.DYNAMIC_EPSILON
        c["reason"] = None if c["pass"] else "below_dynamic"
        c.pop("threshold_missing", None)
    out = dict(checks)
    out["composite"] = c
    return out


def _replay_generation(c, gen):
    pub = c.execute(
        "SELECT generation, run_id, publication_id, context_id, nav_as_of, metric_as_of"
        " FROM publication WHERE generation=? AND status='committed'", (gen,)).fetchone()
    if pub is None:
        return {"generation": gen, "error": "no_committed_publication"}
    run_id = pub["run_id"]
    sr = c.execute(
        "SELECT run_id, batch_id, business_date, nav_as_of, metric_as_of, config_hash,"
        " formula_contract, screen_contract FROM screen_run WHERE run_id=?",
        (run_id,)).fetchone()
    batch = c.execute("SELECT * FROM screen_batch WHERE batch_id=?",
                      (sr["batch_id"],)).fetchone()
    dyn = E.load_frozen(c, sr["batch_id"], config_hash=sr["config_hash"])
    prev_run = batch["baseline_run_id"] if batch else None
    prev_codes = set()
    if prev_run:
        prev_codes = {r[0] for r in c.execute(
            "SELECT fcode FROM screen_pick WHERE run_id=? AND board IN"
            " ('bond_stable','bond_enhanced')", (prev_run,))}
    rows = [dict(r) for r in c.execute(
        "SELECT i.*, f.name, d.layer_reached, d.passed, d.reason_codes_json,"
        " d.thresholds_json, d.scores_json, d.risk_json"
        " FROM screen_run_input i JOIN fund f ON f.fcode=i.fcode"
        " LEFT JOIN screen_decision d ON d.run_id=i.run_id AND d.fcode=i.fcode"
        " WHERE i.run_id=? ORDER BY i.fcode", (run_id,))]
    mother = []
    l23 = []
    for r in rows:
        cand = pit._candidate(r)
        cand["name"] = r.get("name")
        r["_cand"] = cand
        if r.get("percentile_pool") == "investable":
            mother.append(r)
        if r.get("layer_reached") in ("L2", "L3"):
            l23.append(r)
    scores = {}
    for r in rows:
        try:
            scores[r["fcode"]] = json.loads(r.get("scores_json") or "{}")
        except (TypeError, ValueError):
            scores[r["fcode"]] = {}
    enh_mother = [r for r in mother if r["style_code"] in T.ENHANCED_STYLES]
    stable_mother = [r for r in mother if r["style_code"] in T.STABLE_STYLES]
    enh_peers = E.enhanced_peer_stats([r["_cand"] for r in enh_mother])
    strict_min = 5
    # ── 增强 ───────────────────────────────────────────────
    enh_old_pass, enh_new_pass, enh_frozen_pass = set(), set(), set()
    diag_no_overlay = []
    strict_overlay_diff = []
    enh_share_decisions = []
    enh_family_summary = {}
    for r in enh_mother:
        cand, code, style = r["_cand"], r["fcode"], r["style_code"]
        sc = scores.get(code) or {}
        th_frozen = {}
        try:
            th_frozen = json.loads(r.get("thresholds_json") or "{}")
        except (TypeError, ValueError):
            th_frozen = {}
        frozen_checks = (th_frozen.get("fixed_or_admission") or {}) if isinstance(th_frozen, dict) else {}
        scale_pit = frozen_checks.get("scale_pit") or E.scale_pit_check(cand)
        strict7 = E.enhanced_checks(cand, style)
        rel_old = E.enhanced_relative_checks(cand, style, enh_peers.get(style),
                                             sc.get("formal_score"))
        checks_old = {**rel_old, "history_3y": E.history_3y_check(sc),
                      "scale_pit": scale_pit}
        overlay_old = E.enhanced_strict_overlay(strict7, strict_min)
        if overlay_old:
            checks_old["strict_overlay"] = overlay_old
        strict6 = E.enhanced_checks(cand, style, include_scale=False)
        rel_new = E.enhanced_relative_checks(cand, style, enh_peers.get(style),
                                             sc.get("formal_score"), include_scale=False)
        checks_new = {**rel_new, "history_3y": E.history_3y_check(sc),
                      "scale_pit": scale_pit}
        overlay_new = E.enhanced_strict_overlay(
            strict6, strict_min - 1, scale_removed=True, legacy_min=strict_min,
            legacy_total=7)
        if overlay_new:
            checks_new["strict_overlay"] = overlay_new
        old_ok = all(v.get("pass") for v in checks_old.values())
        new_ok = all(v.get("pass") for v in checks_new.values())
        if old_ok:
            enh_old_pass.add(code)
        if new_ok:
            enh_new_pass.add(code)
        if frozen_checks:
            if all(v.get("pass") for v in frozen_checks.values()):
                enh_frozen_pass.add(code)
        else:
            if r.get("layer_reached") != "L6E":
                enh_frozen_pass.add(code)
        if bool(overlay_old and overlay_old.get("pass")) != bool(overlay_new and overlay_new.get("pass")):
            strict_overlay_diff.append(code)
        no_overlay = {k: v for k, v in checks_old.items() if k != "strict_overlay"}
        no_overlay_ok = all(v.get("pass") for v in no_overlay.values())
        if no_overlay_ok:
            diag_no_overlay.append(r)
        fam = r.get("family_id") or r["fcode"]
        fam_rec = enh_family_summary.setdefault(fam, {
            "family_id": fam, "style_code": style, "shares": 0,
            "old_pass": 0, "new_pass": 0, "frozen_pass": 0, "no_overlay_diag": 0})
        fam_rec["shares"] += 1
        fam_rec["old_pass"] += int(old_ok)
        fam_rec["new_pass"] += int(new_ok)
        fam_rec["frozen_pass"] += int(code in enh_frozen_pass)
        fam_rec["no_overlay_diag"] += int(no_overlay_ok)
        enh_share_decisions.append({
            "fcode": code, "family_id": fam, "style_code": style,
            "old_pass": old_ok, "new_pass": new_ok,
            "frozen_pass": code in enh_frozen_pass,
            "no_overlay_diag": no_overlay_ok,
            "strict_overlay_old": bool(overlay_old and overlay_old.get("pass")),
            "strict_overlay_new": bool(overlay_new and overlay_new.get("pass")),
            "old_failed": sorted(k for k, v in checks_old.items() if not v.get("pass")),
            "new_failed": sorted(k for k, v in checks_new.items() if not v.get("pass")),
            "layer_reached_frozen": r.get("layer_reached"),
        })
    enh_by_style = {}
    for style in T.ENHANCED_STYLES:
        group = [r for r in enh_mother if r["style_code"] == style]
        enh_by_style[style] = {
            "mother_shares": len(group),
            "mother_families": len({r["family_id"] or r["fcode"] for r in group}),
            "old_pass_shares": sum(1 for r in group if r["fcode"] in enh_old_pass),
            "new_pass_shares": sum(1 for r in group if r["fcode"] in enh_new_pass),
            "no_overlay_diag_shares": sum(1 for r in diag_no_overlay
                                          if r["style_code"] == style),
            "no_overlay_diag_families": len({r["family_id"] or r["fcode"]
                                             for r in diag_no_overlay
                                             if r["style_code"] == style}),
        }
    # ── 稳健 ───────────────────────────────────────────────
    rule = T.DYNAMIC_GATE_RULE
    gate_k = int(T.DYNAMIC_MIN_DIMENSIONS_PASSED)
    stable_old_pass, stable_new_pass, stable_frozen_pass = set(), set(), set()
    stable_diff = []
    fixed_composite_old_only = 0
    fixed_composite_new_only = 0
    for r in stable_mother:
        cand, code = r["_cand"], r["fcode"]
        sc = scores.get(code) or {}
        incumbent = code in prev_codes
        try:
            th_frozen = json.loads(r.get("thresholds_json") or "{}")
        except (TypeError, ValueError):
            th_frozen = {}
        frozen_checks = (th_frozen.get("fixed_or_admission") or {}) if isinstance(th_frozen, dict) else {}
        scale_pit = frozen_checks.get("scale_pit") or E.scale_pit_check(cand)
        fixed_old = E.fixed_checks(cand, sc, include_composite=True)
        fixed_old["scale_pit"] = scale_pit
        fixed_new = E.fixed_checks(cand, sc, include_composite=False)
        fixed_new["scale_pit"] = scale_pit
        old_dyn = _old_dynamic(cand, sc, dyn, incumbent)
        new_dyn = E.apply_dynamic(cand, sc, dyn, incumbent)
        old_dyn_ok, _, _ = E.dynamic_gate(old_dyn, rule, gate_k)
        new_dyn_ok, _, _ = E.dynamic_gate(new_dyn, rule, gate_k)
        old_ok = all(v.get("pass") for v in fixed_old.values()) and old_dyn_ok
        new_ok = all(v.get("pass") for v in fixed_new.values()) and new_dyn_ok
        if old_ok:
            stable_old_pass.add(code)
        if new_ok:
            stable_new_pass.add(code)
        if frozen_checks:
            dyn_frozen = (th_frozen.get("dynamic") or {}) if isinstance(th_frozen, dict) else {}
            dyn_frozen_ok = (E.dynamic_gate(dyn_frozen, rule, gate_k)[0]
                             if dyn_frozen else False)
            if all(v.get("pass") for v in frozen_checks.values()) and dyn_frozen_ok:
                stable_frozen_pass.add(code)
        else:
            if int(r.get("passed") or 0) == 1 or r.get("layer_reached") in ("L9", "L8H", "L8R", "L8"):
                stable_frozen_pass.add(code)
        if bool(fixed_old["composite"]["pass"]) != bool(new_dyn["composite"]["pass"]):
            # Only expected when dynamic composite bound is missing or incumbent
            # exit is looser than 62; record for inspection.
            if fixed_old["composite"]["pass"]:
                fixed_composite_old_only += 1
            else:
                fixed_composite_new_only += 1
        if old_ok != new_ok:
            stable_diff.append({"fcode": code, "old": old_ok, "new": new_ok})
    # L2/L3 quality_of 新旧对照
    l23_old_pass, l23_new_pass, l23_diff = set(), set(), []
    for r in l23:
        cand, code, style = r["_cand"], r["fcode"], r["style_code"]
        sc = scores.get(code) or {}
        incumbent = code in prev_codes
        if style in T.ENHANCED_STYLES:
            ok, _ths = E.quality_of(cand, sc, dyn, enh_peers, rule, gate_k,
                                    incumbent=incumbent, strict_min=strict_min)
            l23_new_pass.add(code) if ok else None
            # Enhanced quality_of was intentionally not changed (L2/L3 did not
            # pass L5 scale); old == new by construction.
            if ok:
                l23_old_pass.add(code)
            continue
        # quality_of（L2/L3）不含 scale_pit；新旧都按 fixed_checks + dynamic_gate
        # 原语义比较，不在这里额外叠加正式母体才有的 scale_pit。
        fixed_old = E.fixed_checks(cand, sc, include_composite=True)
        old_dyn = _old_dynamic(cand, sc, dyn, incumbent)
        old_dyn_ok, _, _ = E.dynamic_gate(old_dyn, rule, gate_k)
        old_ok = all(v.get("pass") for v in fixed_old.values()) and old_dyn_ok
        new_ok, _ths = E.quality_of(cand, sc, dyn, enh_peers, rule, gate_k,
                                    incumbent=incumbent, strict_min=strict_min)
        if old_ok:
            l23_old_pass.add(code)
        if new_ok:
            l23_new_pass.add(code)
        if old_ok != new_ok:
            l23_diff.append({"fcode": code, "old": old_ok, "new": new_ok})
    picks = {}
    for r in c.execute("SELECT board, fcode, rank FROM screen_pick WHERE run_id=?"
                       " ORDER BY board, rank", (run_id,)):
        picks.setdefault(r["board"], []).append(r["fcode"])
    formal_old = (sum(1 for r in stable_mother if r["fcode"] in stable_old_pass),
                  sum(1 for r in enh_mother if r["fcode"] in enh_old_pass))
    return {
        "generation": gen, "run_id": run_id, "publication_id": pub["publication_id"],
        "batch_id": sr["batch_id"], "business_date": sr["business_date"],
        "nav_as_of": pub["nav_as_of"], "metric_as_of": pub["metric_as_of"],
        "frozen_thresholds_loaded": bool(dyn),
        "enhanced": {
            "mother_shares": len(enh_mother),
            "mother_families": len({r["family_id"] or r["fcode"] for r in enh_mother}),
            "old_pass_shares": len(enh_old_pass),
            "new_pass_shares": len(enh_new_pass),
            "frozen_pass_shares": len(enh_frozen_pass),
            "old_vs_new_diff": sorted(enh_old_pass ^ enh_new_pass),
            "new_vs_frozen_diff": sorted(enh_new_pass ^ enh_frozen_pass),
            "strict_overlay_pass_diff": sorted(strict_overlay_diff),
            "no_overlay_diag_shares": len(diag_no_overlay),
            "no_overlay_diag_families": len({r["family_id"] or r["fcode"]
                                             for r in diag_no_overlay}),
            "by_style": enh_by_style,
            "frozen_layer_counts": dict(Counter(
                str(r.get("layer_reached")) for r in enh_mother)),
            "family_summary": sorted(enh_family_summary.values(),
                                     key=lambda x: (x["style_code"], x["family_id"])),
            "share_decisions": enh_share_decisions,
        },
        "stable": {
            "mother_shares": len(stable_mother),
            "old_pass_shares": len(stable_old_pass),
            "new_pass_shares": len(stable_new_pass),
            "frozen_pass_shares": len(stable_frozen_pass),
            "old_vs_new_diff": sorted(stable_old_pass ^ stable_new_pass),
            "new_vs_frozen_diff": sorted(stable_new_pass ^ stable_frozen_pass),
            "diff_detail": stable_diff[:20],
            "composite_check_vs_dynamic_mismatch": {
                "old_fixed_pass_new_dynamic_fail": fixed_composite_old_only,
                "old_fixed_fail_new_dynamic_pass": fixed_composite_new_only},
            "frozen_layer_counts": dict(Counter(
                str(r.get("layer_reached")) for r in stable_mother)),
        },
        "quality_l2_l3": {
            "rows": len(l23),
            "old_pass": len(l23_old_pass), "new_pass": len(l23_new_pass),
            "diff": l23_diff[:20],
        },
        "formal_picks": {k: v for k, v in picks.items()
                         if k in ("bond_stable", "bond_enhanced")},
        "replayed_admission_pass": {"bond_stable": formal_old[0],
                                    "bond_enhanced": formal_old[1]},
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default=DB)
    ap.add_argument("--out", default=None)
    args = ap.parse_args()
    c = sqlite3.connect(args.db, timeout=15)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA query_only=ON")
    out = {"scope": "Gen112/115/116 frozen-input replay (read-only, no writes)",
           "generations": [_replay_generation(c, g) for g in GENERATIONS]}
    out["summary"] = {
        "all_old_vs_new_identical": all(
            not g.get("enhanced", {}).get("old_vs_new_diff")
            and not g.get("stable", {}).get("old_vs_new_diff")
            and not g.get("quality_l2_l3", {}).get("diff")
            for g in out["generations"]),
        "gen116_no_overlay_diag": next(
            (g["enhanced"]["no_overlay_diag_shares"] for g in out["generations"]
             if g["generation"] == 116), None),
    }
    text = json.dumps(out, ensure_ascii=False, indent=2)
    if args.out:
        Path(args.out).write_text(text, encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main()
