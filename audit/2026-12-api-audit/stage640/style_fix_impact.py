# -*- coding: utf-8 -*-
"""style-2026.12.4 修复影响评估（只读离线）：用 fund_style 证据重建持仓摘要，比较新旧 classify。"""
import json
from collections import Counter
from pathlib import Path

from fundana.fuse import style as style_mod

BASE = Path("audit/2026-12-api-audit/stage640")
rows = json.loads((BASE / "_style_dump.json").read_text(encoding="utf-8"))
picks = set(json.loads((BASE / "_gen121_picks.json").read_text(encoding="utf-8")))

changed = []
for r in rows:
    try:
        ev = json.loads(r.get("evidence_json") or "{}")
    except (TypeError, ValueError):
        ev = {}
    exp = ev.get("exposure_evidence") or {}
    conv = float(exp.get("convertible_pct") or 0.0)
    rate = float(exp.get("rate_pct") or 0.0)
    credit = float(exp.get("credit_pct") or 0.0)
    total = float(exp.get("total_pct") or 0.0)
    other = max(0.0, total - conv - rate - credit)
    holdings = [
        {"bond_class": "convertible", "pct_nav": conv},
        {"bond_class": "rate", "pct_nav": rate},
        {"bond_class": "credit", "pct_nav": credit},
        {"bond_class": "other", "pct_nav": other},
    ]
    res = style_mod.classify(r.get("name") or "", ev.get("legal_type") or ev.get("type_text") or "",
                             holdings, ev.get("benchmark_text"))
    old = r.get("style_code")
    new = res["style_code"]
    if old != new:
        changed.append({
            "fcode": r["fcode"], "name": r.get("name"), "old_style": old, "new_style": new,
            "old_rule": ev.get("rule"), "new_rule": res["evidence"].get("rule"),
            "old_version": ev.get("classifier_version"), "new_version": res["evidence"].get("classifier_version"),
            "legal_type": ev.get("legal_type"), "benchmark": (ev.get("benchmark_text") or "")[:180],
            "in_gen121_picks": r["fcode"] in picks,
        })

transition = Counter((x["old_style"], x["new_style"]) for x in changed)
out = {
    "scope": "all current fund_style rows; reconstructed holdings from evidence exposure_evidence",
    "total_rows": len(rows),
    "changed_rows": len(changed),
    "changed_in_gen121_picks": sum(1 for x in changed if x["in_gen121_picks"]),
    "transitions": [{"from": a, "to": b, "n": n} for (a, b), n in transition.most_common()],
    "gen121_pick_changes": [x for x in changed if x["in_gen121_picks"]],
    "changed_samples": changed[:30],
    "note": "离线影响评估：不改写生产 fund_style/fund_style_history；新版本 style-2026.12.4 仅在后续运行/部署后生效。",
}
(BASE / "style_fix_impact_result.json").write_text(
    json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
print(json.dumps({k: out[k] for k in ("total_rows", "changed_rows", "changed_in_gen121_picks",
                                      "transitions", "gen121_pick_changes")}, ensure_ascii=False, indent=2))
