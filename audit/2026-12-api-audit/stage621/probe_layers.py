import sqlite3, json
from collections import Counter
c = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True); c.row_factory = sqlite3.Row
for rid in ("20261212T225733-screen-d8fcf4","20261214T170125-screen-cd02fc"):
    rows=c.execute("SELECT layer_reached, passed, reason_codes_json FROM screen_decision WHERE run_id=?",(rid,)).fetchall()
    layers=Counter(r["layer_reached"] for r in rows); passed=sum(1 for r in rows if r["passed"])
    reasons=Counter()
    for r in rows:
        if r["layer_reached"] in ("L7","L8","L9","L10"):
            try: reasons.update(json.loads(r["reason_codes_json"] or "[]"))
            except Exception: pass
    print(rid, "rows",len(rows),"passed",passed,"layers",dict(layers))
    print("  top reasons(L7+):", reasons.most_common(8))
