
import json, sqlite3, sys, random
sys.path.insert(0, "/app")
from fundana.metrics import refcalc
conn = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
conn.row_factory = sqlite3.Row
codes = [r["fcode"] for r in conn.execute("""SELECT DISTINCT m.fcode FROM fund_metric m JOIN fund_nav_daily n ON n.fcode=m.fcode
 WHERE m.period_days=365 AND m.end_date='2026-12-11' AND m.n_obs>=200 ORDER BY m.fcode""")]
print("pool", len(codes))
random.seed(620); sample = random.sample(codes, 10)
out=[]
for c in sample:
    res = refcalc.compare_with_metric(conn, c, as_of="2026-12-11", period_days=365, rf=0.0164, mar=0.0)
    out.append(res)
print(json.dumps(out, ensure_ascii=False, indent=1, default=str)[:4000])
