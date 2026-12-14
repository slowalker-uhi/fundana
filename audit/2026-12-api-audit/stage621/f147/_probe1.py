
import sqlite3, json, sys
from collections import defaultdict, Counter
sys.path.insert(0,"/app")
from fundana.screen import engine

RUN="20261212T225733-screen-d8fcf4"
conn = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
conn.row_factory = sqlite3.Row
rows = [dict(r) for r in conn.execute(
  "SELECT fcode, style_code, metric_json, pcts_json FROM screen_run_input"
  " WHERE run_id=? AND percentile_pool='investable'", (RUN,))]
cands=[]
for r in rows:
    mj = json.loads(r["metric_json"])
    cands.append({"fcode": r["fcode"], "style_code": r["style_code"] or "bond_pure",
                  "metrics": {int(k): v for k,v in mj.items()}, "metric_flags": [],
                  "recurring_fee_pct": None, "max_sub_fee_pct": None, "has_discount": None,
                  "nav_first_date": None, "nav_last_date": None, "asset_scale_billion": None})
clean = {c["fcode"] for c in cands}
p = engine.compute_percentiles(cands, use_style=True, dist_codes=clean)
cnt = Counter()
for r in rows:
    pj = json.loads(r["pcts_json"] or "{}")
    mine = p.get(r["fcode"]) or {}
    for k in set(pj) | set(mine):
        a, b = pj.get(k), mine.get(k)
        if a is None and b is None: continue
        if a is None: cnt[(k,"stored_none")] += 1
        elif b is None: cnt[(k,"mine_none")] += 1
for k,v in cnt.most_common(30): print(k,v)
print("--- sample keys stored:", sorted(json.loads(rows[0]["pcts_json"]).keys()))
print("--- sample keys mine:", sorted(p[rows[0]["fcode"]].keys()))
