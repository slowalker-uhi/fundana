import sqlite3, json
from collections import Counter
c = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True); c.row_factory = sqlite3.Row
rid="20261214T170125-screen-cd02fc"
rows=c.execute("SELECT fcode, reason_codes_json FROM screen_decision WHERE run_id=? AND layer_reached='L8H' LIMIT 5",(rid,)).fetchall()
for r in rows: print(r["fcode"], r["reason_codes_json"])
cnt=Counter()
for r in c.execute("SELECT reason_codes_json FROM screen_decision WHERE run_id=? AND layer_reached='L8H'",(rid,)):
    try: cnt.update(json.loads(r[0] or "[]"))
    except Exception: pass
print(cnt.most_common(8))
