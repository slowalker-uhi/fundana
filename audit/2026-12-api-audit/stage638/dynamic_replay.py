# -*- coding: utf-8 -*-
"""Stage 6.38 P0-B：增强债单一动态业绩门全链回放（只读，RESEARCH_ONLY）。

* 复用 fundana.screen.dynamic_enhanced：50/30/20 综合分 + 同风格有效家族
  代表中位数动态线；净收益使用冻结 365 日收益链扣 1 年真实费用（持续费 +
  1 万档申购费 + 满 1 年赎回费），缺费/缺窗口单独记原因。
* 下游复用原经理门、持仓证据、独立风险门与家族折叠，逐只输出：
  动态过线 / 经理阻断 / 独立风险阻断 / 已知持仓超限 / 持仓待核 /
  下游合格 / 家族折叠 / 风险复核异常 / 未过动态线 / 缺证据。
* 与旧正式规则冻结决策（Gen112/115/116）对照；旧规则只作控制组，
  新结果只读、不写 publication/screen_decision，也不构成正式增量。
"""
from __future__ import annotations

import argparse
import json
import sqlite3
from collections import Counter, defaultdict
from pathlib import Path

from fundana.screen import dynamic_enhanced as D
from fundana.screen import thresholds as T

DB = "file:/app/var/db/fundana.db?mode=ro&uri=true"
GENERATIONS = (112, 115, 116)


def _old_stage(r, picks):
    layer = r.get("layer_reached")
    if r["fcode"] in picks.get(T.BOARD_ENHANCED, []):
        return "formal_old"
    if layer == "L6E":
        return "admission_failed_old"
    if layer == "L8":
        return "manager_blocked_old"
    if layer == "L8R":
        return "risk_blocked_old"
    if layer == "L8H":
        risk = D._j(r.get("risk_json"), {})
        hel = (risk.get("holdings_eligibility") or {}) if isinstance(risk, dict) else {}
        if hel.get("state") == "holdings_violation" or hel.get("violated_constraints"):
            return "holdings_violation_old"
        return "holdings_pending_old"
    if layer == "L9":
        return "downstream_qualified_old"
    return str(layer or "other_old")


def _generation(c, gen):
    pub = c.execute(
        "SELECT generation, run_id, publication_id, context_id, nav_as_of, metric_as_of"
        " FROM publication WHERE generation=? AND status='committed'", (gen,)).fetchone()
    if pub is None:
        return {"generation": gen, "error": "no_committed_publication"}
    run_id = pub["run_id"]
    D.clear_cache()
    dyn = D.compute(c, run_id)
    picks = defaultdict(list)
    for r in c.execute("SELECT board, fcode FROM screen_pick WHERE run_id=? ORDER BY board, rank",
                       (run_id,)):
        picks[r["board"]].append(r["fcode"])
    frozen = {r["fcode"]: dict(r) for r in c.execute(
        "SELECT d.fcode, d.layer_reached, d.passed, d.reason_codes_json, d.risk_json,"
        " d.style_code FROM screen_decision d WHERE d.run_id=?"
        " AND d.style_code IN (?,?,?)", (run_id, *T.ENHANCED_STYLES))}
    full_by_code = {}
    style_summary = {}
    for style in T.ENHANCED_STYLES:
        shares = [r for r in D._load_rows(c, run_id) if r["style_code"] == style]
        res = D._score_style(shares, style, c)
        cands = res.pop("candidates", [])
        style_summary[style] = res
        for row in cands:
            full_by_code[row["fcode"]] = row
    new_stage = {x["fcode"]: x for x in dyn.get("candidates", [])}
    rows_out = []
    matrix = Counter()
    for code, frow in sorted(frozen.items()):
        row = dict(full_by_code.get(code) or {"fcode": code})
        new = new_stage.get(code)
        if new:
            row["stage"] = new.get("stage")
            row["stage_label"] = new.get("stage_label")
            row["manager_blocked"] = new.get("manager_blocked")
            row["manager_reasons"] = new.get("manager_reasons")
            row["risk_blocked"] = new.get("risk_blocked")
            row["risk_blocked_flags"] = new.get("risk_blocked_flags")
            row["holdings_state"] = new.get("holdings_state")
            row["holdings_label"] = new.get("holdings_label")
            row["unknown_constraints"] = new.get("unknown_constraints")
            row["violated_constraints"] = new.get("violated_constraints")
            row["report_period"] = new.get("report_period")
            row["coverage_pct"] = new.get("coverage_pct")
        elif row.get("dynamic_passed") is False:
            row["stage"] = row.get("status") or "below_dynamic_line"
            row["stage_label"] = row.get("reason") or row["stage"]
        old = _old_stage(frow, picks)
        row["old_stage"] = old
        row["old_layer_reached"] = frow.get("layer_reached")
        row["old_passed"] = bool(frow.get("passed"))
        matrix[(old, row.get("stage") or "unknown")] += 1
        rows_out.append(row)
    stage_counts = Counter(x.get("stage") or "unknown" for x in rows_out)
    old_counts = Counter(x["old_stage"] for x in rows_out)
    summary = {
        "generation": gen, "run_id": run_id, "publication_id": pub["publication_id"],
        "context_id": pub["context_id"], "nav_as_of": pub["nav_as_of"],
        "metric_as_of": pub["metric_as_of"],
        "research_only": True, "status": dyn.get("status"),
        "rule_version": dyn.get("rule_version"), "strategy": dyn.get("strategy"),
        "params": dyn.get("params"),
        "counts": dyn.get("counts"),
        "styles": style_summary,
        "old_stage_counts": dict(sorted(old_counts.items())),
        "new_stage_counts": dict(sorted(stage_counts.items())),
        "old_formal_picks": {"bond_enhanced": picks.get(T.BOARD_ENHANCED, [])},
        "old_vs_new_matrix": [
            {"old": k[0], "new": k[1], "shares": v}
            for k, v in sorted(matrix.items())
        ],
    }
    if gen == 116:
        summary["share_rows"] = rows_out
    return summary


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default=DB)
    ap.add_argument("--out", default=None)
    args = ap.parse_args()
    c = sqlite3.connect(args.db, timeout=15)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA query_only=ON")
    out = {
        "scope": "Stage 6.38 enhanced dynamic research replay (read-only; RESEARCH_ONLY)",
        "validation": {
            "formal_switch": False,
            "status": "RESEARCH_ONLY",
            "note": "未满足当前契约成熟前瞻/Rank IC 95% CI 下界>0/DSR≥0.95，"
                    "动态结果仅用于研究与对比，不写 publication/screen_decision",
        },
        "generations": [_generation(c, g) for g in GENERATIONS],
    }
    text = json.dumps(out, ensure_ascii=False, indent=2)
    if args.out:
        Path(args.out).write_text(text, encoding="utf-8")
    print(json.dumps({
        "out": args.out,
        "summary": [
            {"generation": g["generation"],
             "counts": g.get("counts"),
             "old_stage_counts": g.get("old_stage_counts"),
             "new_stage_counts": g.get("new_stage_counts")}
            for g in out["generations"]
        ],
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
