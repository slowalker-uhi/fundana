# -*- coding: utf-8 -*-
"""Stage 6.39 P0：增强动态研究 v2 全链回放（只读，RESEARCH_ONLY）。"""
from __future__ import annotations

import argparse
import json
import sqlite3
from collections import Counter, defaultdict
from pathlib import Path

from fundana.screen import dynamic_enhanced as D
from fundana.screen import thresholds as T

DB = "file:/app/var/db/fundana.db?mode=ro&uri=true"
GENS = (116, 117, 118)


def _gen(c, gen):
    pub = c.execute("SELECT generation, run_id, publication_id, context_id, nav_as_of,"
                    " metric_as_of FROM publication WHERE generation=? AND status='committed'",
                    (gen,)).fetchone()
    if not pub:
        return {"generation": gen, "error": "no_publication"}
    D.clear_cache()
    d = D.compute(c, pub["run_id"])
    picks = defaultdict(list)
    for r in c.execute("SELECT board, fcode FROM screen_pick WHERE run_id=? ORDER BY board, rank",
                       (pub["run_id"],)):
        picks[r["board"]].append(r["fcode"])
    stage = Counter(x.get("stage") for x in d.get("candidates", []))
    return {
        "generation": gen, "run_id": pub["run_id"], "publication_id": pub["publication_id"],
        "context_id": pub["context_id"], "nav_as_of": pub["nav_as_of"],
        "metric_as_of": pub["metric_as_of"], "strategy": d.get("strategy"),
        "research_only": True, "counts": d.get("counts"),
        "styles": {k: {f: v.get(f) for f in ("status", "shares", "families",
                                            "effective_families", "threshold",
                                            "median_net_return_pct", "passed_shares",
                                            "passed_families", "score_status_counts")}
                   for k, v in (d.get("styles") or {}).items()},
        "stage_counts": dict(sorted(stage.items())),
        "research_candidates": [
            {k: x.get(k) for k in ("fcode", "name", "style_code", "composite",
                                   "net_return_pct", "excess_pct", "absolute_return_pct",
                                   "mdd_pct", "threshold", "history_3y_ok",
                                   "absolute_mdd_ok", "manager_blocked",
                                   "holdings_state", "holdings_label", "risk_evidence_source")}
            for x in d.get("candidates", []) if x.get("stage") == "research_candidate"],
        "formal_picks": {"bond_enhanced": picks.get(T.BOARD_ENHANCED, []),
                         "bond_stable": picks.get(T.BOARD_STABLE, [])},
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default=DB)
    ap.add_argument("--out", default=None)
    args = ap.parse_args()
    c = sqlite3.connect(args.db, timeout=15)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA query_only=ON")
    out = {"scope": "Stage 6.39 enhanced dynamic v2 replay (read-only, RESEARCH_ONLY)",
           "validation": {"formal_switch": False, "status": "RESEARCH_ONLY"},
           "generations": [_gen(c, g) for g in GENS]}
    text = json.dumps(out, ensure_ascii=False, indent=2)
    if args.out:
        Path(args.out).write_text(text, encoding="utf-8")
    print(json.dumps([{"generation": g.get("generation"), "counts": g.get("counts"),
                       "research": [x["fcode"] for x in g.get("research_candidates", [])]}
                      for g in out["generations"]], ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
