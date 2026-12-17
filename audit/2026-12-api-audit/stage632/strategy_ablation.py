# -*- coding: utf-8 -*-
"""Stage 6.32 策略消融（只读，不改生产）。

仅使用已发布 screen_decision / screen_run_input 快照做当前截面消融，
用于识别重复约束与边际筛选价值；不是样本外收益验证，IC/DSR 仍待独立验证。
"""
from __future__ import annotations

import json
import sqlite3
from collections import Counter, defaultdict

DB = "file:/app/var/db/fundana.db?mode=ro&uri=true"


def main() -> None:
    c = sqlite3.connect(DB, timeout=10)
    c.row_factory = sqlite3.Row
    c.execute("pragma query_only=on")
    c.execute("pragma temp_store=memory")
    pub = c.execute("SELECT generation, run_id, publication_id FROM publication"
                    " WHERE status='committed' ORDER BY generation DESC LIMIT 1").fetchone()
    run_id = pub["run_id"]
    rows = [dict(r) for r in c.execute(
        "SELECT d.fcode, d.style_code, d.layer_reached, d.passed, d.reason_codes_json,"
        " d.thresholds_json, d.scores_json, i.metric_json"
        " FROM screen_decision d JOIN screen_run_input i USING(run_id, fcode)"
        " WHERE d.run_id=?", (run_id,))]
    from fundana.screen import thresholds as T
    baseline = {"generation": pub["generation"], "run_id": run_id,
                "by_style": {}, "by_layer": {}}
    for group, styles in (("stable", T.STABLE_STYLES), ("enhanced", T.ENHANCED_STYLES)):
        rs = [r for r in rows if r["style_code"] in styles]
        baseline["by_style"][group] = dict(sorted(Counter(r["style_code"] for r in rs).items()))
        layers = Counter(r["layer_reached"] for r in rs)
        baseline["by_layer"][group] = {k: layers.get(k, 0) for k in (
            "L1", "L2", "L3", "L4", "L5", "L5.5", "L6C", "L6E", "L7", "L8", "L8H", "L8R", "L9")}
    exp_a = {"fixed_composite_only_fail": 0, "would_still_fail_dynamic": 0,
             "would_pass_dynamic": 0, "composite_60_62": 0, "composite_lt_55": 0,
             "note": "仅当前截面；未重新运行风险门与发布"}
    exp_b = {"strict_overlay_only_fail": 0, "strict_value": Counter(),
             "would_pass_if_min_4": 0, "would_pass_if_off": 0,
             "downstream_not_reevaluated": True,
             "note": "仅按外层检查判断；未把结果视为正式资格"}
    for r in rows:
        try:
            th = json.loads(r["thresholds_json"] or "{}")
            ch = th.get("fixed_or_admission") or {}
            fails = [k for k, v in ch.items() if isinstance(v, dict) and not v.get("pass")]
            sc = json.loads(r["scores_json"] or "{}")
        except Exception:
            continue
        if r["style_code"] in T.STABLE_STYLES:
            if fails == ["composite"]:
                exp_a["fixed_composite_only_fail"] += 1
                comp = (sc.get("composite") if isinstance(sc, dict) else None)
                if comp is not None:
                    if comp >= 60:
                        exp_a["composite_60_62"] += 1
                    if comp < 55:
                        exp_a["composite_lt_55"] += 1
                dyn = th.get("dynamic") or {}
                # 动态层复合门槛仍使用同一 composite；固定线 62 下，<62 不可能过动态
                exp_a["would_still_fail_dynamic"] += 1
        elif r["style_code"] in T.ENHANCED_STYLES and fails == ["strict_overlay"]:
            exp_b["strict_overlay_only_fail"] += 1
            val = (ch.get("strict_overlay") or {}).get("value")
            exp_b["strict_value"][str(val)] = exp_b["strict_value"].get(str(val), 0) + 1
            if isinstance(val, (int, float)) and val >= 4:
                exp_b["would_pass_if_min_4"] += 1
            exp_b["would_pass_if_off"] += 1
    exp_b["strict_value"] = dict(exp_b["strict_value"])
    out = {"generation": pub["generation"], "run_id": run_id,
           "baseline": baseline, "experiment_a": exp_a, "experiment_b": exp_b,
           "validation": {"scope": "current_snapshot_only", "ic_ci": None, "dsr": None,
                          "status": "RESEARCH_ONLY", "note": "历史滚动样本外、IC 置信区间与 DSR 尚未完成"}}
    print(json.dumps(out, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
